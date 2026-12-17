"""The Core–Studio contract (#325): `arsnt contract`, the tables and commands it declares, the database states it
reports without changing the database, and the JSON of `review open` and `results open`."""
import hashlib
import json
import sqlite3

import pytest

from arsnt import __version__, contract
from arsnt.cli import main
from arsnt.core import db


def _toml(cfg, tmp_path):
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    return toml


def _run(capsys, *argv):
    capsys.readouterr()
    try:
        main(list(argv))
        code = 0
    except SystemExit as e:
        code = e.code or 0
    c = capsys.readouterr()
    return code, c.out, c.err


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_every_table_and_column_studio_reads_is_in_the_schema(cfg):
    """A rename or removal fails here: bump contract.CONTRACT and tell Studio, or keep the column."""
    con = db.connect(cfg.database)
    for table, columns in contract.READS.items():
        have = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
        assert have, f"table {table} is gone"
        assert set(columns) <= have, f"{table} lacks {set(columns) - have}"


def test_every_command_studio_runs_exists(capsys):
    for name, c in contract.COMMANDS.items():
        code, out, _ = _run(capsys, *name.split(), "--help")
        assert code == 0, name
        if c["json"] is not None:
            assert "--json" in out, f"{name} has no --json"


def test_contract_json_is_the_whole_output(cfg, tmp_path, capsys):
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "contract", "--json")
    r = json.loads(out)
    assert code == 0
    assert (r["arsnt"], r["contract"], r["schema"]) == (__version__, contract.CONTRACT, db.schema_version())
    assert r["workspace"]["state"] == "current" and r["workspace"]["schema"] == db.schema_version()
    assert set(contract.COMMANDS["contract"]["json"]) <= set(r)


def test_contract_without_a_workspace(monkeypatch, capsys):
    from arsnt.core import config as cfgmod
    monkeypatch.setattr(cfgmod, "DEFAULT_PATHS", [])          # not even ARSNT_CONFIG
    code, out, _ = _run(capsys, "contract", "--json")
    assert code == 0 and json.loads(out)["workspace"] is None
    code, _, err = _run(capsys, "--config", "/nonexistent/arsnt.toml", "contract")
    assert code == "/nonexistent/arsnt.toml: no such config file"


def test_an_upgraded_workspace_is_current_whatever_release_upgraded_it(cfg):
    """schema_by is the release that last migrated the schema: 1.1.1 has no migration, so a 1.1.0 workspace upgraded
    to it keeps schema_by 1.1.0. It's reported, never compared."""
    with sqlite3.connect(cfg.database) as con:
        con.execute("UPDATE arsnt_meta SET value = '1.1.0' WHERE key = 'schema_by'")
    s = contract.database_state(cfg.database)
    assert (s["state"], s["schema"], s["schema_by"], s["pending"]) == ("current", db.schema_version(), "1.1.0", [])


def test_pending_migrations_are_reported_not_applied(cfg, tmp_path, capsys):
    with sqlite3.connect(cfg.database) as con:
        con.execute("DROP TABLE arsnt_meta")
        con.execute(f"PRAGMA user_version = {db.schema_version() - 1}")
    before = _digest(cfg.database)
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "contract", "--json")
    ws = json.loads(out)["workspace"]
    assert code == 2
    assert ws["state"] == "upgrade" and ws["pending"] == ["arsnt_meta"] and ws["schema_by"] is None
    assert "backing it up first" in ws["message"] and "study list" in ws["message"]
    assert _digest(cfg.database) == before


def test_a_newer_database_is_refused_with_its_recovery(cfg):
    with sqlite3.connect(cfg.database) as con:
        con.execute(f"PRAGMA user_version = {db.schema_version() + 1}")
        con.execute("UPDATE arsnt_meta SET value = '9.0.0' WHERE key = 'schema_by'")
    before = _digest(cfg.database)
    s = contract.database_state(cfg.database)
    assert s["state"] == "newer" and "Install ARSNT 9.0.0 or later" in s["message"]
    assert _digest(cfg.database) == before


def test_missing_old_and_unreadable_databases(tmp_path):
    s = contract.database_state(tmp_path / "none.db", tmp_path / "arsnt.toml")
    assert s["state"] == "missing" and f"--config {tmp_path / 'arsnt.toml'} init-db" in s["message"]
    assert not (tmp_path / "none.db").exists()
    old = tmp_path / "old.db"
    with sqlite3.connect(old) as con:
        con.execute("CREATE TABLE decks (id INTEGER)")
    assert contract.database_state(old)["state"] == "unsupported"
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database" * 100)
    assert contract.database_state(junk)["state"] == "unreadable"


@pytest.mark.parametrize("target", [["--study", "Nope"], ["--run", "999"], ["--deck", "999", "--init"],
                                    ["--geo", "999"]])
def test_results_open_json_for_each_target(cfg, tmp_path, capsys, target):
    """Each of the ResInsight targets answers in JSON, an unknown study or deck too (they used to raise)."""
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "results", "open", *target, "--json")
    r = json.loads(out)
    assert code == 2 and r["ok"] is False and r["spoken_summary"].startswith("Nothing to open: ")


def test_results_open_json_success(cfg, tmp_path, capsys, monkeypatch):
    from arsnt import viewer
    monkeypatch.setattr(viewer, "open_in_resinsight", lambda *a, **k: {
        "ok": True, "pid": 4242, "command": ["ResInsight", "case.EGRID"], "case": "case.EGRID", "summary": True,
        "log": "rs.log", "spoken_summary": "Opened."})
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "results", "open", "--run", "1", "--json")
    r = json.loads(out)
    assert code == 0 and r["ok"] is True and r["pid"] == 4242


def test_review_open_json_line(cfg, tmp_path, capsys, monkeypatch):
    """The first stdout line is the JSON a program reads; then the server runs (stopped here at once)."""
    pytest.importorskip("opm.io")
    from arsnt.geo import review_app
    from tests.spe1_template import clone
    clone(cfg)
    vid = db.connect(cfg.database).execute("SELECT id FROM geo_model_versions ORDER BY id LIMIT 1").fetchone()[0]
    real = review_app.make_server

    def stopped(app, port=0):
        srv = real(app, port)
        srv.serve_forever = lambda: (_ for _ in ()).throw(KeyboardInterrupt)
        return srv
    monkeypatch.setattr(review_app, "make_server", stopped)
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "review", "open", "geo", str(vid),
                        "--no-open", "--port", "0", "--json")
    r = json.loads(out.splitlines()[0])
    assert code == 0
    assert set(contract.COMMANDS["review open"]["json"]) <= set(r)
    assert r["url"].startswith(f"http://127.0.0.1:{r['port']}/?version_id={vid}#token=")
    assert (r["kind"], r["version_id"], r["can_decide"]) == ("geo", vid, False)


def test_review_open_refuses_an_unknown_version(cfg, tmp_path, capsys):
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "review", "open", "geo", "999", "--no-open",
                        "--json")
    assert code == "geo version 999 not found" and out == ""


def test_results_open_declares_a_dry_run_that_builds_nothing():
    """Studio may look a view up without building it (#332): the option and the built field are declared."""
    from arsnt.contract import COMMANDS
    entry = COMMANDS["results open"]
    assert "[--dry-run]" in entry["args"]
    assert "nothing is built" in entry["exit"]["0"] and "built false" in entry["exit"]["2"]


def test_a_missing_database_is_refused_and_never_created(cfg, tmp_path, capsys):
    """A workspace whose database is gone: every command refuses it in one line, leaves no file, and the contract
    says `missing` with the way back; an empty file, what this left before, counts as missing too (#383)."""
    toml = str(_toml(cfg, tmp_path))
    cfg.database.unlink()
    for argv in (["study", "list"], ["study", "list"], ["data", "show", "SPE1"]):
        code, _, err = _run(capsys, "--config", toml, *argv)
        assert code == 2 and "No ARSNT database at" in err and "Traceback" not in err, (argv, err)
        assert not cfg.database.exists(), argv
    code, out, _ = _run(capsys, "--config", toml, "contract", "--json")
    ws = json.loads(out)["workspace"]
    assert code == 2 and ws["state"] == "missing" and "init-db" in ws["message"]
    cfg.database.touch()                                       # what `study list` left before the fix
    assert contract.database_state(cfg.database)["state"] == "missing"
    with pytest.raises(db.MissingDatabaseError, match="missing or empty"):
        db.connect(cfg.database)
    assert cfg.database.stat().st_size == 0
    db.init_db(cfg.database)                                   # init-db takes the empty file, as it always has
    assert contract.database_state(cfg.database)["state"] == "current"
