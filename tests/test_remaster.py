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
