"""Exact revalidation under the Core writer lock; no decision endpoint."""
from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from arsnt.core import db, files, models, qc_policy as qc, review
from arsnt.core.errors import ToolError
from arsnt.fluid import acceptance_preflight as preflight, review_registry as registry
from arsnt.fluid.review_inventory import read_workspace_fluid_review
from tests.test_fluid_lab_policy_preview import raw_for
from tests.test_fluid_qc_contract import _notebook
from tests.test_fluid_qc_dataset import populate
from tests.test_fluid_warning_intents import findings, intent


def justified(con, vid):
    """A test justification of each material warning, which an approval needs (#815)."""
    from arsnt.core.warning_review import findings as qc_findings
    return {f["finding"]: "test" for f in qc_findings(con, "fluid", models.header(con, "fluid", vid))
            if f["needs_justification"]}


@pytest.fixture(params=["manual", "automatic"])
def submitted(cfg, request):
    return _submitted(cfg, "review", request.param)


def _submitted(cfg, name, mode):
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(con, "fluid", name,
                                    {"unit_system": "METRIC", "phases": "OIL,WATER,GAS"},
                                    origin="imported")["version_id"]
        populate(con, vid)
        report, rid, lab, _ = _notebook(con, cfg, vid, raw_for(vid))
        ts = models.submit_for_review(con, "fluid", vid, rid, accept_validator_errors=True)["qc_ready_at"]
    if mode == "automatic":
        registered = registry.register_submission(cfg, vid, rid, ts)
        review_id = registered.receipt.review_id
    else:
        review_id = f"manual-{name}-{vid}"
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
    original = preflight._capture

    def observed(cfg, con, *args):
        assert con.in_transaction and con.execute("PRAGMA query_only").fetchone()[0] == 1
        # An actual legacy approve on the diagnostic connection is refused,
        # even with a valid current submission (legacy behavior elsewhere is unchanged).
        with pytest.raises(ToolError, match="readonly"):
            models.decide(con, "fluid", target.version_id, "approved", "test reviewer",
                          target.report_file_id, qc_ready_at=target.submitted_at,
                          justifications=justified(con, target.version_id))
        with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                competitor.execute("BEGIN IMMEDIATE")
        calls.append(con)
        return original(cfg, con, *args)

    monkeypatch.setattr(preflight, "_capture", observed)
    before = cfg.database.read_bytes(), _files(cfg)
    result = preflight.read_locked_decision_preflight(cfg, target, intents)
    assert isinstance(result, preflight.FluidAcceptancePreflight)
    assert result == expected
    assert result.legacy.guard_passed
    assert not result.acceptance_enabled
    assert result.engineering_acceptance == "not_evaluated"
    assert {"approved_policy_unavailable", "complete_engineering_coverage_unverified",
            "human_authorization_required", "mandatory_failed",
            "material_warning_unacknowledged"} <= {b.code for b in result.blockers}
    assert sum(b.draft_intent_supplied for b in result.blockers) == len(intents)
    assert len(calls) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        calls[0].execute("SELECT 1")
    assert not hasattr(preflight, "_locked_decision_preflight")
    _unchanged(cfg, before)
    with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
        competitor.execute("BEGIN IMMEDIATE")
        competitor.execute("ROLLBACK")


def test_legacy_decision_stays_separate_and_not_engineering_acceptance(cfg, submitted):
    target, _, _, _ = submitted
    result = preflight.read_locked_decision_preflight(cfg, target)
    assert result.legacy.guard_passed and not result.acceptance_enabled
    # Existing legacy decision operation is intentionally separate. This is
    # historical/operational provenance, not an authenticated engineer.
    with closing(db.connect(cfg.database)) as con:
        models.decide(con, "fluid", target.version_id, "approved", "legacy test reviewer",
                      target.report_file_id, qc_ready_at=target.submitted_at,
                          justifications=justified(con, target.version_id))
        readiness = models.review_readiness(con, "fluid", target.version_id)
        assert readiness["status"] == "approved"
        assert readiness["recorded_decision"]["provenance"] == "recorded_reviewer"
        assert readiness["engineering_acceptance"]["state"] == "not_evaluated"
    with pytest.raises(qc.PolicyError, match="submission changed"):
        preflight.read_locked_decision_preflight(cfg, target)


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
        preflight.read_locked_decision_preflight(cfg, replace(target, **{field:value}))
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
        preflight.read_locked_decision_preflight(cfg, target)
    _unchanged(cfg, before)


def test_projection_failure_releases_lock_and_keeps_state(cfg, submitted, monkeypatch):
    target, _, _, _ = submitted
    before = cfg.database.read_bytes(), _files(cfg)
    observed = []

    def refuse(cfg, con, *args):
        assert con.in_transaction
        assert con.execute("PRAGMA query_only").fetchone()[0] == 1
        observed.append(con)
        raise RuntimeError("simulated projection refusal")

    monkeypatch.setattr(preflight, "_capture", refuse)
    with pytest.raises(RuntimeError, match="simulated projection refusal"):
        preflight.read_locked_decision_preflight(cfg, target)
    assert len(observed) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        observed[0].execute("SELECT 1")
    _unchanged(cfg, before)
    with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
        competitor.execute("BEGIN IMMEDIATE")
        competitor.execute("ROLLBACK")


def test_invalid_warning_intent_refused_without_writes(cfg, submitted):
    target, captured, _, _ = submitted
    invalid = replace(intent(*findings(captured, "material_warning")[0]), finding_sha256="f"*64)
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError):
        preflight.read_locked_decision_preflight(cfg, target, (invalid,))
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


def _selection(submitted):
    target, captured, _, _ = submitted
    choices = tuple(intent(s, f) for s, f in findings(captured, "material_warning"))
    assert len(choices) >= 2
    return preflight.FluidDecisionSelection(target, choices)


def test_locked_batch_complete_and_single_equivalent(cfg, monkeypatch):
    a = _selection(_submitted(cfg, "first", "manual"))
    b = _selection(_submitted(cfg, "second", "automatic"))
    before = cfg.database.read_bytes(), _files(cfg)
    original = preflight._capture
    connections = []

    def observed(cfg, con, *args):
        assert con.in_transaction
        assert con.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            con.execute("DELETE FROM approvals")
        with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                competitor.execute("BEGIN IMMEDIATE")
        connections.append(con)
        return original(cfg, con, *args)

    monkeypatch.setattr(preflight, "_capture", observed)
    batch = preflight.read_locked_acceptance_batch(cfg, (b, a))
    assert len(connections) == 2 and connections[0] is connections[1]
    assert len(batch) == 2
    assert tuple(r.inventory.version_id for r in batch) == (a.target.version_id, b.target.version_id)
    for selection, result in zip((a, b), batch):
        assert preflight.read_locked_acceptance_batch(cfg, (selection,)) == (result,)
        assert not result.acceptance_enabled and result.engineering_acceptance == "not_evaluated"
        assert {"approved_policy_unavailable", "complete_engineering_coverage_unverified",
                "human_authorization_required", "mandatory_failed"} <= {x.code for x in result.blockers}
        assert len(result.warning_intents.warnings) == len(selection.intents)
        assert all(not f.assessment.acknowledged for s in result.inventory.scopes for f in s.findings)
    _unchanged(cfg, before)


@pytest.mark.parametrize("invalid", ["partial", "missing", "wrong_finding", "stale", "changed_report", "nonmaterial"])
def test_batch_refuses_later_member_without_changes(cfg, invalid):
    a = _selection(_submitted(cfg, "first", "manual"))
    submitted = _submitted(cfg, "second", "automatic")
    b = _selection(submitted)
    if invalid == "partial":
        b = replace(b, intents=b.intents[:-1])
    elif invalid == "missing":
        b = replace(b, intents=())
    elif invalid == "wrong_finding":
        b = replace(b, intents=(replace(b.intents[0], finding_sha256="f"*64),) + b.intents[1:])
    elif invalid == "stale":
        b = replace(b, target=replace(b.target, submitted_at="different"))
    elif invalid == "changed_report":
        report = submitted[3]
        report.write_bytes(report.read_bytes() + b"changed")
    else:
        b = replace(b, intents=(intent(*findings(submitted[1], "fail")[0]),))
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError):
        preflight.read_locked_acceptance_batch(cfg, (a, b))
    _unchanged(cfg, before)
    with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
        competitor.execute("BEGIN IMMEDIATE")
        competitor.execute("ROLLBACK")


def test_batch_rejects_duplicate_revisions_and_same_model(cfg):
    a = _selection(_submitted(cfg, "shared", "manual"))
    b = _selection(_submitted(cfg, "shared", "automatic"))
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError, match="duplicate"):
        replace(a, intents=a.intents + (a.intents[0],))
    for selections in ((), (a, a), (a, b), (a,)*65):
        with pytest.raises(qc.PolicyError):
            preflight.read_locked_acceptance_batch(cfg, selections)
        _unchanged(cfg, before)
