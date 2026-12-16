"""A deck's study data exported as a package and rebuilt in another workspace from its inbox alone (#329).

Workspace A reads the deck and exports the package; A's database and file store are then moved out of reach.
Workspace B gets the package in a study's inbox, and `data load` and the usual study steps rebuild the deck.
Equivalence is `study compare`'s two levels, unchanged: the deck level (grid, every table row and cell array, the
schedule) and the results level (static, initial state and every summary vector, at arsnt.deck.roundtrip's
tolerances)."""
import json
import os
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("opm.simulators")
from arsnt.core import db, studies  # noqa: E402
from arsnt.core.config import Config  # noqa: E402
from arsnt.core.errors import ToolError  # noqa: E402
from arsnt.data import deck_extract, deck_source, store  # noqa: E402
from arsnt.data.load import load  # noqa: E402
from arsnt.servers.data_server import DataService, wrap  # noqa: E402
from arsnt.servers.sim_server import SimService  # noqa: E402
from arsnt.servers.sim_server import wrap as swrap  # noqa: E402
from tests.study_start import start_study  # noqa: E402
from tests.spe1_template import deck_path  # noqa: E402
from tests.test_importer import OPM_TESTS  # noqa: E402

OPM = OPM_TESTS or str(Path.home() / ".local/share/arsnt/samples/opm-tests")
HAVE_OPM = (Path(OPM) / "spe1/SPE1CASE1.DATA").is_file()


def workspace(root: Path) -> Config:
    c = Config(database=root / "opm.db", file_store=root / "files", hm_threads=1, hm_parallel=2)
    root.mkdir(parents=True, exist_ok=True)
    db.init_db(c.database)
    for sub in ("inbox", "qc"):
        (c.file_store / sub).mkdir(parents=True, exist_ok=True)
    return c


def export(cfg, deck: str, out: Path, *, with_source=True) -> tuple[Path, dict]:
    """Workspace A: read the deck into study SRC and export it. Returns the package and SRC's tables."""
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "SRC", "export the deck")
    deck_source.load_deck(con, "SRC", deck)
    r = deck_extract.export_deck(con, "SRC", out, with_source=with_source)
    assert r["ok"], r
    return Path(r["package"]), deck_source.deck_tables(con, "SRC")


def hide(cfg) -> None:
    """A's database and file store out of reach: B can only use the package."""
    for p in (cfg.database, cfg.file_store):
        p.rename(p.with_name(p.name + ".hidden"))


def rebuild(cfg, pkg: Path, name: str) -> dict:
    """Workspace B: the package in a new study's inbox, then every step through the agents' profiles."""
    from arsnt.cli import _study_build
    cfg = replace(cfg, auto_approve=True)
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    con = db.connect(cfg.database)
    assert start_study(cfg, name=name, requirement=f"rebuild from {pkg.name}")["ok"]
    shutil.copytree(pkg, cfg.studies_dir / name / "inbox" / pkg.name)
    call("data", "start_task", name=name)
    chk = call("data", "load_study_data", name=name, check_only=True)
    assert chk["ok"] and not chk["loaded"] and not deck_source.has_deck(con, name)    # a check keeps nothing
    m = call("data", "load_study_data", name=name)
    assert m["ok"] and m["all_ready"], m.get("issues") or m
    assert call("data", "complete_task", name=name, result={})["ok"]
    for kind in ("fluid", "geo", "res", "well"):
        call(kind, "start_task", name=name)
        r = _study_build(cfg, con, kind, name)
        assert r["ok"] and r["status"] == "approved", r
        assert call(kind, "complete_task", name=name, result={"version_id": r["version_id"]})["ok"]
    call("deck", "start_task", name=name)
    d = _study_build(cfg, con, "deck", name)
    assert d["ok"], d.get("validation_log")
    call("deck", "complete_task", name=name, result={"deck_id": d["deck_id"]})
    call("run", "start_task", name=name)
    sim = SimService(cfg)
    rid = swrap(sim, "run_simulation")(deck_id=d["deck_id"])["run_id"]
    assert swrap(sim, "wait")(run_id=rid, timeout_s=3600)["ok"]
    call("run", "complete_task", name=name, result={"run_id": rid})
    return deck_source.compare_with_source(cfg, con, name)


def roundtrip(cfg, tmp_path, deck: str, name: str):
    pkg, tables = export(cfg, deck, tmp_path / "out")
    hide(cfg)
    b = workspace(tmp_path / "B")
    c = rebuild(b, pkg, name)
    con = db.connect(b.database)
    return b, con, pkg, tables, c


def test_the_spe1_deck_through_a_package_in_another_workspace(cfg, tmp_path):
    """OPM's SPE1 deck (tests/data), which includes no file: a deck Core built INCLUDEs its registered files by
    absolute path, and a package doesn't carry them yet (#361)."""
    from tests.spe1_template import DECK
    b, con, pkg, tables, c = roundtrip(cfg, tmp_path, str(DECK), "DST")
    assert c["ok"], c["spoken_summary"]
    assert c["deck"]["passed"] and c["comparison"]["passed"]
    assert c["comparison"]["levels"][2]["vectors_compared"] > 10
    assert deck_source.deck_tables(con, "DST") == tables                 # every row, exactly
    # no path of workspace A in the package; the source deck B ran is the package's copy
    text = "\n".join(p.read_text(errors="ignore") for p in pkg.rglob("*") if p.is_file())
    assert str(cfg.file_store) not in text and str(cfg.database) not in text
    assert Path(c["source_deck"]).is_relative_to(b.file_store)
    # provenance survives the reload: the source file, the data issues, the models' assumptions
    x = deck_source.deck_info(con, "DST")["coverage"]["extract"]
    assert (x["package"], x["exported_from_study"], x["source_included"]) == (pkg.name, "SRC", True)
    meta = json.loads(con.execute("SELECT meta_json FROM data_files WHERE category = 'decks'").fetchone()[0])
    assert meta["extract"]["source_sha256"] == x["source_sha256"]
    assert any(i["item"] == "provenance" and "none is a field or lab measurement" in i["message"]
               for i in store.issues(con, "DST"))
    v = con.execute("SELECT assumptions_json FROM geo_model_versions ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert f"deck-extract package {pkg.name}" in v


def test_a_changed_or_unknown_package_is_refused_and_said(cfg, tmp_path):
    pkg, _ = export(cfg, deck_path(cfg), tmp_path / "out")
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "BAD", "x")
    inbox = cfg.studies_dir / "BAD" / "inbox"
    copy = inbox / pkg.name
    shutil.copytree(pkg, copy)
    table = next(copy.glob("fluid/*.json"))
    table.write_text(table.read_text().replace("1", "2", 1))
    m = load(con, "BAD")
    (i,) = [i for i in m["issues"] if i["item"] == "deck-extract"]
    assert i["severity"] == "required" and f"fluid/{table.name} isn't the file that was exported" in i["message"]
    assert not m["all_ready"] and not deck_source.has_deck(con, "BAD")
    shutil.rmtree(copy)
    shutil.copytree(pkg, copy)
    man = json.loads((copy / "manifest.json").read_text())
    (copy / "manifest.json").write_text(json.dumps({**man, "format_version": 99, "arsnt": "9.0.0"}))
    m = load(con, "BAD")
    assert any("format version 99, written by ARSNT 9.0.0" in i["message"] for i in m["issues"])
    shutil.rmtree(copy)
    shutil.copytree(pkg, copy)
    shutil.copytree(pkg, inbox / "again" / pkg.name)
    m = load(con, "BAD")
    assert any("holds 2 deck-extract packages" in i["message"] for i in m["issues"])
    shutil.rmtree(inbox / "again")
    (inbox / "notes.txt").write_text("not read")
    m = load(con, "BAD")
    assert m["all_ready"] and deck_source.has_deck(con, "BAD")
    assert any(i["item"] == "notes.txt" and "outside the deck-extract package" in i["message"] for i in m["issues"])


def test_without_its_source_the_study_builds_but_compare_says_why(cfg, tmp_path):
    pkg, _ = export(cfg, deck_path(cfg), tmp_path / "out", with_source=False)
    assert not (pkg / "source").exists()
    con = db.connect(cfg.database)
    with pytest.raises(ToolError, match="already exists"):
        deck_extract.export_deck(con, "SRC", tmp_path / "out")
    studies.init_study(con, cfg.studies_dir, "NOSRC", "x")
    shutil.copytree(pkg, cfg.studies_dir / "NOSRC" / "inbox" / pkg.name)
    m = load(con, "NOSRC")
    assert m["all_ready"] and any(i["item"] == "source deck" for i in m["issues"])
    with pytest.raises(ToolError, match="without its source deck"):
        deck_source.compare_with_source(cfg, con, "NOSRC", deck_only=True)


def test_export_deck_cli(cfg, tmp_path, capsys):
    from arsnt.cli import main
    deck = deck_path(cfg)                      # first: it puts the template's database in place
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "SRC", "x")
    deck_source.load_deck(con, "SRC", deck)
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    capsys.readouterr()
    main(["--config", str(toml), "data", "export-deck", "SRC", str(tmp_path / "out"), "--json"])
    r = json.loads(capsys.readouterr().out)
    assert r["ok"] and Path(r["package"]).name == "SRC.deck-extract" and r["source"]["included"]


@pytest.mark.skipif(not HAVE_OPM, reason="needs opm-tests (arsnt samples fetch opm-tests, or OPM_TESTS_DIR)")
@pytest.mark.parametrize("deck,name", [("spe9/SPE9.DATA", "XSPE9")])    # SPE1: the first test, from tests/data
def test_open_decks_through_a_package(cfg, tmp_path, deck, name):
    *_, c = roundtrip(cfg, tmp_path, str(Path(OPM) / deck), name)
    assert c["ok"], c["spoken_summary"]


@pytest.mark.skipif(not (HAVE_OPM and os.environ.get("ARSNT_SLOW")),
                    reason="Norne runs Flow twice (~10 min): needs opm-tests and ARSNT_SLOW=1")
def test_norne_through_a_package(cfg, tmp_path):
    *_, c = roundtrip(cfg, tmp_path, str(Path(OPM) / "norne/NORNE_ATW2013.DATA"), "XNORNE")
    assert c["ok"], c["spoken_summary"]


def test_a_deck_core_built_through_a_package_in_another_workspace(cfg, tmp_path):
    """SPE1's deck as Core builds it (the SPE1 template's): it INCLUDEs its registered grid and property files by
    absolute path, outside its folder (#361). The package carries them, and B compares with the source."""
    from arsnt.core import models
    from tests.spe1_template import clone
    deck = clone(cfg)["deck_id"]
    src = models.run_file(db.connect(cfg.database), deck)["path"]
    b, con, pkg, tables, c = roundtrip(cfg, tmp_path, src, "DSTCORE")
    text = "\n".join(p.read_text(errors="ignore") for p in pkg.rglob("*") if p.is_file())
    leaks = sorted({line.strip() for line in text.splitlines() if str(cfg.file_store) in line or
                    str(cfg.studies_dir) in line})
    assert not leaks, leaks[:8]
    assert c["ok"], c["spoken_summary"]
    assert c["deck"]["passed"] and c["comparison"]["passed"]
    assert deck_source.deck_tables(con, "DSTCORE") == tables
    # the includes came with the deck, named in the package; the original deck's checksum stays the record
    m = json.loads((pkg / "manifest.json").read_text())
    assert m["source"]["missing"] == [] and {r["include"] for r in m["source"]["relocated"]} == {
        "DZ.INC", "PERMX.INC", "PERMY.INC", "PERMZ.INC"}
    assert all(r["file"] == "SPE1.DATA" and r["as"] == f"outside/{r['include']}" for r in m["source"]["relocated"])
    assert "'outside/DZ.INC'" in (pkg / "source" / "SPE1.DATA").read_text()
    assert m["source"]["sha256"] == deck_source.deck_info(con, "DSTCORE")["coverage"]["extract"]["source_sha256"]
    assert m["source"]["sha256"] != m["files"]["source/SPE1.DATA"]["sha256"]          # the copy differs: its INCLUDEs
    assert any(i["item"] == "provenance" and "from outside its folder (DZ.INC, PERMX.INC" in i["message"]
               for i in store.issues(con, "DSTCORE"))


def test_includes_from_outside_the_deck_s_folder_are_named_in_the_package(tmp_path):
    """#361's rewrites, file by file: an include from outside the folder goes to outside/ (two of one name kept
    apart), what it includes follows, an absolute path into the folder becomes relative, a commented INCLUDE and an
    include inside the folder stay as written."""
    deck_dir, a, b = tmp_path / "deck", tmp_path / "A", tmp_path / "B"
    for d in (deck_dir / "inc", a, b):
        d.mkdir(parents=True)
    (a / "PERMX.INC").write_text("PERMX\n 1 /\nINCLUDE\n 'MORE.INC' /\n")           # outside, includes its neighbour
    (a / "MORE.INC").write_text("-- more\n")
    (b / "PERMX.INC").write_text("PERMX\n 2 /\n")                                   # another PERMX.INC
    (deck_dir / "inc" / "PORO.INC").write_text("PORO\n 0.3 /\n")
    (deck_dir / "inc" / "NTG.INC").write_text("NTG\n 1 /\n")
    deck = deck_dir / "X.DATA"
    deck.write_text(f"GRID\nINCLUDE\n '{a}/PERMX.INC' /\nINCLUDE -- the other one\n \"{b}/PERMX.INC\" /\n"
                    f"INCLUDE\n {deck_dir}/inc/PORO.INC /\nINCLUDE\n 'inc/NTG.INC' /\n-- INCLUDE\n-- '{a}/GONE.INC' /\n")
    files, relocated, missing = deck_extract._source_files(deck)
    to = {f.name if f.parent != b else "B/" + f.name: r for f, (r, _) in files.items()}
    assert to == {"X.DATA": "X.DATA", "PERMX.INC": "outside/PERMX.INC", "B/PERMX.INC": "outside/2-PERMX.INC",
                  "MORE.INC": "outside/MORE.INC", "PORO.INC": "inc/PORO.INC", "NTG.INC": "inc/NTG.INC"}
    x = files[deck.resolve()][1]
    assert "'outside/PERMX.INC'" in x and '"outside/2-PERMX.INC"' in x and "'inc/PORO.INC'" in x
    assert "'inc/NTG.INC'" in x and f"-- '{a}/GONE.INC'" in x and str(b) not in x
    assert files[(a / "PERMX.INC").resolve()][1] is None          # 'MORE.INC' still sits beside it in outside/
    assert files[(deck_dir / "inc" / "NTG.INC").resolve()][1] is None and missing == []
    assert {(r["include"], r["as"]) for r in relocated} == {("PERMX.INC", "outside/PERMX.INC"),
                                                           ("PERMX.INC", "outside/2-PERMX.INC"),
                                                           ("PORO.INC", "inc/PORO.INC")}
