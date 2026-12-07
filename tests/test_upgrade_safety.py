"""Upgrades never lose a study (#157): a database made by an earlier release is backed up before it is migrated,
the migrations are all-or-nothing, and a database a later release upgraded is refused, never opened."""
import sqlite3
import subprocess
import tarfile

import pytest

from arsnt import __version__
from arsnt.core import db


@pytest.fixture
def backups(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    return tmp_path / "share" / "arsnt" / "backups"


def _old_db(tmp_path, drop=("arsnt_meta", "scenarios")):
    """A workspace whose database lacks the last migrations, as one an earlier release made."""
    ws = tmp_path / "ws"
    path = ws / "data" / "opm.db"
    db.init_db(path)
    (ws / "arsnt.toml").write_text('[paths]\ndatabase = "data/opm.db"\n')
    con = sqlite3.connect(path)
    for t in drop:
        con.execute(f"DROP TABLE {t}")
    con.execute("PRAGMA user_version = 0")
    con.execute("INSERT INTO studies(name, requirement, spec_json, folder) VALUES ('KEEP', 'a study an upgrade must not lose', '{}', '/s')")
    con.commit()
    con.close()
    return path


def _dump(path) -> list[str]:
    con = sqlite3.connect(path)
    try:
        return list(con.iterdump()) + [f"user_version={con.execute('PRAGMA user_version').fetchone()[0]}"]
    finally:
        con.close()


def test_upgrade_backs_up_then_migrates(tmp_path, backups, capsys):
    path = _old_db(tmp_path)
    before = _dump(path)
    con = db.connect(path)
    assert not db.pending(con)
    assert con.execute("PRAGMA user_version").fetchone()[0] == db.schema_version()
    assert con.execute("SELECT value FROM arsnt_meta WHERE key='schema_by'").fetchone()[0] == __version__
    assert con.execute("SELECT name FROM studies").fetchone()[0] == "KEEP"
    con.close()
    archive, = backups.glob(f"ws-before-{__version__}-*.tar.gz")
    assert str(archive) in capsys.readouterr().err                   # it says where
    with tarfile.open(archive) as tar:
        assert {"opm.db", "arsnt.toml", "manifest.json"} <= set(tar.getnames())
        tar.extract("opm.db", tmp_path / "restored")
    assert _dump(tmp_path / "restored" / "opm.db") == before          # the backup is the database as it was


def test_current_database_no_backup(tmp_path, backups):
    path = tmp_path / "opm.db"
    db.init_db(path)
    db.connect(path).close()
    db.connect(path).close()
    assert not backups.exists() or not list(backups.iterdir())


def test_failed_migration_leaves_the_database_as_it_was(tmp_path, backups, monkeypatch):
    path = _old_db(tmp_path)
    before = _dump(path)
    # the last migration breaks after the earlier ones in this run already changed the database
    monkeypatch.setattr(db, "MIGRATIONS", [*db.MIGRATIONS, ("zz_broken", "CREATE TABLE zz_broken (x); SELECT nope();")])
    with pytest.raises(db.MigrationError, match="Nothing was changed") as e:
        db.connect(path)
    assert _dump(path) == before                                      # scenarios and arsnt_meta not left half-made
    archive, = backups.glob("ws-before-*.tar.gz")
    assert str(archive) in e.value.message and f"-O opm.db > {path}" in e.value.message
    restored = tmp_path / "restored.db"
    subprocess.run(f"tar -xzf {archive} -O opm.db > {restored}", shell=True, check=True)   # the restore it names
    assert _dump(restored) == before


def test_newer_database_refused(tmp_path):
    path = tmp_path / "opm.db"
    db.init_db(path)
    con = sqlite3.connect(path)
    con.execute(f"PRAGMA user_version = {db.schema_version() + 1}")
    con.execute("UPDATE arsnt_meta SET value = '9.9.0' WHERE key = 'schema_by'")
    con.commit()
    con.close()
    before = _dump(path)
    with pytest.raises(db.NewerSchemaError, match="upgraded by ARSNT 9.9.0") as e:
        db.connect(path)
    assert "doesn't open it" in e.value.message
    assert _dump(path) == before


def test_two_processes_upgrade_once(tmp_path, backups):
    path = _old_db(tmp_path)
    a = db.connect(path, upgrade=False)
    b = db.connect(path, upgrade=False)
    assert db.migrate(a, backup_of=path) == ["scenarios", "arsnt_meta"]
    assert db.migrate(b, backup_of=path) == []                       # the second finds nothing to do
    assert len(list(backups.glob("*.tar.gz"))) == 1


def test_statements_keep_triggers_whole():
    sql = ("CREATE TABLE t (x);\nCREATE TRIGGER g BEFORE INSERT ON t BEGIN SELECT RAISE(ABORT, 'no; never'); END;\n"
           "CREATE INDEX i ON t(x);")
    assert [s.split()[1] for s in db._statements(sql)] == ["TABLE", "TRIGGER", "INDEX"]


def test_every_migration_splits():
    for name, sql in db.MIGRATIONS:
        assert list(db._statements(sql)), name
