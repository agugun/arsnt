"""Read-only summary and digest-bound scope evidence for native Studio (#580).

Each call captures one source snapshot; a subsequent evidence request refuses
if the complete inventory differs. This bounds the number of documents sent,
not the capture cost, scope size, or freshness after the capture.
"""
from __future__ import annotations

from dataclasses import asdict
import json

from ..core import qc_policy as qc
from ..validators.fluid_policy_preview import _bytes
from ..validators.fluid_review_inventory import SCOPES

SUMMARY_SCHEMA = "arsnt.fluid_review_summary"
EVIDENCE_SCHEMA = "arsnt.fluid_review_evidence"
SCHEMA_VERSION = 1


def read_review_summary(cfg, version_id: int, review_id: str) -> dict:
    # Deferred import prevents a cycle with contract.database_state.
    from .review_inventory import read_workspace_fluid_review

    review = read_workspace_fluid_review(cfg, version_id, review_id)
    inventory = review.inventory
    return {
        "schema": {"name": SUMMARY_SCHEMA, "version": SCHEMA_VERSION},
        "inventory": json.loads(_bytes(asdict(inventory))),
        "inventory_sha256": inventory.sha256,
    }


def read_review_evidence(cfg, version_id: int, review_id: str, scope: str,
                         expected_inventory_sha256: str) -> dict:
    from .review_inventory import read_workspace_fluid_review

    qc._sha(expected_inventory_sha256, "expected inventory digest")
    specs = {spec.scope: spec for spec in SCOPES}
    if scope not in specs:
        raise qc.PolicyError("unknown fluid review scope")
    review = read_workspace_fluid_review(cfg, version_id, review_id)
    inventory = review.inventory
    if inventory.sha256 != expected_inventory_sha256:
        raise qc.PolicyError("fluid review inventory changed; refresh review before inspecting evidence")
    preview = next(p for p in review.previews if p.snapshot.run.identity.scope == scope)
    return {
        "schema": {"name": EVIDENCE_SCHEMA, "version": SCHEMA_VERSION},
        "version_id": inventory.version_id,
        "review_id": inventory.review_id,
        "revision_sha256": inventory.revision_sha256,
        "inventory_sha256": inventory.sha256,
        "engineering_acceptance": inventory.engineering_acceptance,
        "evidence": {
            "scope": scope,
            "source": f"{specs[scope].source_prefix}{version_id}",
            "sha256": preview.evidence_sha256,
            "canonical_json": preview.evidence_bytes.decode("ascii"),
        },
    }
