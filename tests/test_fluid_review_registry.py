"""Registered draft evidence, never an approval or engineering eligibility."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from arsnt.core import db, files, models, qc_policy as qc
from arsnt.core.errors import ToolError
from arsnt.fluid import review_registry as registry, review_store
from arsnt.fluid.review_inventory import read_workspace_fluid_review
from tests.test_fluid_review_store import capture  # noqa: F401


def _register(cfg, capture):
    inv = capture[0].inventory
    return registry.register_current(cfg, inv.version_id, inv.review_id, inv.sha256)


def _load(cfg, capture):
    inv = capture[0].inventory
    return registry.load_registered(cfg, inv.version_id, inv.review_id)


def _row(cfg, record):
    with closing(db.connect(cfg.database, upgrade=False)) as con:
        return files.get_file(con, record.file_id)


def test_exact_registered_receipt_and_historical_reload(cfg, capture):
    review, _ = capture
    inv = review.inventory
    with closing(db.connect(cfg.database, upgrade=False)) as con:
        before = con.execute("SELECT * FROM fluid_model_versions").fetchall()
        approvals = con.execute("SELECT * FROM approvals").fetchall()
        count = con.execute("SELECT count(*) FROM files").fetchone()[0]
    record = _register(cfg, capture)
    row = _row(cfg, record)
    assert row["kind"] == "other_input"
    assert row["note"] == registry._note(record.receipt)
    assert row["sha256"] == record.receipt.file_sha256
    path = registry._path(cfg, inv.version_id, inv.review_id)
    assert row["path"] == str(path) and row["size_bytes"] == path.stat().st_size
    assert _register(cfg, capture) == record
    with closing(db.connect(cfg.database, upgrade=False)) as con:
        with pytest.raises(ToolError, match="not a QC report"):
            models.check_qc_report(con, record.file_id)
        assert con.execute("SELECT count(*) FROM files").fetchone()[0] == count + 1
        assert con.execute("SELECT * FROM approvals").fetchall() == approvals
        assert con.execute("SELECT * FROM fluid_model_versions").fetchall() == before
        assert con.execute("PRAGMA user_version").fetchone()[0] == db.schema_version()
    before_db = cfg.database.read_bytes()
    before_store = {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}
    assert _load(cfg, capture) == (record, review)
    assert cfg.database.read_bytes() == before_db
    assert {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()} == before_store
    assert review.inventory.engineering_acceptance == "not_evaluated"


@pytest.mark.parametrize("change", ["stored", "lab"])
def test_changed_source_cannot_register_or_retry_historical(cfg, capture, change):
    review, lab = capture
    inv = review.inventory
    record = _register(cfg, capture)
    if change == "stored":
        with closing(db.connect(cfg.database)) as con:
            con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (inv.version_id,))
    else:
        lab.write_bytes(lab.read_bytes().replace(b"synthetic", b"changed"))
    assert _load(cfg, capture) == (record, review)
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        _register(cfg, capture)
    current = read_workspace_fluid_review(cfg, inv.version_id, inv.review_id)
    with pytest.raises(qc.PolicyError, match="different fluid review"):
        _register(cfg, (current, lab))
    assert _load(cfg, capture) == (record, review)


def test_concurrent_retries_one_file_record(cfg, capture):
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(lambda _: _register(cfg, capture), range(8)))
    assert len(set(records)) == 1
    assert _load(cfg, capture)[0] == records[0]


def test_db_failure_orphan_recovery_requires_fresh_identical_capture(cfg, capture):
    inv = capture[0].inventory
    with closing(db.connect(cfg.database)) as con:
        con.execute("""CREATE TRIGGER test_receipt_refusal BEFORE INSERT ON files
                       WHEN NEW.note LIKE 'ARSNT fluid review receipt v1:%'
                       BEGIN SELECT RAISE(ABORT, 'simulated registry failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="simulated registry failure"):
        _register(cfg, capture)
    path = registry._path(cfg, inv.version_id, inv.review_id)
    assert path.is_file()
    raw = path.read_bytes()
    with pytest.raises(qc.PolicyError, match="not registered"):
        _load(cfg, capture)
    with closing(db.connect(cfg.database)) as con:
        con.execute("DROP TRIGGER test_receipt_refusal")
    record = _register(cfg, capture)
    assert path.read_bytes() == raw
    assert _load(cfg, capture)[0] == record


def test_generic_registration_reserved_note_and_foreign_record(cfg, capture):
    inv = capture[0].inventory
    receipt = review_store.publish(cfg, inv.version_id, inv.review_id, inv.sha256)
    path = registry._path(cfg, inv.version_id, inv.review_id)
    with closing(db.connect(cfg.database)) as con:
        with pytest.raises(ToolError, match="reserved"):
            files.register_file(con, path, "qc_report", registry._note(receipt))
        with pytest.raises(ToolError, match="paths are reserved"):
            files.register_file(con, path, "qc_report", "unrelated")
        con.execute("INSERT INTO files(path,sha256,kind,size_bytes,note) VALUES (?,?,?,?,?)",
                    (str(path), receipt.file_sha256, "qc_report", path.stat().st_size, "unrelated"))
    with pytest.raises(qc.PolicyError, match="foreign"):
        _register(cfg, capture)
    with pytest.raises(qc.PolicyError, match="foreign"):
        _load(cfg, capture)


@pytest.mark.parametrize("change", ["digest", "size", "note", "ambiguous", "corrupt", "missing", "symlink"])
def test_registered_record_refuses_tamper_no_repair(cfg, capture, change):
    inv = capture[0].inventory
    record = _register(cfg, capture)
    path = registry._path(cfg, inv.version_id, inv.review_id)
    row = _row(cfg, record)
    with closing(db.connect(cfg.database)) as con:
        if change == "digest":
            con.execute("UPDATE files SET sha256=? WHERE id=?", ("a" * 64, record.file_id))
        elif change == "size":
            con.execute("UPDATE files SET size_bytes=1 WHERE id=?", (record.file_id,))
        elif change == "note":
            con.execute("UPDATE files SET note=? WHERE id=?",
                        (registry._note(replace(record.receipt, review_id="other")), record.file_id))
        elif change == "ambiguous":
            con.execute("INSERT INTO files(path,sha256,kind,size_bytes,note) VALUES (?,?,?,?,?)",
                        (str(path), "b" * 64, row["kind"], row["size_bytes"], row["note"]))
    if change == "corrupt":
        path.write_bytes(b"x" * row["size_bytes"])
    elif change == "missing":
        path.unlink()
    elif change == "symlink":
        other = path.with_suffix(".other")
        path.rename(other)
        path.symlink_to(other)
    with pytest.raises(qc.PolicyError):
        _load(cfg, capture)
    with pytest.raises(qc.PolicyError):
        _register(cfg, capture)
    if change == "missing":
        assert not path.exists()
    if change == "symlink":
        assert path.is_symlink()


def test_old_schema_and_unregistered_source_refused(cfg, capture):
    with closing(db.connect(cfg.database, upgrade=False)) as con:
        con.execute("PRAGMA user_version=26")
    before = cfg.database.read_bytes()
    with pytest.raises(qc.PolicyError, match="schema 26"):
        _register(cfg, capture)
    assert cfg.database.read_bytes() == before
    assert not (cfg.file_store / "fluid-review-v1").exists()


def test_registration_holds_writer_lock_during_capture(cfg, capture, monkeypatch):
    publish = review_store.publish
    attempts = []

    def check_lock(c, version, review_id, digest):
        with closing(sqlite3.connect(c.database, isolation_level=None, timeout=0)) as other:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("BEGIN IMMEDIATE")
        attempts.append(True)
        return publish(c, version, review_id, digest)

    monkeypatch.setattr(review_store, "publish", check_lock)
    assert _register(cfg, capture)
    assert attempts == [True]


def test_stale_first_registration_does_not_publish(cfg, capture):
    inv = capture[0].inventory
    with closing(db.connect(cfg.database)) as con:
        con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (inv.version_id,))
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        _register(cfg, capture)
    assert not (cfg.file_store / "fluid-review-v1").exists()
    with pytest.raises(qc.PolicyError, match="not registered"):
        _load(cfg, capture)
