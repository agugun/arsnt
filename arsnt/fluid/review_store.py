"""Internal immutable draft fluid review storage (#585).

Publication recaptures the selected workspace and compares the displayed
inventory. A receipt is not approval, registration, or a freshness guarantee
after capture. The Core-controlled filesystem must support atomic hard links.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from ..core import qc_policy as qc, qc_snapshot
from ..validators.fluid_policy_preview import FluidPolicyPreview, _bytes, _sha
from ..validators.fluid_review_inventory import SCOPES, build_review_inventory
from .review_envelope import build_review_envelope
from .review_inventory import FluidWorkspaceReview, read_workspace_fluid_review

SCHEMA = "arsnt.fluid_review_bundle"
VERSION = 1


@dataclass(frozen=True)
class ReviewReceipt:
    version_id: int
    review_id: str
    inventory_sha256: str
    file_sha256: str


def _path(file_store: Path, version_id: int, review_id: str) -> Path:
    qc._version(version_id, "fluid revision ID")
    qc._text(review_id, "review ID")
    # Never use arbitrary review ID text as a path component. One review ID
    # on the same fluid revision cannot silently acquire a different capture.
    key = _sha(_bytes({"version_id": version_id, "review_id": review_id}))
    return Path(file_store) / "fluid-review-v1" / f"{key}.json"


def _encode(review: FluidWorkspaceReview) -> bytes:
    inventory = review.inventory
    envelope = build_review_envelope(inventory, review.previews)
    if any(scope.capture_state != "recorded" for scope in inventory.scopes):
        raise qc.PolicyError("only complete fluid review captures can be published")
    by_scope = {p.snapshot.run.identity.scope: p for p in review.previews}
    # Preserve actual catalog/profile/run, not just the rendered assessments.
    snapshots = [json.loads(qc_snapshot._encode(by_scope[s.scope].snapshot)) for s in SCOPES]
    return _bytes({"schema": SCHEMA, "version": VERSION, "envelope": envelope,
                   "policy_snapshots": snapshots})


def publish(cfg, version_id: int, review_id: str, expected_inventory_sha256: str) -> ReviewReceipt:
    """Capture current draft findings and publish only the exact expected inventory.

    No DB writes; no public CLI or approval authority. Callers must retain the
    receipt in an independent trusted record before using it as audit evidence.
    """
    path = _path(cfg.file_store, version_id, review_id)
    qc._sha(expected_inventory_sha256, "expected inventory digest")
    review = read_workspace_fluid_review(cfg, version_id, review_id)
    if review.inventory.sha256 != expected_inventory_sha256:
        raise qc.PolicyError("fluid review inventory changed; refresh review before publication")
    raw = _encode(review)
    digest = qc_snapshot._publish_bytes(path, raw)
    return ReviewReceipt(version_id, review_id, expected_inventory_sha256, digest)


def load(file_store: Path, receipt: ReviewReceipt) -> FluidWorkspaceReview:
    """Reconstruct and validate against an independently retained exact receipt.

    Do not read current source data: this is historical captured evidence only.
    The caller must revalidate current sources before any future decision.
    """
    if not isinstance(receipt, ReviewReceipt):
        raise qc.PolicyError("expected a fluid review receipt")
    path = _path(file_store, receipt.version_id, receipt.review_id)
    qc._sha(receipt.inventory_sha256, "expected inventory digest")
    qc._sha(receipt.file_sha256, "expected bundle file digest")
    raw = qc_snapshot._read(path)
    if _sha(raw) != receipt.file_sha256:
        raise qc.PolicyError("fluid review bundle file digest mismatch")
    try:
        data = json.loads(raw)
        if (data["schema"] != SCHEMA or type(data["version"]) is not int
                or data["version"] != VERSION):
            raise qc.PolicyError("unsupported fluid review bundle schema/version")
        envelope = data["envelope"]
        inventory = envelope["inventory"]
        documents, snapshots = envelope["evidence_documents"], data["policy_snapshots"]
        if (not isinstance(documents, list) or not isinstance(snapshots, list)
                or len(documents) != len(SCOPES) or len(snapshots) != len(SCOPES)):
            raise qc.PolicyError("fluid review bundle needs all six scope records")
        previews = tuple(FluidPolicyPreview(qc_snapshot._decode(_bytes(snapshot)),
                                            doc["canonical_json"].encode("ascii"), doc["sha256"])
                         for snapshot, doc in zip(snapshots, documents))
        rebuilt = build_review_inventory(receipt.version_id, receipt.review_id,
                                         inventory["revision_sha256"], previews)
        if rebuilt.sha256 != receipt.inventory_sha256:
            raise qc.PolicyError("fluid review bundle inventory digest mismatch")
        review = FluidWorkspaceReview(rebuilt, previews)
        # Rebuilding the whole record also rejects noncanonical bytes, extra
        # fields, modified assessments, scope order/source labels and pointers.
        if _encode(review) != raw:
            raise qc.PolicyError("noncanonical or inconsistent fluid review bundle")
        return review
    except qc.PolicyError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise qc.PolicyError("malformed fluid review bundle") from exc
