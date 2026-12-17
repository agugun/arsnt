"""Remaster evidence (#389, last part of #355): datasets copied by hand into a Study keep their provenance beside
independently supplied data; the Study loads and builds after the Remaster and the source deck are gone; and a
Remaster of SPE9 beside a Study of the same name leaves that Study as it was."""
import json
import shutil
from pathlib import Path

import pytest

from arsnt import remaster
from arsnt.core import db, studies
from arsnt.data import store
from arsnt.data.load import load
from tests.test_remaster import _cli, _source, _state, _toml

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def _reuse_study(cfg, name: str, ds: dict, kinds) -> Path:
    """A new Study whose inbox holds the Remaster's datasets of kinds, copied whole, and a PVT lab report of its own
    (the template's example, as the suite's studies use it: not the deck's PVT)."""
    from arsnt.fluid.excel import write_template
    from tests.study_data import as_lab_data
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, name, "reuse a remastered grid with our own fluid", actor="engineer")
    inbox = Path(studies.status(con, name)["study"]["folder"]) / "inbox"
    con.close()
    for k in kinds:
        shutil.copytree(ds[k]["path"], inbox / k)
    as_lab_data(write_template(inbox / "PVT lab report WELL-A.xlsx", example=True))
    return inbox


def _remastered(cfg, tmp_path, name="SPE1") -> tuple[Path, dict]:
    pytest.importorskip("opm.simulators")
    deck = _source(tmp_path)
    r = remaster.run(cfg, deck, name)
    assert r["ok"], r["spoken_summary"]
    return deck, {d["kind"]: d for d in r["outputs"]["datasets"]}


def test_copied_datasets_keep_their_provenance_beside_the_study_s_own_lab_report(cfg, tmp_path):
    deck, ds = _remastered(cfg, tmp_path)
    _reuse_study(cfg, "REUSE", ds, ("grid", "wells"))
    con = db.connect(cfg.database)
    m = load(con, "REUSE")
    assert not [u for u in m["unrecognised"] if u.endswith("PROVENANCE.json")]
    cat = {f["original"]: f for f in store.files(con, "REUSE")}
    sha = remaster.status(cfg, "SPE1")["source"]["sha256"]
    for f in ("grid/SPE1CASE1.EGRID", "grid/SPE1CASE1_PROPS.GRDECL", "wells/wells.csv"):
        p = cat[f]["meta"]["provenance"]
        assert p["status"] == "reconstructed from a simulation deck: not an original measurement", f
        assert p["source"] == {"name": "SPE1CASE1.DATA", "sha256": sha} and p["unit_system"] == "FIELD"
        assert p["provenance_file"] == f"{f.split('/')[0]}/PROVENANCE.json"
    assert {cat[f"{k}/PROVENANCE.json"]["category"] for k in ("grid", "wells")} == {"provenance"}
    # the fluid is the study's own lab report, not the deck's PVT, and the deck's tables are nowhere
    fi, _ = store.fluid_input(con, "REUSE")
    assert fi["psat_lab"] == 131.7 and fi["source_file"].endswith("PVT lab report WELL-A.xlsx")
    assert con.execute("SELECT COUNT(*) FROM data_deck_rows").fetchone()[0] == 0
    assert m["datasets"]["wells"]["rows"] == 2 and m["datasets"]["pvt"]["rows"] == 1
    # what the datasets don't hold is said, never filled in
    issues = {(i["modeler"], i["severity"], i["item"]) for i in m["issues"]}
    assert {("well", "required", "perforations"), ("res", "required", "contacts")} <= issues, issues
    said = [i["message"] for i in m["issues"] if "reconstructed from a simulation deck" in i["message"]]
    assert len(said) == 2 and all("SPE1CASE1.DATA" in s for s in said), said
    assert not con.execute("SELECT COUNT(*) FROM data_contacts").fetchone()[0]
    assert not con.execute("SELECT COUNT(*) FROM data_perforations").fetchone()[0]
    con.close()


def test_a_dataset_changed_after_the_copy_is_said(cfg, tmp_path):
    deck, ds = _remastered(cfg, tmp_path)
    inbox = _reuse_study(cfg, "EDITED", ds, ("wells",))
    (inbox / "wells" / "wells.csv").write_text((inbox / "wells" / "wells.csv").read_text().replace(",10,10,", ",9,9,"))
    con = db.connect(cfg.database)
    m = load(con, "EDITED")
    assert any("wells/wells.csv isn't the file the Remaster wrote" in i["message"] for i in m["issues"])
    con.close()


def test_the_study_loads_and_builds_after_the_remaster_and_the_deck_are_gone(cfg, tmp_path, capsys):
    from arsnt.cli import _study_build
    from arsnt.core.errors import ToolError
    deck, ds = _remastered(cfg, tmp_path)
    _reuse_study(cfg, "KEEP", ds, ("grid", "wells"))
    con = db.connect(cfg.database)
    first = load(con, "KEEP")
    toml = _toml(cfg, tmp_path)
    assert _cli(capsys, toml, "remaster", "remove", "SPE1")[0] == 0
    shutil.move(deck.parent, tmp_path / "moved away")
    assert not (Path(cfg.file_store) / "remaster").exists() or not any((Path(cfg.file_store) / "remaster").iterdir())
    again = load(con, "KEEP")                                   # the inbox is the Study's own copy
    assert again["datasets"]["wells"] == first["datasets"]["wells"]
    assert store.verify(con, "KEEP")["not_ok"] == []
    cat = {f["original"]: f for f in store.files(con, "KEEP")}
    assert cat["wells/wells.csv"]["meta"]["provenance"]["source"]["name"] == "SPE1CASE1.DATA"
    # the data task waits for what the datasets don't hold, and says what: no model is built on a guess
    studies.start_task(con, "KEEP", "data", actor="engineer", cfg=cfg)
    with pytest.raises(ToolError, match="the data isn't ready for .*res, well") as e:
        studies.complete_task(con, "KEEP", "data", {}, actor="engineer", cfg=cfg)
    assert "item(s) still needed" in e.value.message
    # the grid builds from the Study's own copy, as `arsnt study build geo KEEP --import` does
    g = _study_build(cfg, con, "geo", "KEEP", grid_import={"files": [], "units": None, "grid_title": None})
    assert g["ok"] and g["version_id"], g
    h = con.execute("SELECT unit_system, spec_json FROM geo_model_versions WHERE id = ?", (g["version_id"],)).fetchone()
    assert h[0] == "METRIC" and json.loads(h[1])["data_source"] == {"study": "KEEP"}   # the feet converted
    con.close()


def test_a_remaster_of_spe9_leaves_the_study_of_the_same_name_as_it_was(cfg, tmp_path, capsys):
    import os
    pytest.importorskip("opm.simulators")
    if not os.environ.get("OPM_TESTS_DIR"):
        pytest.skip("set OPM_TESTS_DIR to an opm-tests checkout (tools/fetch_open_data.sh)")
    src = Path(os.environ["OPM_TESTS_DIR"]) / "spe9"
    deck = tmp_path / "spe9" / "SPE9.DATA"
    shutil.copytree(src, deck.parent, ignore=shutil.ignore_patterns("*.UNRST", "*.SMSPEC", "*.UNSMRY", "*.EGRID",
                                                                    "*.INIT"))
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "SPE9", "the engineer's own SPE9 study", actor="engineer")
    inbox = Path(studies.status(con, "SPE9")["study"]["folder"]) / "inbox"
    con.close()
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "notes.txt").write_text("the engineer's own file")
    toml = _toml(cfg, tmp_path)
    files = sorted(p for p in deck.parent.iterdir() if p.is_file())
    before = _state(cfg, *files)
    code, out, _ = _cli(capsys, toml, "remaster", "run", str(deck), "--name", "SPE9", "--rebuild", "--json")
    r = json.loads(out)
    assert code == 0 and r["status"] == "done", r["spoken_summary"]
    assert {s["name"]: s["status"] for s in r["stages"]} == dict.fromkeys(remaster.STAGES, "done")
    assert len(r["source"]["files"]) > 1                         # SPE9 includes files: each recorded with its hash
    assert _state(cfg, *files) == before
    code, out, _ = _cli(capsys, toml, "remaster", "run", str(deck), "--name", "SPE9", "--json")
    assert code == 0 and json.loads(out)["id"] == r["id"] and _state(cfg, *files) == before
    code, out, _ = _cli(capsys, toml, "projects", "--json")
    assert sorted((p["type"], p["name"]) for p in json.loads(out)["projects"]) == [("remaster", "SPE9"),
                                                                                    ("study", "SPE9")]
    assert _cli(capsys, toml, "remaster", "remove", "SPE9")[0] == 0
    assert _state(cfg, *files) == before
