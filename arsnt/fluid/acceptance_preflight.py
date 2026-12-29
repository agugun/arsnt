"""Internal read-only draft fluid acceptance preflight (#600).

This is an evidence and blocker diagnostic, not a production eligibility
verdict, authorization token, or substitute for the legacy decision gate.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass, field
import json

from ..core import db, models, qc_policy as qc
from ..validators.fluid_review_inventory import ReviewInventory
from . import qc_data, review_inventory, review_registry, warning_intents


@dataclass(frozen=True)
class LegacyReview:
    status: str
    report_file_id: int | None
    report_sha256: str | None
    submitted_at: str | None
    guard_passed: bool
    reason: str | None
    open_change_comments: tuple[int, ...]


@dataclass(frozen=True)
class DraftBlocker:
    code: str
    scope: str | None = None
    rule_id: str | None = None
    finding_sha256: str | None = None
    draft_intent_supplied: bool = False


@dataclass(frozen=True)
class FluidAcceptancePreflight:
    registered: review_registry.RegisteredReview
    inventory: ReviewInventory
    warning_intents: warning_intents.WarningIntentBatch
    legacy: LegacyReview
    blockers: tuple[DraftBlocker, ...]
    # No approved catalog or authenticated decision exists in this slice,
    # even if all proposed warnings have a justification and legacy passes.
    engineering_acceptance: str = field(default="not_evaluated", init=False)
    acceptance_enabled: bool = field(default=False, init=False)


def read_preflight(cfg, version_id: int, review_id: str, expected_inventory_sha256: str,
                   intents: tuple[warning_intents.WarningIntent, ...] = ()) -> FluidAcceptancePreflight:
    """Check receipt and current source in one read-only DB snapshot.

    The file bytes must match their registrations. This is only as-of capture:
    neither a SQLite read snapshot nor a verified file prevents later edits.
    Invalid, unregistered, corrupt or stale input refuses the entire request.
    A subsequent authorized writer must independently revalidate everything.
    """
    _check_request(version_id, review_id, expected_inventory_sha256, intents)
    cfg = review_registry._pinned(cfg)
    with closing(review_registry._open(cfg, writable=False)) as con:
        con.execute("BEGIN")
        snapshot = _capture(cfg, con, version_id, review_id, expected_inventory_sha256)
        con.execute("COMMIT")
    return _project(version_id, review_id, expected_inventory_sha256, intents, snapshot)


def _check_request(version_id, review_id, expected_inventory_sha256, intents):
    qc._version(version_id, "fluid revision ID")
    qc._text(review_id, "review ID")
    warning_intents._check_intents(expected_inventory_sha256, intents)


def _capture(cfg, con, version_id, review_id, expected_inventory_sha256):
    """Collect the registered receipt, stored sources and legacy guard in one snapshot."""
    path = review_registry._path(cfg, version_id, review_id)
    review_registry._check_schema(con)
    registered, historical = review_registry._load_in_snapshot(cfg, con, path, version_id, review_id)
    if registered.receipt.inventory_sha256 != expected_inventory_sha256:
        raise qc.PolicyError("displayed fluid review does not match registered inventory; refresh review")
    captured = qc_data._capture_workspace_source(con, version_id, cfg.file_store / "qc")
    readiness = models.review_readiness(con, "fluid", version_id)
    if review_id.startswith(review_registry.AUTO_REVIEW_PREFIX):
        report = readiness["qc_report"] or {}
        if (readiness["status"] == "draft" or not report.get("id") or not readiness["qc_ready_at"]
                or review_registry.submission_review_id(
                    version_id, report["id"], readiness["qc_ready_at"]) != review_id):
            raise qc.PolicyError("automatic fluid submission changed; refresh review")
    return registered, historical, captured, readiness


def _project(version_id, review_id, expected_inventory_sha256, intents, snapshot):
    return _project_context(version_id, review_id, expected_inventory_sha256, intents, snapshot)[0]


def _project_context(version_id, review_id, expected_inventory_sha256, intents, snapshot):
    registered, historical, captured, readiness = snapshot
    # Project once from the detached source; check all evidence association,
    # rule/profile/run identities and bytes rather than just table fingerprints.
    data = qc_data._build_captured_data(version_id, captured)
    current = review_inventory._project(data, version_id, review_id)
    if current.inventory.sha256 != expected_inventory_sha256 or current != historical:
        raise qc.PolicyError("fluid review inventory changed; refresh review")
    batch = warning_intents.bind_warning_intents(current, expected_inventory_sha256, intents)
    report = readiness["qc_report"] or {}
    guard = readiness["legacy_review"]
    legacy = LegacyReview(readiness["status"], report.get("id"), report.get("sha256"),
                          readiness["qc_ready_at"], guard["guard_passed"], guard["reason"],
                          tuple(readiness["open_change_comments"]))
    proposed = {w.intent.finding_sha256 for w in batch.warnings}
    blockers = [DraftBlocker("approved_policy_unavailable"),
                DraftBlocker("complete_engineering_coverage_unverified"),
                DraftBlocker("human_authorization_required")]
    # This partial provenance diagnostic never waives complete coverage or
    # creates a warning-acknowledgment route. The exact manifest is bound to
    # the stored scope's run and receipt; full production authority remains locked.
    manifest = json.loads(current.previews[0].evidence_bytes)["dependencies"]["component_dependencies"]
    integrity = manifest["source_integrity"]["result"]
    if integrity != "pass":
        blockers.append(DraftBlocker("component_source_integrity_" + integrity,
                                     current.previews[0].snapshot.run.identity.scope))
    imported = manifest["import_source_observation"]
    if (manifest["source_integrity"]["revision"]["origin"] == "imported"
            and imported["result"] != "matches_observation"):
        blockers.append(DraftBlocker("component_import_source_" + imported["result"],
                                     current.previews[0].snapshot.run.identity.scope))
    if not legacy.guard_passed:
        blockers.append(DraftBlocker("legacy:" + legacy.reason))
    for scope in current.inventory.scopes:
        if scope.run_blocker:
            blockers.append(DraftBlocker(scope.run_blocker, scope.scope))
        for finding in scope.findings:
            assessment = finding.assessment
            if assessment.blocker:
                blockers.append(DraftBlocker(assessment.blocker, scope.scope, finding.rule.rule_id,
                                             assessment.finding_sha256,
                                             assessment.finding_sha256 in proposed))
    return FluidAcceptancePreflight(registered, current.inventory, batch, legacy, tuple(blockers)), current, data


@dataclass(frozen=True)
class ReviewedDecisionTarget:
    """Exact displayed identities only; never a credential or approval token."""

    version_id: int
    review_id: str
    inventory_sha256: str
    receipt_file_id: int
    receipt_file_sha256: str
    report_file_id: int
    report_sha256: str
    submitted_at: str

    def __post_init__(self):
        qc._version(self.version_id, "fluid revision ID")
        qc._text(self.review_id, "review ID")
        qc._sha(self.inventory_sha256, "inventory digest")
        qc._version(self.receipt_file_id, "review receipt file ID")
        qc._sha(self.receipt_file_sha256, "receipt file digest")
        qc._version(self.report_file_id, "QC report file ID")
        qc._sha(self.report_sha256, "QC report digest")
        qc._text(self.submitted_at, "QC submission timestamp")


@contextmanager
def _locked_decision_preflight(cfg, target: ReviewedDecisionTarget,
                               intents: tuple[warning_intents.WarningIntent, ...] = ()):
    """Internal building block for a future authorized decision, not a decision API.

    Revalidate the exact displayed targets under BEGIN IMMEDIATE and retain
    that same transaction through the caller's subsequent checks. Never
    accept a previously computed preflight, a receipt supplied as evidence,
    or caller-supplied authority. Currently there is no production caller.
    The yielded preflight always remains non-eligible; callers must not
    perform a decision on its basis. SQLite does not lock external file
    bytes; a future decision service must also address file consistency.
    """
    if not isinstance(target, ReviewedDecisionTarget):
        raise qc.PolicyError("exact reviewed fluid decision target required")
    _check_request(target.version_id, target.review_id, target.inventory_sha256, intents)
    cfg = review_registry._pinned(cfg)
    with closing(review_registry._open(cfg, writable=True)) as con, db.transaction(con):
        yield con, _revalidate_locked(cfg, con, target, intents)


def _revalidate_locked(cfg, con, target, intents):
    """Shared currentness checks; caller must own the Core writer lock."""
    snapshot = _locked_target_snapshot(cfg, con, target)
    result = _project(target.version_id, target.review_id, target.inventory_sha256, intents, snapshot)
    _require_legacy_guard(result)
    return result


def _locked_target_snapshot(cfg, con, target):
    if not con.in_transaction:
        raise qc.PolicyError("fluid decision requires a locked transaction")
    snapshot = _capture(cfg, con, target.version_id, target.review_id, target.inventory_sha256)
    registered, _, _, readiness = snapshot
    report = readiness["qc_report"] or {}
    if (registered.file_id != target.receipt_file_id
            or registered.receipt.file_sha256 != target.receipt_file_sha256):
        raise qc.PolicyError("fluid review receipt changed; refresh review")
    if (readiness["status"] != "qc_ready" or report.get("id") != target.report_file_id
            or report.get("sha256") != target.report_sha256
            or readiness["qc_ready_at"] != target.submitted_at):
        raise qc.PolicyError("fluid submission changed; refresh review")
    return snapshot


def _require_legacy_guard(result):
    if not result.legacy.guard_passed:
        raise qc.PolicyError("legacy fluid review guard refused: " + str(result.legacy.reason))


@dataclass(frozen=True)
class FluidDecisionSelection:
    """One exact revision and its proposed material-warning intents."""

    target: ReviewedDecisionTarget
    intents: tuple[warning_intents.WarningIntent, ...] = ()

    def __post_init__(self):
        if not isinstance(self.target, ReviewedDecisionTarget):
            raise qc.PolicyError("exact reviewed fluid decision target required")
        _check_request(self.target.version_id, self.target.review_id,
                       self.target.inventory_sha256, self.intents)


def _require_complete_warning_intents(result: FluidAcceptancePreflight) -> None:
    """Accept-intent completeness, not policy eligibility or human approval."""
    expected = {
        (scope.scope, f.assessment.finding_sha256)
        for scope in result.inventory.scopes
        for f in scope.findings
        if f.assessment.blocker == "material_warning_unacknowledged"
    }
    supplied = {
        (w.intent.scope, w.intent.finding_sha256)
        for w in result.warning_intents.warnings
    }
    if expected != supplied:
        raise qc.PolicyError("complete material warning intents required for each selected fluid revision")


def read_locked_acceptance_batch(cfg, selections: tuple[FluidDecisionSelection, ...]
                                 ) -> tuple[FluidAcceptancePreflight, ...]:
    """Revalidate all fluid accept intents in one writer-serialized snapshot.

    No write callback or connection escapes this diagnostic. Every member
    must bind the complete current warning set; one refusal means no result.
    The result remains draft, with mandatory, coverage and authority blockers
    intact. This is not consolidated approval or a mixed-component contract.
    The writer lock does not make externally writable artifacts immutable.
    """
    return _read_locked_batch(cfg, selections, bind_policy=False)


def read_locked_policy_batch(cfg, selections: tuple[FluidDecisionSelection, ...]):
    """Internal policy-bound diagnostic; same lock and no decision/writer API."""
    return _read_locked_batch(cfg, selections, bind_policy=True)


def _read_locked_batch(cfg, selections, *, bind_policy):
    qc._items(selections, FluidDecisionSelection, "fluid decision selections")
    if not 1 <= len(selections) <= 64:
        raise qc.PolicyError("fluid decision batch requires 1 to 64 selections")
    qc._unique([s.target.version_id for s in selections], "fluid decision revision")
    cfg = review_registry._pinned(cfg)
    with closing(review_registry._open(cfg, writable=True)) as con, db.transaction(con):
        # Take the writer lock first, then make this transaction read-only.
        # Competing writers cannot change selected revisions between checks.
        con.execute("PRAGMA query_only=ON")
        model_ids = set()
        results = []
        for selection in sorted(selections, key=lambda s: s.target.version_id):
            target = selection.target
            row = con.execute("SELECT fluid_model_id FROM fluid_model_versions WHERE id=?",
                              (target.version_id,)).fetchone()
            if row is None:
                raise qc.PolicyError("fluid decision revision not found")
            if row[0] in model_ids:
                raise qc.PolicyError("only one revision per fluid model may be selected")
            model_ids.add(row[0])
            if bind_policy:
                from . import approved_policy_preflight
                snapshot = _locked_target_snapshot(cfg, con, target)
                result, current, data = _project_context(
                    target.version_id, target.review_id, target.inventory_sha256, selection.intents, snapshot)
                _require_legacy_guard(result)
                _require_complete_warning_intents(result)
                results.append(approved_policy_preflight._bind_current(target, result, current, data))
            else:
                result = _revalidate_locked(cfg, con, target, selection.intents)
                _require_complete_warning_intents(result)
                results.append(result)
        return tuple(results)
