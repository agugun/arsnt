"""Explicit draft registration CLI and read-only receipt lookup, never a decision."""
from contextlib import closing
import hashlib
import json
import subprocess
import sys

import pytest

from arsnt import contract
from arsnt.core import db, files, models
from arsnt.fluid import review_registry, review_store
from arsnt.fluid.review_receipt_transport import ARGS, FIELDS, RECEIPT_SCHEMA
from tests.test_fluid_qc_contract import _run, _toml
from tests.test_fluid_review_store import capture  # noqa: F401


def _command(cfg, tmp_path, capsys, action, review, *, version=None, rid=None, digest=None):
    inv = review.inventory
    return _run(capsys, "--config", str(_toml(cfg, tmp_path)), "fluid", action,
                str(inv.version_id if version is None else version), "--review-id",
                inv.review_id if rid is None else rid, "--inventory-sha256",
                inv.sha256 if digest is None else digest, "--json")


def _files(cfg):
    return {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}


def _ok(result):
    code, out, err = result
    assert code == 0 and not err
    return json.loads(out)


def _refused(result, message=""):
    code, out, err = result
    assert code == 1 and not out and err
    assert message in err


def _tables(con):
    return {name: con.execute(f"SELECT * FROM {name}").fetchall() for name in
            ("fluid_model_versions", "approvals", "review_feedback")}


def test_declared_subprocess_roundtrip_and_unchanged_engineering_state(cfg, tmp_path, capture):
    review, _ = capture
    inv = review.inventory
    config = str(_toml(cfg, tmp_path))
    def cli(*args):
        p = subprocess.run([sys.executable, "-m", "arsnt.cli", *args], text=True, capture_output=True, timeout=30)
        assert p.returncode == 0 and not p.stderr
        return json.loads(p.stdout)

    declaration = cli("contract", "--json")
    assert declaration["contract"] == 1 and declaration["schema"] == db.schema_version()
    for cmd in ("review-register", "review-receipt"):
        spec = declaration["commands"]["fluid " + cmd]
        assert spec["args"] == ARGS and set(spec["json"]) == set(FIELDS)
        assert spec["dataset_schema"] == {"name": RECEIPT_SCHEMA, "version": 1}
        assert set(spec["exit"]) == {"0", "1"}
    args = ["--config", config, "fluid"]
    summary = cli(*args, "review-data", str(inv.version_id), "--review-id", inv.review_id, "--json")
    assert summary["inventory_sha256"] == inv.sha256
    common = [str(inv.version_id), "--review-id", inv.review_id,
              "--inventory-sha256", summary["inventory_sha256"], "--json"]
    with closing(db.connect(cfg.database, upgrade=False)) as con:
        before = _tables(con)
        count = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    record = cli(*args, "review-register", *common)
    assert set(record) == set(contract.COMMANDS["fluid review-register"]["json"])
    assert record["source_check"] == "matched_at_capture"
    assert record["engineering_acceptance"] == "not_evaluated" and record["acceptance_enabled"] is False
    assert (record["version_id"], record["review_id"], record["inventory_sha256"]) == (
        inv.version_id, inv.review_id, inv.sha256)
    path = review_registry._path(cfg, inv.version_id, inv.review_id)
    assert record["file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    with closing(db.connect(cfg.database, upgrade=False)) as con:
        assert _tables(con) == before
        assert con.execute("SELECT COUNT(*) FROM files").fetchone()[0] == count + 1
        row = files.get_file(con, record["file_id"])
        assert row["kind"] == "other_input" and row["sha256"] == record["file_sha256"]
        assert con.execute("PRAGMA user_version").fetchone()[0] == db.schema_version()
        from arsnt.core.errors import ToolError
        with pytest.raises(ToolError, match="not a QC report"):
            models.check_qc_report(con, record["file_id"])
    before_db, before_store = cfg.database.read_bytes(), _files(cfg)
    historical = cli(*args, "review-receipt", *common)
    assert historical == dict(record, source_check="not_checked")
    assert cli(*args, "review-register", *common) == record
    assert cfg.database.read_bytes() == before_db and _files(cfg) == before_store


@pytest.mark.parametrize("change", ["stored", "lab"])
def test_historical_lookup_never_implies_current_source(cfg, tmp_path, capsys, capture, change):
    review, lab = capture
    record = _ok(_command(cfg, tmp_path, capsys, "review-register", review))
    if change == "stored":
        with closing(db.connect(cfg.database)) as con:
            con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (review.inventory.version_id,))
    else:
        lab.write_bytes(lab.read_bytes().replace(b"synthetic", b"changed"))
    before = cfg.database.read_bytes(), _files(cfg)
    assert _ok(_command(cfg, tmp_path, capsys, "review-receipt", review)) == dict(record, source_check="not_checked")
    _refused(_command(cfg, tmp_path, capsys, "review-register", review), "inventory changed")
    assert (cfg.database.read_bytes(), _files(cfg)) == before


@pytest.mark.parametrize("change", ["orphan", "bundle", "foreign", "ambiguous", "digest", "schema"])
def test_refuse_unregistered_or_corrupt_receipts(cfg, tmp_path, capsys, capture, change):
    review, _ = capture
    inv = review.inventory
    if change == "orphan":
        review_store.publish(cfg, inv.version_id, inv.review_id, inv.sha256)
    else:
        record = _ok(_command(cfg, tmp_path, capsys, "review-register", review))
        if change == "bundle":
            review_registry._path(cfg, inv.version_id, inv.review_id).write_bytes(b"tampered")
        elif change == "foreign":
            with closing(db.connect(cfg.database)) as con:
                con.execute("UPDATE files SET note='' WHERE id=?", (record["file_id"],))
        elif change == "ambiguous":
            with closing(db.connect(cfg.database)) as con:
                con.execute("INSERT INTO files(path, sha256, kind, size_bytes, note) "
                            "SELECT path, ?, kind, size_bytes, note FROM files WHERE id=?",
                            ("a"*64, record["file_id"]))
        elif change == "schema":
            with closing(db.connect(cfg.database, upgrade=False)) as con:
                con.execute("PRAGMA user_version=26")
    before = cfg.database.read_bytes(), _files(cfg)
    wrong = "a"*64 if change == "digest" else inv.sha256
    _refused(_command(cfg, tmp_path, capsys, "review-receipt", review, digest=wrong))
    if change != "orphan":
        _refused(_command(cfg, tmp_path, capsys, "review-register", review, digest=wrong))
    assert (cfg.database.read_bytes(), _files(cfg)) == before


@pytest.mark.parametrize("action", ["review-register", "review-receipt"])
def test_invalid_arguments_and_missing_workspace(cfg, tmp_path, capsys, capture, action):
    review, _ = capture
    before = cfg.database.read_bytes(), _files(cfg)
    for kwargs in ({"version": 0}, {"version": 999999}, {"rid": " "}, {"digest": "invalid"}):
        _refused(_command(cfg, tmp_path, capsys, action, review, **kwargs))
    assert (cfg.database.read_bytes(), _files(cfg)) == before
    database, store = tmp_path / "missing.db", tmp_path / "absent"
    conf = tmp_path / "missing.toml"
    conf.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{store}"\n')
    inv = review.inventory
    _refused(_run(capsys, "--config", str(conf), "fluid", action, str(inv.version_id),
                  "--review-id", inv.review_id, "--inventory-sha256", inv.sha256, "--json"))
    assert not database.exists() and not store.exists()


def test_registry_failure_cli_refusal_preserves_only_recoverable_orphan(cfg, tmp_path, capsys, capture):
    review, _ = capture
    inv = review.inventory
    with closing(db.connect(cfg.database)) as con:
        con.execute("CREATE TRIGGER refuse_receipt BEFORE INSERT ON files "
                    "WHEN NEW.note LIKE 'ARSNT fluid review receipt v1:%' "
                    "BEGIN SELECT RAISE(ABORT, 'simulated refusal'); END")
    _refused(_command(cfg, tmp_path, capsys, "review-register", review), "simulated refusal")
    _refused(_command(cfg, tmp_path, capsys, "review-receipt", review), "not registered")
    path = review_registry._path(cfg, inv.version_id, inv.review_id)
    raw = path.read_bytes()
    with closing(db.connect(cfg.database)) as con:
        con.execute("DROP TRIGGER refuse_receipt")
    record = _ok(_command(cfg, tmp_path, capsys, "review-register", review))
    assert record["file_sha256"] == hashlib.sha256(raw).hexdigest()
    assert path.read_bytes() == raw
