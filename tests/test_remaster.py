"""Remaster (#355): an existing deck taken into files/remaster/<name>/, outside every Study, through stages; a Study's
inbox, files and database rows, and the source deck, are the same before and after every operation."""
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from arsnt import contract, remaster
from arsnt.cli import main
from arsnt.data import deck_extract
from tests.spe1_template import DECK


def _toml(cfg, tmp_path) -> str:
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    return str(toml)


def _cli(capsys, toml, *argv):
    capsys.readouterr()
    try:
        main(["--config", toml, *argv])
        code = 0
    except SystemExit as e:
        code = e.code or 0
    c = capsys.readouterr()
    return code, c.out, c.err


def _state(cfg, *decks: Path) -> dict:
    """Every row of every table in the workspace's database, every file of the file store but the Remasters', and
    the source decks' bytes and times."""
    con = sqlite3.connect(Path(cfg.database).resolve().as_uri() + "?mode=ro", uri=True)
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    rows = {t: con.execute(f'SELECT * FROM "{t}"').fetchall() for t in tables}
    con.close()
    store = Path(cfg.file_store)
    files = {str(p.relative_to(store)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(store.rglob("*")) if p.is_file() and p.relative_to(store).parts[0] != "remaster"}
    src = {str(d): (hashlib.sha256(d.read_bytes()).hexdigest(), d.stat().st_mtime_ns) for d in decks}
    return {"rows": rows, "files": files, "source": src}


def _source(tmp_path) -> Path:
    d = tmp_path / "source"
    d.mkdir()
    shutil.copy2(DECK, d / DECK.name)
    return d / DECK.name


def test_a_remaster_runs_reruns_and_is_removed_leaving_studies_as_they_were(cfg, spe1, tmp_path, capsys):
    """SPE1's deck remastered under the name of the workspace's SPE1 Study, rebuilt and compared, run again and
    removed: the Study's inbox, files and rows and the source deck never change."""
    pytest.importorskip("opm.simulators")
    toml, deck = _toml(cfg, tmp_path), _source(tmp_path)
    before = _state(cfg, deck)
    code, out, _ = _cli(capsys, toml, "remaster", "run", str(deck), "--name", "SPE1", "--rebuild", "--json")
    r = json.loads(out)
    assert code == 0 and r["ok"] and r["status"] == "done", r["spoken_summary"]
    assert set(contract.COMMANDS["remaster run"]["json"]) <= set(r)
    assert [s["name"] for s in r["stages"]] == list(remaster.STAGES)
    assert {s["name"]: s["status"] for s in r["stages"]} == dict.fromkeys(remaster.STAGES, "done")
    assert all(set(s) >= {"name", "status", "depends_on", "reason", "evidence"} for s in r["stages"])
    home = Path(cfg.file_store) / "remaster" / "SPE1"
    assert r["root"] == str(home) and r["type"] == "remaster" and r["id"].startswith("rm-")
    assert r["source"]["sha256"] == hashlib.sha256(deck.read_bytes()).hexdigest()
    pkg = Path(r["outputs"]["package"])
    assert pkg.parent == home / "raw" and deck_extract.check(pkg)["source"]["included"]
    report = json.loads((home / "reports" / "report.json").read_text())
    assert [(c["check"], c["status"], c["passed"]) for c in report["checks"]] == [
        ("deck", "done", True), ("static", "done", True), ("init", "done", True), ("dynamic", "done", True)]
    assert r["comparison"]["verdict"] == "match"                                                       # #393
    assert json.loads(json.dumps(r["comparison"]["checks"])) == report["checks"]
    init = next(c for c in r["comparison"]["checks"] if c["check"] == "init")["detail"]["records"]
    assert (init["original"]["step"], init["original"]["days"], init["rebuilt"]["step"], init["rebuilt"]["days"]) == \
        (0, 0.0, 0, 0.0)
    assert "**Verdict: match**" in Path(r["outputs"]["report"]).read_text()
    assert "reconstructed inputs, not original measurements" in Path(r["outputs"]["report"]).read_text()
    assert _state(cfg, deck) == before
    assert not list((home / "work").glob("*.db-wal"))                  # its private database is closed

    code, out, _ = _cli(capsys, toml, "projects", "--json")
    assert code == 0 and sorted((p["type"], p["name"]) for p in json.loads(out)["projects"]) == [
        ("remaster", "SPE1"), ("study", "SPE1")]

    code, out, _ = _cli(capsys, toml, "remaster", "run", str(deck), "--name", "SPE1", "--json")   # again, no rebuild
    again = json.loads(out)
    assert code == 0 and again["id"] == r["id"] and again["created"] == r["created"]
    st = {s["name"]: s for s in again["stages"]}
    assert st["rebuild"]["status"] == st["compare"]["status"] == "skipped"
    assert "--rebuild" in st["rebuild"]["reason"]
    assert again["comparison"]["verdict"] == "not_run" and "--rebuild" in again["comparison"]["reason"]
    assert not (home / "work" / "run_source").exists()                  # the earlier run's folder, replaced whole
    assert [p.name for p in (Path(cfg.file_store) / "remaster").iterdir()] == ["SPE1"]
    assert _state(cfg, deck) == before

    code, out, _ = _cli(capsys, toml, "remaster", "status", "SPE1", "--json")
    assert code == 0 and json.loads(out)["updated"] == again["updated"]
    code, out, _ = _cli(capsys, toml, "remaster", "remove", "SPE1", "--json")
    assert code == 0 and json.loads(out)["removed"] == str(home) and not home.exists()
    assert _state(cfg, deck) == before
    code, out, _ = _cli(capsys, toml, "projects", "--json")
    assert [(p["type"], p["name"]) for p in json.loads(out)["projects"]] == [("study", "SPE1")]


def test_a_failed_extraction_is_recorded_and_stops_what_depends_on_it(cfg, tmp_path, capsys):
    toml = _toml(cfg, tmp_path)
    deck = tmp_path / "BROKEN.DATA"
    deck.write_text("RUNSPEC\nDIMENS\n 10 10 /\nTHIS IS NOT A DECK\n")
    before = _state(cfg, deck)
    code, out, _ = _cli(capsys, toml, "remaster", "run", str(deck), "--name", "BROKEN", "--rebuild", "--json")
    r = json.loads(out)
    assert code == 2 and not r["ok"] and r["status"] == "failed"
    st = {s["name"]: s for s in r["stages"]}
    assert st["inspect"]["status"] == "done" and st["extract"]["status"] == "failed" and st["extract"]["reason"]
    assert (st["package"]["status"], st["package"]["reason"]) == ("skipped", "extract did not finish")
    assert (st["rebuild"]["status"], st["rebuild"]["reason"]) == ("skipped", "package did not finish")
    assert (st["compare"]["status"], st["compare"]["reason"]) == ("skipped", "rebuild did not finish")
    assert r["comparison"] == {"verdict": "not_run", "checks": [], "reason": "rebuild did not finish"}
    assert st["report"]["status"] == "done" and r["outputs"]["package"] is None
    home = Path(r["root"])
    assert not (home / "raw").exists() and "| extract | failed |" in (home / "reports" / "report.md").read_text()
    code, out, _ = _cli(capsys, toml, "remaster", "status", "BROKEN", "--json")
    assert code == 2 and json.loads(out)["status"] == "failed"
    assert _state(cfg, deck) == before


@pytest.mark.parametrize("argv, message", [
    (["remaster", "run", "{deck}", "--name", "../x"], "a Remaster name is"),
    (["remaster", "run", "{tmp}/none.DATA", "--name", "X"], "no deck at"),
    (["remaster", "run", "{deck}", "--name", "taken"], "isn't a Remaster"),
    (["remaster", "status", "nope"], "no Remaster nope"),
    (["remaster", "remove", "nope"], "no Remaster nope"),
])
def test_refusals_write_nothing(cfg, tmp_path, capsys, argv, message):
    toml, deck = _toml(cfg, tmp_path), _source(tmp_path)
    taken = Path(cfg.file_store) / "remaster" / "taken"
    taken.mkdir(parents=True)
    (taken / "mine.txt").write_text("not a Remaster")
    before = _state(cfg, deck)
    code, out, err = _cli(capsys, toml, *[a.format(deck=deck, tmp=tmp_path) for a in argv])
    assert code == 2 and out == "" and message in err, err
    assert sorted(p.name for p in taken.parent.iterdir()) == ["taken"] and (taken / "mine.txt").exists()
    assert _state(cfg, deck) == before


# ---------------------------------------------------------------- #387: the copyable datasets
HISTORY_TAIL = """WCONHIST
\t'PROD' 'OPEN' 'ORAT' 15000 100 20000 /
/
WCONINJH
\t'INJ' 'GAS' 'OPEN' 90000 /
/
TSTEP
31 28 /
WCONHIST
\t'PROD' 'OPEN' 'ORAT' 12000 200 18000 /
/
TSTEP
31 30 /
END
"""


def _history_deck(tmp_path) -> Path:
    """SPE1 under history control for four months: PROD's oil, water and gas rates change on 1 March."""
    s = DECK.read_text()
    p = tmp_path / "hist" / "SPE1H.DATA"
    p.parent.mkdir()
    p.write_text(s[:s.index("WCONPROD")] + HISTORY_TAIL)
    return p


def _deck(name, tmp_path) -> Path:
    import os
    if name == "SPE9":
        d = os.environ.get("OPM_TESTS_DIR")
        if not d:
            pytest.skip("set OPM_TESTS_DIR to an opm-tests checkout (tools/fetch_open_data.sh)")
        return Path(d) / "spe9" / "SPE9.DATA"
    return _history_deck(tmp_path) if name == "SPE1H" else _source(tmp_path)


def _expand(tokens) -> list[float]:
    out = []
    for t in map(str, tokens):
        n, _, v = t.rpartition("*")
        out += [float(v)] * (int(n) if n else 1)
    return out


@pytest.mark.parametrize("name, kinds", [("SPE1", {"grid", "wells", "controls"}),
                                         ("SPE9", {"grid", "wells", "controls"}),
                                         ("SPE1H", {"grid", "wells", "history"})])
def test_each_dataset_loads_in_a_study_and_holds_the_deck_s_values(cfg, tmp_path, name, kinds):
    """The datasets copied by hand into a new Study's inbox: `data load` reads them, converting the deck's FIELD
    units, and the Study's wells, controls, history and grid are the deck's (#387)."""
    pytest.importorskip("opm.simulators")
    import numpy as np
    from opm.io.ecl_state import EclipseState
    from opm.io.parser import Parser

    from arsnt.core import db, studies
    from arsnt.data.load import load
    from arsnt.data.units import M_PER_FT, PSI, SCF, STB
    from arsnt.geo.grid_import import read_files, study_grid_files
    from arsnt.reports.deck_model_report import read_grdecl_array
    deck = _deck(name, tmp_path)
    r = remaster.run(cfg, deck, name)
    assert r["ok"], r["spoken_summary"]
    ds = {d["kind"]: d for d in r["outputs"]["datasets"]}
    assert {k for k, d in ds.items() if d["copyable"]} == kinds
    assert {k: ds[k]["copyable"] for k in ("pvt", "scal", "completions")} == dict.fromkeys(("pvt", "scal",
                                                                                            "completions"), False)
    for k in kinds:
        prov = json.loads((Path(ds[k]["path"]) / "PROVENANCE.json").read_text())
        assert prov["status"].startswith("reconstructed from a simulation deck") and prov["unit_system"] == "FIELD"
        assert prov["source"]["sha256"] == r["source"]["sha256"] and set(prov["files"]) == set(ds[k]["files"]) - {
            "PROVENANCE.json"}
    assert all(ds[k]["depends_on"] == ["wells"] for k in kinds & {"controls", "history"})

    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "USE", "reuse a remastered deck's data", actor="engineer")
    inbox = Path(studies.status(con, "USE")["study"]["folder"]) / "inbox"
    for k in kinds:                                             # the engineer copies the folders by hand
        shutil.copytree(ds[k]["path"], inbox / k)
    load(con, "USE")
    pkg = Path(r["outputs"]["package"])
    m = json.loads((pkg / "manifest.json").read_text())
    tab = lambda t: json.loads((pkg / m["tables"]["well"][t]["file"]).read_text())  # noqa: E731
    wells = {w["well_name"]: w for w in tab("wells")}
    got = {x["well_name"]: dict(x) for x in con.execute("SELECT * FROM data_wells")}
    assert set(got) == set(wells)
    for w, x in wells.items():
        assert (got[w]["i"], got[w]["j"], got[w]["well_type"], got[w]["phase"]) == (
            x["head_i"], x["head_j"], x["well_type"], x["preferred_phase"])
        assert got[w]["ref_depth"] == pytest.approx(x["ref_depth"] * M_PER_FT, rel=1e-12)
    events = tab("well_events")
    if "controls" in kinds:
        want = {}
        for e in events:
            if e["mode"] == "PREDICTION" and e["status"] == "OPEN":
                inj = "inj_rate" in e
                gas = (wells[e["well_name"]]["preferred_phase"] == "GAS") if inj else e["control"] == "GRAT"
                rate = e["inj_rate"] if inj else e[{"ORAT": "oil_rate", "WRAT": "water_rate", "GRAT": "gas_rate",
                                                    "LRAT": "liquid_rate"}[e["control"]]]
                want[(e["well_name"], e["event_date"])] = (e["control"], rate * (1e3 * SCF if gas else STB),
                                                           e["bhp"] * PSI)
        rows = {(x["well_name"], x["date"][:10]): (x["control"], x["rate"], x["bhp"])
                for x in con.execute("SELECT * FROM data_controls")}
        assert set(rows) == set(want) and len(rows) == sum(1 for _ in con.execute("SELECT 1 FROM data_controls"))
        for key, (c, q, b) in want.items():
            assert rows[key][0] == c and rows[key][1:] == pytest.approx((q, b), rel=1e-12), key
    if "history" in kinds:
        h = {(x["well_name"], x["date"][:10]): dict(x) for x in con.execute("SELECT * FROM data_production")}
        assert h[("PROD", "2015-01-01")]["oil"] == pytest.approx(15000 * 31 * STB, rel=1e-12)
        assert h[("PROD", "2015-03-01")]["water"] == pytest.approx(200 * 31 * STB, rel=1e-12)
        assert h[("PROD", "2015-04-01")]["gas"] == pytest.approx(18000 * 30 * 1e3 * SCF, rel=1e-12)
        assert h[("INJ", "2015-02-01")]["gas_inj"] == pytest.approx(90000 * 28 * 1e3 * SCF, rel=1e-12)
        assert len(h) == 8                                      # two wells, January to April
    if "grid" in kinds:
        g = read_files(study_grid_files(con, "USE")[0])
        n = g.nx * g.ny * g.nz
        assert (g.nx, g.ny, g.nz) == (m["grid"]["nx"], m["grid"]["ny"], m["grid"]["nz"]) and g.fmt == "egrid"
        for p in m["props"]:
            if p["keyword"] in g.arrays:
                want = read_grdecl_array(pkg / p["file"], n) if "file" in p else np.full(n, float(p["const_value"]))
                assert np.array_equal(_expand(g.arrays[p["keyword"]]), np.asarray(want, float)), p["keyword"]
        assert {"PORO", "PERMX", "PERMY", "PERMZ"} <= set(g.arrays)
        z = np.asarray(g.zcorn, float).reshape(g.nz, 2, g.ny, 2, g.nx, 2).mean(axis=(1, 3, 5))
        eg = EclipseState(Parser().parse(str(deck))).grid()
        depth = np.array([[[eg.getCellDepth(i, j, k) for i in range(g.nx)] for j in range(g.ny)]
                          for k in range(g.nz)])
        assert z * M_PER_FT == pytest.approx(depth, rel=1e-6)    # the EGRID's corners are single precision
    con.close()
