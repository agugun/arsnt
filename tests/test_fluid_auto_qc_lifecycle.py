"""Exact submission lifecycle and retry, not engineering acceptance (#624)."""
from contextlib import closing
import hashlib
import json

import pytest

from arsnt.core import db, models, qc_policy as qc
from arsnt.fluid import capture_lifecycle as lifecycle, review_registry as registry
from arsnt.fluid.auto_review_transport import read_auto_review, read_auto_qc_status, retry_auto_qc
from arsnt.servers.data_server import DataService
from tests.test_fluid_auto_qc import imported, submit  # noqa: F401
from tests.test_fluid_qc_contract import _run, _toml


def justified(con, vid):
    """A test justification of each material warning, which an approval needs (#815)."""
    from arsnt.core.warning_review import findings as qc_findings
    return {f["finding"]: "test" for f in qc_findings(con, "fluid", models.header(con, "fluid", vid))
            if f["needs_justification"]}


def _pending(cfg, imported):
    vid, rid = imported
    with closing(db.connect(cfg.database)) as con:
        header = models.submit_for_review(con, "fluid", vid, rid, accept_validator_errors=True)
    return vid, rid, header["qc_ready_at"]


def _history(cfg, identity):
    with closing(db.connect(cfg.database)) as con:
        return [r[0] for r in con.execute(
            "SELECT outcome FROM audit_log WHERE tool=? AND profile=? AND args_sha256=? ORDER BY id",
            (lifecycle.TOOL, lifecycle.PROFILE, lifecycle.submission_key(*identity)))]


def _header(cfg, vid):
    with closing(db.connect(cfg.database)) as con:
        return models.header(con, "fluid", vid)


def _files(cfg):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in cfg.file_store.rglob("*") if p.is_file()}


def test_pending_atomic_and_original_discovery_unchanged(cfg, imported):
    vid = imported[0]
    assert read_auto_qc_status(cfg, vid)["state"] == "not_submitted"
    identity = _pending(cfg, imported)
    before = cfg.database.read_bytes(), _files(cfg)
    status = read_auto_qc_status(cfg, vid)
    assert status["state"] == "pending" and status["retry_allowed"]
    assert (status["version_id"], status["report_file_id"], status["submitted_at"]) == identity
    assert status["review_id"] == registry.submission_review_id(*identity)
    assert status["receipt"] is None and status["engineering_acceptance"] == "not_evaluated"
    assert read_auto_review(cfg, vid)["state"] == "not_registered"
    assert _history(cfg, identity) == ["pending"]
    assert (cfg.database.read_bytes(), _files(cfg)) == before
    with closing(db.connect(cfg.database)) as con:
        # Existing freeze guard remains intact: lifecycle never edits the header.
        import sqlite3
        with pytest.raises(sqlite3.IntegrityError, match="frozen"):
            con.execute("UPDATE fluid_model_versions SET qc_json='{}' WHERE id=?", (vid,))


def test_submission_failure_is_durable_and_retry_recovers(cfg, imported, monkeypatch):
    def fail(*args):
        raise OSError("private local path must not appear in result")

    svc = DataService("import", cfg)
    with closing(svc.con), monkeypatch.context() as m:
        m.setattr(registry, "register_submission", fail)
        original = submit(svc, imported)
    assert original["ok"] and original["structured_qc"]["status"] == "failed"
    identity = (*imported, original["header"]["qc_ready_at"])
    assert _history(cfg, identity) == ["pending", "failed"]
    failed = read_auto_qc_status(cfg, imported[0])
    assert failed["state"] == "failed" and failed["receipt"] is None and failed["retry_allowed"]
    assert "private" not in json.dumps(failed)
    header = _header(cfg, imported[0])
    recovered = retry_auto_qc(cfg, *identity)
    assert recovered["state"] == "captured" and recovered["engineering_acceptance"] == "not_evaluated"
    assert _header(cfg, imported[0]) == header
    captured = read_auto_qc_status(cfg, imported[0])
    assert captured["state"] == "captured" and not captured["retry_allowed"]
    assert captured["receipt"] == recovered["receipt"]
    assert _history(cfg, identity) == ["pending", "failed", "captured"]
    frozen = cfg.database.read_bytes(), _files(cfg)
    assert retry_auto_qc(cfg, *identity) == recovered
    assert not registry.record_submission_failure(cfg, *identity)
    assert (cfg.database.read_bytes(), _files(cfg)) == frozen


def test_failed_retry_records_failure_and_safe_diagnostic(cfg, imported, monkeypatch):
    identity = _pending(cfg, imported)
    monkeypatch.setattr(registry, "register_submission",
                        lambda *_: (_ for _ in ()).throw(OSError("/private/secret")))
    with pytest.raises(qc.PolicyError, match="capture failed") as exc:
        retry_auto_qc(cfg, *identity)
    assert "/private/secret" not in str(exc.value)
    assert read_auto_qc_status(cfg, imported[0])["state"] == "failed"
    assert _history(cfg, identity) == ["pending", "failed"]


def test_storage_failure_while_recording_leaves_pending(cfg, imported, monkeypatch):
    def fail(*_):
        raise OSError("storage unavailable")
    monkeypatch.setattr(registry, "register_submission", fail)
    monkeypatch.setattr(registry, "record_submission_failure", fail)
    svc = DataService("import", cfg)
    with closing(svc.con):
        response = submit(svc, imported)
    assert response["ok"] and response["structured_qc"]["status"] == "failed"
    assert read_auto_qc_status(cfg, imported[0])["state"] == "pending"


def test_stale_and_draft_operations_cannot_touch_new_submission(cfg, imported):
    identity = _pending(cfg, imported)
    with closing(db.connect(cfg.database)) as con:
        models.return_to_draft(con, "fluid", imported[0])
    assert read_auto_qc_status(cfg, imported[0])["state"] == "not_submitted"
    with pytest.raises(qc.PolicyError, match="submission changed"):
        retry_auto_qc(cfg, *identity)
    new_identity = _pending(cfg, imported)
    assert new_identity != identity
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError, match="submission changed"):
        retry_auto_qc(cfg, *identity)
    assert not registry.record_submission_failure(cfg, *identity)
    assert _history(cfg, identity) == ["pending"]
    assert _history(cfg, new_identity) == ["pending"]
    assert (cfg.database.read_bytes(), _files(cfg)) == before


def test_approved_submission_cannot_be_retried(cfg, imported):
    identity = _pending(cfg, imported)
    vid, rid, stamp = identity
    with closing(db.connect(cfg.database)) as con:
        models.decide(con, "fluid", vid, "approved", "engineer", rid, "reviewed", justifications=justified(con, vid))
    before = cfg.database.read_bytes(), _files(cfg)
    status = read_auto_qc_status(cfg, vid)
    assert status["state"] == "pending" and not status["retry_allowed"]
    with pytest.raises(qc.PolicyError, match="submission changed"):
        retry_auto_qc(cfg, *identity)
    assert not registry.record_submission_failure(cfg, *identity)
    assert (cfg.database.read_bytes(), _files(cfg)) == before


def test_old_submission_unknown_then_explicit_retry(cfg, imported, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(lifecycle, "record", lambda *_: None)
        identity = _pending(cfg, imported)
    old = read_auto_qc_status(cfg, imported[0])
    assert old["state"] == "not_registered" and old["retry_allowed"]
    assert retry_auto_qc(cfg, *identity)["state"] == "captured"
    assert _history(cfg, identity) == ["captured"]


def test_corrupt_receipt_cannot_be_repaired(cfg, imported):
    identity = _pending(cfg, imported)
    retry_auto_qc(cfg, *identity)
    path = next((cfg.file_store / "fluid-review-v1").glob("*.json"))
    path.write_bytes(path.read_bytes() + b" ")
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError):
        read_auto_qc_status(cfg, imported[0])
    with pytest.raises(qc.PolicyError, match="refused or failed"):
        retry_auto_qc(cfg, *identity)
    assert _history(cfg, identity) == ["pending", "captured"]
    assert (cfg.database.read_bytes(), _files(cfg)) == before


def test_missing_file_store_preserves_pending_observation(cfg, imported, monkeypatch, tmp_path):
    from dataclasses import replace
    identity = _pending(cfg, imported)
    missing = replace(cfg, file_store=tmp_path / "does-not-exist")
    assert read_auto_qc_status(missing, imported[0])["state"] == "pending"
    with pytest.raises(qc.PolicyError):
        retry_auto_qc(missing, *identity)
    assert read_auto_qc_status(missing, imported[0])["state"] == "failed"


def test_cli_status_retry_contract_and_refusal(cfg, imported, capsys, tmp_path):
    from arsnt.contract import COMMANDS
    from arsnt.fluid import auto_review_transport as transport

    identity = _pending(cfg, imported)
    vid, rid, stamp = identity
    base = ("--config", str(_toml(cfg, tmp_path)), "fluid")
    code, out, err = _run(capsys, *base, "auto-qc-status", str(vid), "--json")
    assert code == 0 and not err
    status = json.loads(out)
    assert set(status) == set(COMMANDS["fluid auto-qc-status"]["json"]) == set(transport.STATUS_FIELDS)
    assert status["state"] == "pending"
    args = (*base, "retry-auto-qc", str(vid), "--report-id", str(rid), "--submitted-at")
    code, out, err = _run(capsys, *args, "wrong", "--json")
    assert code == 1 and not out and "submission changed" in err
    code, out, err = _run(capsys, *args, stamp, "--json")
    assert code == 0 and not err
    result = json.loads(out)
    assert set(result) == set(COMMANDS["fluid retry-auto-qc"]["json"]) == set(transport.RETRY_FIELDS)
    assert result["state"] == "captured"
    assert result["engineering_acceptance"] == "not_evaluated"


def test_failed_legacy_submission_does_not_record_pending(cfg, imported):
    from arsnt.core.errors import ToolError

    vid, _ = imported
    with closing(db.connect(cfg.database)) as con:
        with pytest.raises(ToolError):
            models.submit_for_review(con, "fluid", vid, 999999, accept_validator_errors=True)
        assert con.execute("SELECT COUNT(*) FROM audit_log WHERE tool=?", (lifecycle.TOOL,)).fetchone()[0] == 0
    assert read_auto_qc_status(cfg, vid)["state"] == "not_submitted"


def test_changed_source_does_not_recapture_registered_evidence(cfg, imported):
    identity = _pending(cfg, imported)
    retry_auto_qc(cfg, *identity)
    payload = next(cfg.file_store.rglob("payload.json"))
    payload.write_bytes(payload.read_bytes() + b" ")
    before = cfg.database.read_bytes(), _files(cfg)
    status = read_auto_qc_status(cfg, imported[0])
    assert status["state"] == "stale" and not status["retry_allowed"] and status["receipt"] is None
    with pytest.raises(qc.PolicyError):
        retry_auto_qc(cfg, *identity)
    assert (cfg.database.read_bytes(), _files(cfg)) == before


def test_status_refusal_does_not_expose_report_path(cfg, imported, capsys, tmp_path):
    identity = _pending(cfg, imported)
    retry_auto_qc(cfg, *identity)
    with closing(db.connect(cfg.database)) as con:
        path = con.execute("SELECT path FROM files WHERE id=?", (imported[1],)).fetchone()[0]
    from pathlib import Path
    Path(path).unlink()
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)),
                          "fluid", "auto-qc-status", str(imported[0]), "--json")
    assert code == 1 and not out and "refused" in err and path not in err


def test_audit_pending_rolls_back_if_submission_cannot_commit(cfg, imported, monkeypatch):
    def fail_after_record(con, *args):
        original(con, *args)
        raise RuntimeError("simulated interruption before commit")

    original = lifecycle.record
    monkeypatch.setattr(lifecycle, "record", fail_after_record)
    with pytest.raises(RuntimeError, match="interruption"):
        _pending(cfg, imported)
    with closing(db.connect(cfg.database)) as con:
        assert con.execute("SELECT COUNT(*) FROM audit_log WHERE tool=?", (lifecycle.TOOL,)).fetchone()[0] == 0
    assert _header(cfg, imported[0])["status"] == "draft"
