"""Internal version-1 transport envelope for draft review evidence (#576).

The envelope is not yet a declared CLI contract. It preserves exact source
documents for a future viewer without making any acceptance or freshness claim.
"""
from __future__ import annotations

from dataclasses import asdict
import json

from ..core import qc_policy as qc
from ..validators.fluid_policy_preview import FluidPolicyPreview, _bytes
from ..validators.fluid_review_inventory import ReviewInventory, SCOPES, build_review_inventory


SCHEMA_NAME = "arsnt.fluid_review_envelope"
SCHEMA_VERSION = 1


def build_review_envelope(inventory: ReviewInventory,
                          previews: tuple[FluidPolicyPreview, ...]) -> dict:
    """Return detached JSON-only values in canonical scope order.

    Rebuild from supplied previews to refuse stale/altered inventory and ensure
    every evidence anchor has the original document. This does not authenticate
    the caller or verify that the captured source remains current.
    """
    if not isinstance(inventory, ReviewInventory):
        raise qc.PolicyError("expected a fluid review inventory")
    rebuilt = build_review_inventory(inventory.version_id, inventory.review_id,
                                     inventory.revision_sha256, previews)
    # Canonical comparison, not loose Python equality (e.g. 1 == True).
    try:
        inventory_bytes = _bytes(asdict(rebuilt))
        if _bytes(asdict(inventory)) != inventory_bytes:
            raise qc.PolicyError("review inventory does not match supplied previews")
    except qc.PolicyError:
        raise
    except (TypeError, ValueError, RecursionError) as exc:
        raise qc.PolicyError("malformed review inventory") from exc

    by_scope = {p.snapshot.run.identity.scope: p for p in previews}
    documents = []
    for spec in SCOPES:
        preview = by_scope.get(spec.scope)
        if preview is None:
            continue
        documents.append({
            "scope": spec.scope,
            "source": f"{spec.source_prefix}{rebuilt.version_id}",
            "sha256": preview.evidence_sha256,
            # Already validated as canonical ASCII JSON by the inventory
            # builder. A receiver can hash this exact string's ASCII bytes
            # without relying on its own floating-point JSON serialization.
            "canonical_json": preview.evidence_bytes.decode("ascii"),
        })

    return {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "inventory": json.loads(inventory_bytes),
        "inventory_sha256": rebuilt.sha256,
        "evidence_documents": documents,
    }
