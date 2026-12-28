"""Read-only discovery of submission-owned draft evidence for Studio (#613)."""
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


def read_auto_review(cfg, version_id: int) -> dict:
    """Find only the current submission's automatic receipt, never an orphan.

    Compare complete source and historical evidence in one read snapshot;
    this is not a promise of freshness after the response.
    """
    from ..core import models
    from . import qc_data, review_inventory, review_registry as registry

    qc._version(version_id, "fluid revision ID")
    cfg = registry._pinned(cfg)
    result = {"schema": {"name": SCHEMA, "version": VERSION}, "version_id": version_id,
              "state": "not_submitted", "receipt": None, "summary": None,
              "engineering_acceptance": "not_evaluated"}
    with closing(registry._open(cfg, writable=False)) as con:
        con.execute("BEGIN")
        registry._check_schema(con)
        try:
            h = models.header(con, "fluid", version_id)
            if h["status"] == "draft" or not h["qc_ready_at"] or not h["qc_report_file_id"]:
                return result
            rid = registry.submission_review_id(version_id, h["qc_report_file_id"], h["qc_ready_at"])
            path = registry._path(cfg, version_id, rid)
            if registry._registered_row(con, path) is None:
                return dict(result, state="not_registered")
            models.check_qc_report(con, h["qc_report_file_id"])
            record, historical = registry._load_in_snapshot(cfg, con, path, version_id, rid)
            captured = qc_data._capture_workspace_source(con, version_id, cfg.file_store / "qc")
        except ToolError as exc:
            raise qc.PolicyError(exc.message) from exc
        con.execute("COMMIT")
    current = review_inventory._project(qc_data._build_captured_data(version_id, captured), version_id, rid)
    if current != historical or current.inventory.sha256 != record.receipt.inventory_sha256:
        return dict(result, state="stale")
    receipt = record.receipt
    return dict(result, state="captured",
                receipt={"schema": {"name": RECEIPT_SCHEMA, "version": RECEIPT_VERSION},
                         "version_id": version_id, "review_id": rid,
                         "inventory_sha256": receipt.inventory_sha256, "file_id": record.file_id,
                         "file_sha256": receipt.file_sha256, "source_check": "not_checked",
                         "engineering_acceptance": "not_evaluated", "acceptance_enabled": False},
                summary={"schema": {"name": SUMMARY_SCHEMA, "version": SUMMARY_VERSION},
                         "inventory": json.loads(_bytes(asdict(current.inventory))),
                         "inventory_sha256": current.inventory.sha256})
