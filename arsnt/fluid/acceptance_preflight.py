"""Internal read-only draft fluid acceptance preflight (#600).

This is an evidence and blocker diagnostic, not a production eligibility
verdict, authorization token, or substitute for the legacy decision gate.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, field

from ..core import models, qc_policy as qc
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
    qc._version(version_id, "fluid revision ID")
    qc._text(review_id, "review ID")
    warning_intents._check_intents(expected_inventory_sha256, intents)
    cfg = review_registry._pinned(cfg)
    path = review_registry._path(cfg, version_id, review_id)
    with closing(review_registry._open(cfg, writable=False)) as con:
        con.execute("BEGIN")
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
        con.execute("COMMIT")
    # Project once from the detached source; check all evidence association,
    # rule/profile/run identities and bytes rather than just table fingerprints.
    current = review_inventory._project(qc_data._build_captured_data(version_id, captured),
                                        version_id, review_id)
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
    return FluidAcceptancePreflight(registered, current.inventory, batch, legacy, tuple(blockers))
