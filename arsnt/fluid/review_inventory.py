"""Single-capture, draft workspace fluid review producer (#572).

This is internal read-only evidence, not an acceptance API or an approved
engineering catalog. Registry verification is not source freshness.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import lab_policy_preview, qc_data
from ..core import qc_policy as qc
from ..validators import (
    fluid_curve_policy_preview, fluid_policy_preview,
    fluid_plausibility_policy_preview, fluid_pvtg_policy_preview,
    fluid_region_depth_policy_preview,
)
from ..validators.fluid_policy_preview import FluidPolicyPreview
from ..validators.fluid_review_inventory import ReviewInventory, SCOPES, build_review_inventory


@dataclass(frozen=True)
class FluidWorkspaceReview:
    inventory: ReviewInventory
    previews: tuple[FluidPolicyPreview, ...]


def read_workspace_fluid_review(cfg, version_id: int, review_id: str) -> FluidWorkspaceReview:
    """Read one stored/registry snapshot and retain each exact evidence document.

    No independent producer recaptures, silent missing scopes, or authorization.
    The returned fingerprint identifies captured data, not current freshness.
    """
    qc._version(version_id, "fluid revision ID")
    qc._text(review_id, "review ID")
    data = qc_data.read_workspace_fluid_qc_data(cfg, version_id, include_component_dependencies=True)
    return _project(data, version_id, review_id)


def _project(data, version_id, review_id):
    """Project the six scopes from one materialized Core source capture."""
    fingerprint = data["stored_source_fingerprint"]["sha256"]
    previews = (
        fluid_policy_preview._project(data, review_id),
        fluid_curve_policy_preview._project(data, review_id),
        fluid_region_depth_policy_preview._project(data, review_id),
        fluid_pvtg_policy_preview._project(data, review_id),
        fluid_plausibility_policy_preview._project(data, review_id),
        lab_policy_preview._project(data, version_id, review_id),
    )
    inventory = build_review_inventory(version_id, review_id, fingerprint, previews)
    if any(scope.capture_state != "recorded" for scope in inventory.scopes):
        raise qc.PolicyError("workspace fluid producer did not record every expected scope")
    if tuple(p.snapshot.run.identity.scope for p in previews) != tuple(s.scope for s in SCOPES):
        raise qc.PolicyError("unexpected workspace fluid review scope order")
    return FluidWorkspaceReview(inventory, previews)
