"""Exact revalidation under the Core writer lock; no decision endpoint."""
from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from arsnt.core import db, files, models, qc_policy as qc, review
from arsnt.fluid import acceptance_preflight as preflight, review_registry as registry
from arsnt.fluid.review_inventory import read_workspace_fluid_review
from tests.test_fluid_lab_policy_preview import raw_for
from tests.test_fluid_qc_contract import _notebook
from tests.test_fluid_qc_dataset import populate
from tests.test_fluid_warning_intents import findings, intent


@pytest.fixture(params=["manual", "automatic"])
def submitted(cfg, request):
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(con, "fluid", "review",
                                    {"unit_system": "METRIC", "phases": "OIL,WATER,GAS"},
                                    origin="imported")["version_id"]
        populate(con, vid)
        report, rid, lab, _ = _notebook(con, cfg, vid, raw_for(vid))
        ts = models.submit_for_review(con, "fluid", vid, rid, accept_validator_errors=True)["qc_ready_at"]
    if request.param == "automatic":
        registered = registry.register_submission(cfg, vid, rid, ts)
        review_id = registered.receipt.review_id
    else:
        review_id = "manual-review"
        capture = read_workspace_fluid_review(cfg, vid, review_id)
        registered = registry.register_current(cfg, vid, review_id, capture.inventory.sha256)
    captured = registry.load_registered(cfg, vid, review_id)[1]
    target = preflight.ReviewedDecisionTarget(vid, review_id, registered.receipt.inventory_sha256,
                                             registered.file_id, registered.receipt.file_sha256,
                                             rid, files.sha256_of(report), ts)
    return target, captured, lab, report


def _files(cfg):
    return {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}


def _unchanged(cfg, before):
    assert (cfg.database.read_bytes(), _files(cfg)) == before
    with closing(db.connect(cfg.database)) as con:
        assert not con.execute("SELECT 1 FROM approvals").fetchone()


def test_exact_locked_revalidation_preserves_blockers_and_prevents_concurrent_writers(cfg, submitted, monkeypatch):
    target, captured, _, _ = submitted
    intents = tuple(intent(s, f) for s, f in findings(captured, "material_warning"))
    assert len(intents) >= 2
    expected = preflight.read_preflight(cfg, target.version_id, target.review_id,
                                       target.inventory_sha256, intents)
    calls = []
    original = preflight._project

    def observed(*args):
        # Even during the detached projection a second connection cannot begin a write.
        with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                competitor.execute("BEGIN IMMEDIATE")
        calls.append(True)
        return original(*args)

    monkeypatch.setattr(preflight, "_project", observed)
    before = cfg.database.read_bytes(), _files(cfg)
    with preflight._locked_decision_preflight(cfg, target, intents) as (con, result):
        assert con.in_transaction
        assert result == expected
        assert result.legacy.guard_passed
        assert not result.acceptance_enabled
        assert result.engineering_acceptance == "not_evaluated"
        assert {"approved_policy_unavailable", "complete_engineering_coverage_unverified",
                "human_authorization_required", "mandatory_failed",
                "material_warning_unacknowledged"} <= {b.code for b in result.blockers}
        assert sum(b.draft_intent_supplied for b in result.blockers) == len(intents)
        with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                competitor.execute("BEGIN IMMEDIATE")
    assert calls == [True]
    _unchanged(cfg, before)
    with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
        competitor.execute("BEGIN IMMEDIATE")
        competitor.execute("ROLLBACK")


@pytest.mark.parametrize("field,value,why", [
    ("receipt_file_id", 999999, "receipt changed"),
    ("receipt_file_sha256", "f"*64, "receipt changed"),
    ("report_file_id", 999999, "submission changed"),
    ("report_sha256", "f"*64, "submission changed"),
    ("submitted_at", "different", "submission changed"),
    ("inventory_sha256", "f"*64, "registered inventory"),
])
def test_wrong_identity_refused(cfg, submitted, field, value, why):
    target, _, _, _ = submitted
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError, match=why):
        with preflight._locked_decision_preflight(cfg, replace(target, **{field:value})):
            pytest.fail("refused target reached transaction body")
    _unchanged(cfg, before)


@pytest.mark.parametrize("change,why", [
    ("resubmission", "submission changed"), ("draft", "submission changed"),
    ("report", "report_changed"), ("lab", "inventory changed"),
    ("bundle", "size mismatch"), ("comment", "open_change_comments"),
])
def test_current_target_changes_refused(cfg, submitted, change, why):
    target, _, lab, report = submitted
    if change in {"resubmission", "draft"}:
        with closing(db.connect(cfg.database)) as con:
            models.return_to_draft(con, "fluid", target.version_id)
            if change == "resubmission":
                models.submit_for_review(con, "fluid", target.version_id, target.report_file_id,
                                         accept_validator_errors=True)
    elif change == "report":
        report.write_bytes(report.read_bytes() + b"changed")
    elif change == "lab":
        lab.write_bytes(lab.read_bytes() + b" ")
    elif change == "bundle":
        registry._path(cfg, target.version_id, target.review_id).write_text("corrupt")
    else:
        with closing(db.connect(cfg.database)) as con:
            review.add_comment(con, "fluid", target.version_id, "check", "engineer")
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError, match=why):
        with preflight._locked_decision_preflight(cfg, target):
            pytest.fail("refused target reached transaction body")
    _unchanged(cfg, before)


def test_transaction_rolls_back_if_future_caller_fails(cfg, submitted):
    target, _, _, _ = submitted
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(RuntimeError, match="simulated decision refusal"):
        with preflight._locked_decision_preflight(cfg, target) as (con, result):
            # A synthetic change in tests only, never a production decision.
            models.return_to_draft(con, "fluid", target.version_id)
            raise RuntimeError("simulated decision refusal")
    _unchanged(cfg, before)


def test_invalid_warning_intent_refused_before_yield(cfg, submitted):
    target, captured, _, _ = submitted
    invalid = replace(intent(*findings(captured, "material_warning")[0]), finding_sha256="f"*64)
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError):
        with preflight._locked_decision_preflight(cfg, target, (invalid,)):
            pytest.fail("invalid intent reached transaction body")
    _unchanged(cfg, before)


@pytest.mark.parametrize("field,value", [
    ("version_id", True), ("receipt_file_id", 0), ("report_file_id", False),
    ("review_id", ""), ("submitted_at", " "), ("receipt_file_sha256", "x"),
    ("inventory_sha256", "A"*64), ("report_sha256", "x"),
])
def test_invalid_target_fields(field, value):
    target = dict(version_id=1, review_id="r", inventory_sha256="a"*64,
                  receipt_file_id=2, receipt_file_sha256="b"*64, report_file_id=3,
                  report_sha256="c"*64, submitted_at="exact")
    with pytest.raises(qc.PolicyError):
        preflight.ReviewedDecisionTarget(**(target | {field:value}))
