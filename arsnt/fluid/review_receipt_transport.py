"""Declared draft receipt operations (#602), not engineering acceptance.

Registration is an explicit, Core-owned draft evidence write. Receipt lookup
is historical and read-only; neither response is a decision or authorization.
"""
from __future__ import annotations

from ..core import qc_policy as qc

RECEIPT_SCHEMA = "arsnt.fluid_review_receipt"
SCHEMA_VERSION = 1
ARGS = "<version_id> --review-id ID --inventory-sha256 SHA256 --json"
FIELDS = ("schema", "version_id", "review_id", "inventory_sha256", "file_id",
          "file_sha256", "source_check", "engineering_acceptance", "acceptance_enabled")


def review_receipt(cfg, version_id: int, review_id: str, expected_inventory_sha256: str,
                   *, register: bool) -> dict:
    # Deferred import avoids the contract -> transport -> registry -> contract cycle.
    from . import review_registry

    qc._version(version_id, "fluid revision ID")
    qc._text(review_id, "review ID")
    qc._sha(expected_inventory_sha256, "expected inventory digest")
    if type(register) is not bool:
        raise qc.PolicyError("receipt operation must explicitly specify registration or lookup")
    if register:
        record = review_registry.register_current(cfg, version_id, review_id, expected_inventory_sha256)
        source_check = "matched_at_capture"
    else:
        record, _ = review_registry.load_registered(cfg, version_id, review_id)
        source_check = "not_checked"
    receipt = record.receipt
    if (receipt.version_id, receipt.review_id, receipt.inventory_sha256) != (
            version_id, review_id, expected_inventory_sha256):
        raise qc.PolicyError("registered fluid review does not match displayed inventory")
    return {
        "schema": {"name": RECEIPT_SCHEMA, "version": SCHEMA_VERSION},
        "version_id": receipt.version_id,
        "review_id": receipt.review_id,
        "inventory_sha256": receipt.inventory_sha256,
        "file_id": record.file_id,
        "file_sha256": receipt.file_sha256,
        "source_check": source_check,
        "engineering_acceptance": "not_evaluated",
        "acceptance_enabled": False,
    }
