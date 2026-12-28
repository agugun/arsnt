"""Automatic structured QC is draft evidence, not engineering acceptance."""
from contextlib import closing
from dataclasses import replace

import pytest

from arsnt.core import db, models, qc_policy as qc
from arsnt.fluid import review_registry as registry
from arsnt.servers.data_server import DataService
from tests.test_fluid_qc_contract import _notebook
from tests.test_fluid_qc_dataset import populate


@pytest.fixture
def imported(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(
            con, "fluid", "import", {"unit_system": "METRIC", "phases": "OIL,WATER,GAS"},
            origin="imported")["version_id"]
        populate(con, vid)
        _, rid, _, _ = _notebook(con, cfg, vid)
    return vid, rid


def submit(svc, imported):
    return svc.submit_for_review("fluid", *imported, accept_validator_errors=True)


def test_submission_publishes_exact_draft_and_resubmission_retains_history(cfg, imported):
    vid, rid = imported
    svc = DataService("import", cfg)
    with closing(svc.con):
        first = submit(svc, imported)
        detail = first["structured_qc"]
        assert detail["status"] == "captured", detail
        assert detail["engineering_acceptance"] == "not_evaluated"
        assert first["header"]["status"] == "qc_ready"
        assert detail["review_id"] == registry.submission_review_id(vid, rid, first["header"]["qc_ready_at"])
        record, review = registry.load_registered(cfg, vid, detail["review_id"])
        assert record.file_id == detail["file_id"]
        assert record.receipt.file_sha256 == detail["file_sha256"]
        assert review.inventory.sha256 == detail["inventory_sha256"]
        assert len(review.inventory.scopes) == 6
        assert registry.register_submission(cfg, vid, rid, detail["qc_ready_at"]) == record
        with pytest.raises(qc.PolicyError, match="reserved"):
            registry.register_current(cfg, vid, detail["review_id"], detail["inventory_sha256"])
        svc.return_to_draft("fluid", vid)
        with pytest.raises(qc.PolicyError, match="submission changed"):
            registry.register_submission(cfg, vid, rid, detail["qc_ready_at"])
        second = submit(svc, imported)["structured_qc"]
        assert second["status"] == "captured"
        assert second["review_id"] != detail["review_id"]
        assert second["file_id"] != detail["file_id"]
        assert registry.load_registered(cfg, vid, detail["review_id"]) == (record, review)
        with pytest.raises(qc.PolicyError, match="submission changed"):
            registry.register_submission(cfg, vid, rid, detail["qc_ready_at"])


def test_capture_failure_reports_failure_without_changing_legacy_submission(cfg, imported, monkeypatch):
    def fail(*args):
        raise OSError("simulated write failure")
    monkeypatch.setattr(registry, "register_submission", fail)
    svc = DataService("import", cfg)
    with closing(svc.con):
        result = submit(svc, imported)
        assert result["ok"] and result["header"]["status"] == "qc_ready"
        detail = result["structured_qc"]
        assert detail["status"] == "failed" and "file_id" not in detail
        assert detail["engineering_acceptance"] == "not_evaluated"
        assert detail["message"] in result["spoken_summary"]
        assert models.header(svc.con, "fluid", imported[0])["status"] == "qc_ready"


def test_nonfluid_does_not_trigger_capture(cfg, monkeypatch):
    svc = DataService("import", cfg)
    monkeypatch.setattr(models, "submit_for_review", lambda *args: {
        "status": "qc_ready", "model_name": "geo", "version": 1})
    monkeypatch.setattr(registry, "register_submission", lambda *args: pytest.fail("unexpected QC"))
    with closing(svc.con):
        assert "structured_qc" not in svc.submit_for_review("geo", 1, 1)


def test_existing_configured_auto_approval_is_unchanged(cfg, qc_file):
    from tests.test_data_server import build_fluid, submit as submit_clean

    svc = DataService("fluid", replace(cfg, auto_approve=True))
    with closing(svc.con):
        vid = build_fluid(svc)
        result, _ = submit_clean(svc, vid, qc_file)
        assert result["ok"] and result["auto_approved"]
        assert result["header"]["status"] == "approved"
        assert result["structured_qc"]["status"] == "captured"
        assert result["structured_qc"]["engineering_acceptance"] == "not_evaluated"

def test_discovery_read_only_and_stale(cfg, imported, tmp_path, capsys):
    from arsnt.fluid.auto_review_transport import read_auto_review
    from tests.test_fluid_qc_contract import _run, _toml

    vid, rid = imported
    assert read_auto_review(cfg, vid)["state"] == "not_submitted"
    svc = DataService("import", cfg)
    with closing(svc.con):
        result = submit(svc, imported)["structured_qc"]
        before = cfg.database.read_bytes()
        captured = read_auto_review(cfg, vid)
        assert captured["state"] == "captured"
        assert captured["receipt"]["file_id"] == result["file_id"]
        assert captured["summary"]["inventory_sha256"] == result["inventory_sha256"]
        code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)),
                              "fluid", "auto-review", str(vid), "--json")
        import json
        assert code == 0 and json.loads(out) == captured, err
        assert cfg.database.read_bytes() == before
        svc.return_to_draft("fluid", vid)
        assert read_auto_review(cfg, vid)["state"] == "not_submitted"
        models.submit_for_review(svc.con, "fluid", vid, rid, accept_validator_errors=True)
        assert read_auto_review(cfg, vid)["state"] == "not_registered"
        from arsnt.fluid.acceptance_preflight import read_preflight
        with pytest.raises(qc.PolicyError, match="submission changed"):
            read_preflight(cfg, vid, result["review_id"], result["inventory_sha256"])
        submit_time = models.header(svc.con, "fluid", vid)["qc_ready_at"]
        registry.register_submission(cfg, vid, rid, submit_time)
        payload = next(cfg.file_store.rglob("payload.json"))
        payload.write_bytes(payload.read_bytes() + b" ")
        assert read_auto_review(cfg, vid)["state"] == "stale"
