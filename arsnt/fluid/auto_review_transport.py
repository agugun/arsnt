"""Fluid submission draft evidence discovery, lifecycle status and exact retry (#613/#624)."""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict
import json

from ..core import qc_policy as qc
from ..core.errors import ToolError
from ..validators.fluid_policy_preview import _bytes
from .review_transport import SUMMARY_SCHEMA, SCHEMA_VERSION as SUMMARY_VERSION
from .review_receipt_transport import RECEIPT_SCHEMA, SCHEMA_VERSION as RECEIPT_VERSION

SCHEMA = "arsnt.fluid_auto_review"
VERSION = 1
ARGS = "<version_id> --json"
FIELDS = ("schema", "version_id", "state", "receipt", "summary", "engineering_acceptance")

STATUS_SCHEMA = "arsnt.fluid_auto_qc_status"
STATUS_FIELDS = ("schema", "version_id", "state", "report_file_id", "submitted_at",
                 "review_id", "receipt", "retry_allowed", "engineering_acceptance")
RETRY_SCHEMA = "arsnt.fluid_auto_qc_retry"
RETRY_ARGS = "<version_id> --report-id ID --submitted-at TIMESTAMP --json"
RETRY_FIELDS = ("schema", "version_id", "state", "report_file_id", "submitted_at",
                "receipt", "engineering_acceptance")


def _receipt_payload(version_id, record):
    receipt = record.receipt
    return {"schema": {"name": RECEIPT_SCHEMA, "version": RECEIPT_VERSION},
            "version_id": version_id, "review_id": receipt.review_id,
            "inventory_sha256": receipt.inventory_sha256, "file_id": record.file_id,
            "file_sha256": receipt.file_sha256, "source_check": "not_checked",
            "engineering_acceptance": "not_evaluated", "acceptance_enabled": False}


def read_auto_qc_status(cfg, version_id):
    """Status for the same observed submission, without changing discovery v1."""
    result = _read_auto_review(cfg, version_id, lifecycle=True)
    return {field: result[field] for field in STATUS_FIELDS}


class RetryRefused(qc.PolicyError):
    """Bounded, operator-safe retry diagnostic."""


def retry_auto_qc(cfg, version_id, report_id, submitted_at):
    """Explicit routine capture, bound to the exact current qc_ready submission.

    Refusal/failure never becomes a pass or approval. Do not leak local paths
    in the retry response; detailed diagnostics belong in Core's local logs.
    """
    from . import review_registry as registry

    registry.submission_review_id(version_id, report_id, submitted_at)
    cfg = registry._pinned(cfg)
    try:
        record = registry.register_submission(cfg, version_id, report_id, submitted_at)
    except registry.SubmissionChanged:
        raise
    except Exception:
        try:
            recorded = registry.record_submission_failure(cfg, version_id, report_id, submitted_at)
        except Exception:
            recorded = False
        message = ("Automatic fluid QC capture failed; refresh status before retrying." if recorded else
                   "Automatic fluid QC capture refused or failed; refresh status and inspect Core diagnostics.")
        raise RetryRefused(message) from None
    return {"schema": {"name": RETRY_SCHEMA, "version": VERSION},
            "version_id": version_id, "state": "captured", "report_file_id": report_id,
            "submitted_at": submitted_at, "receipt": _receipt_payload(version_id, record),
            "engineering_acceptance": "not_evaluated"}


def read_auto_review(cfg, version_id: int) -> dict:
    """Find only the current submission's automatic receipt, never an orphan.

    Compare complete source and historical evidence in one read snapshot;
    this is not a promise of freshness after the response.
    """
    return _read_auto_review(cfg, version_id, lifecycle=False)


def _read_auto_review(cfg, version_id, *, lifecycle):
    from ..core import models
    from . import capture_lifecycle, qc_data, review_inventory, review_store, review_registry as registry

    qc._version(version_id, "fluid revision ID")
    cfg = registry._pinned(cfg)
    result = {"schema": {"name": SCHEMA, "version": VERSION}, "version_id": version_id,
              "state": "not_submitted", "receipt": None, "summary": None,
              "engineering_acceptance": "not_evaluated"}
    if lifecycle:
        result.update(schema={"name": STATUS_SCHEMA, "version": VERSION},
                      report_file_id=None, submitted_at=None, review_id=None, retry_allowed=False)
    with closing(registry._open(cfg, writable=False)) as con:
        con.execute("BEGIN")
        registry._check_schema(con)
        try:
            h = models.header(con, "fluid", version_id)
            if h["status"] == "draft" or not h["qc_ready_at"] or not h["qc_report_file_id"]:
                return result
            rid = registry.submission_review_id(version_id, h["qc_report_file_id"], h["qc_ready_at"])
            if lifecycle:
                result.update(report_file_id=h["qc_report_file_id"], submitted_at=h["qc_ready_at"], review_id=rid)
            # Status can still report an interrupted/failed submission even if
            # the file store is unavailable. Registered evidence must verify.
            path = (review_store._path(cfg.file_store, version_id, rid) if lifecycle else
                    registry._path(cfg, version_id, rid))
            if registry._registered_row(con, path) is None:
                if not lifecycle:
                    return dict(result, state="not_registered")
                marker = capture_lifecycle.latest(con, version_id, h["qc_report_file_id"], h["qc_ready_at"])
                state = "stale" if marker == "captured" else (marker or "not_registered")
                return dict(result, state=state, retry_allowed=h["status"] == "qc_ready" and state != "stale")
            if lifecycle:
                registry._path(cfg, version_id, rid)
            models.check_qc_report(con, h["qc_report_file_id"])
            record, historical = registry._load_in_snapshot(cfg, con, path, version_id, rid)
            captured = qc_data._capture_workspace_source(con, version_id, cfg.file_store / "qc")
        except ToolError as exc:
            raise qc.PolicyError(exc.message) from exc
        con.execute("COMMIT")
    current = review_inventory._project(qc_data._build_captured_data(version_id, captured), version_id, rid)
    if current != historical or current.inventory.sha256 != record.receipt.inventory_sha256:
        return dict(result, state="stale")
    if lifecycle:
        return dict(result, state="captured", receipt=_receipt_payload(version_id, record))
    return dict(result, state="captured",
                receipt=_receipt_payload(version_id, record),
                summary={"schema": {"name": SUMMARY_SCHEMA, "version": SUMMARY_VERSION},
                         "inventory": json.loads(_bytes(asdict(current.inventory))),
                         "inventory_sha256": current.inventory.sha256})
