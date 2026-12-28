"""Internal draft fluid warning intent validation (#589).

A validated intent is not an acknowledgment, eligibility result or human
decision. No caller-supplied actor is accepted. Source freshness is only as of
capture; future authorized transactions must revalidate before any write.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..core import qc_policy as qc
from ..validators.fluid_review_inventory import SCOPES
from .review_envelope import build_review_envelope
from .review_inventory import FluidWorkspaceReview, read_workspace_fluid_review


@dataclass(frozen=True)
class WarningIntent:
    scope: str
    finding_sha256: str
    justification: str
    confirmed: bool

    def __post_init__(self):
        qc._choice(self.scope, tuple(s.scope for s in SCOPES), "fluid warning scope")
        qc._sha(self.finding_sha256, "warning finding digest")
        qc._text(self.justification, "warning justification")
        if self.confirmed is not True:
            raise qc.PolicyError("warning intent requires explicit confirmation")


@dataclass(frozen=True)
class BoundWarningIntent:
    intent: WarningIntent
    rule_id: str
    rule_version: int
    run_sha256: str
    snapshot_sha256: str
    evidence: tuple[qc.EvidenceRef, ...]


@dataclass(frozen=True)
class WarningIntentBatch:
    version_id: int
    review_id: str
    revision_sha256: str
    inventory_sha256: str
    warnings: tuple[BoundWarningIntent, ...]

    @property
    def sha256(self) -> str:
        """Binds the draft intent bytes, not an authenticated decision."""
        return qc._digest("arsnt.fluid.warning_intents", self)


def _check_intents(expected_inventory_sha256: str, intents: tuple[WarningIntent, ...]) -> None:
    qc._sha(expected_inventory_sha256, "expected inventory digest")
    qc._items(intents, WarningIntent, "warning intents")
    qc._unique([item.finding_sha256 for item in intents], "warning finding intent")


def bind_warning_intents(review: FluidWorkspaceReview, expected_inventory_sha256: str,
                         intents: tuple[WarningIntent, ...]) -> WarningIntentBatch:
    """Validate all intents against a typed capture; no partial result on refusal.

    This helper proves association only. It can use historical evidence and
    must not be used alone as a currentness or authority check.
    """
    _check_intents(expected_inventory_sha256, intents)
    if not isinstance(review, FluidWorkspaceReview):
        raise qc.PolicyError("expected a fluid review capture")
    inventory = review.inventory
    # Rebuild all scope associations/evidence anchors and compare canonical
    # bytes; do not trust manually constructed assessment records.
    envelope = build_review_envelope(inventory, review.previews)
    if envelope["inventory_sha256"] != expected_inventory_sha256:
        raise qc.PolicyError("fluid review inventory changed; refresh review")
    if any(scope.capture_state != "recorded" for scope in inventory.scopes):
        raise qc.PolicyError("warning intents require a complete fluid review capture")
    scopes = {scope.scope: scope for scope in inventory.scopes}
    bound = []
    for intent in intents:
        scope = scopes[intent.scope]
        matching = [f for f in scope.findings if f.assessment.finding_sha256 == intent.finding_sha256]
        if len(matching) != 1:
            raise qc.PolicyError("warning finding not recorded in selected scope")
        finding = matching[0]
        # The existing evaluator owns classification; no independent severity
        # rules or numerical policy in this layer.
        if (finding.assessment.outcome != "material_warning"
                or finding.assessment.blocker != "material_warning_unacknowledged"
                or not finding.evidence):
            raise qc.PolicyError("only recorded unacknowledged material warnings can have intents")
        bound.append(BoundWarningIntent(intent, finding.rule.rule_id, finding.rule.version,
                                        scope.run_sha256, scope.snapshot_sha256, finding.evidence))
    # The order of user selection is not part of the engineering meaning.
    return WarningIntentBatch(inventory.version_id, inventory.review_id, inventory.revision_sha256,
                              expected_inventory_sha256, tuple(sorted(bound, key=lambda w: (
                                  w.intent.scope, w.intent.finding_sha256))))


def read_warning_intents(cfg, version_id: int, review_id: str, expected_inventory_sha256: str,
                         intents: tuple[WarningIntent, ...]) -> WarningIntentBatch:
    """Recapture the workspace once and refuse stale displayed inventory."""
    qc._version(version_id, "fluid revision ID")
    qc._text(review_id, "review ID")
    _check_intents(expected_inventory_sha256, intents)
    return bind_warning_intents(read_workspace_fluid_review(cfg, version_id, review_id),
                                expected_inventory_sha256, intents)
