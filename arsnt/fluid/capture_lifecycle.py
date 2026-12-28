"""Append-only automatic fluid capture observations, never model decisions (#624).

The audit key hashes the exact submission tuple, with the same encoding as the
reserved review ID. No model header is changed after it is frozen for review.
"""
from __future__ import annotations

import hashlib
import json

TOOL = "fluid_auto_qc_capture_v1"
PROFILE = "core"
STATES = ("pending", "failed", "captured")


def submission_key(version_id: int, report_id: int, submitted_at: str) -> str:
    raw = json.dumps({"version_id": version_id, "qc_report_file_id": report_id,
                      "qc_ready_at": submitted_at}, sort_keys=True, ensure_ascii=True,
                     separators=(",", ":"), allow_nan=False).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def latest(con, version_id, report_id, submitted_at):
    key = submission_key(version_id, report_id, submitted_at)
    row = con.execute("SELECT outcome FROM audit_log WHERE tool=? AND profile=? AND args_sha256=? "
                      "ORDER BY id DESC LIMIT 1", (TOOL, PROFILE, key)).fetchone()
    if row is None:
        return None
    if row[0] not in STATES:
        raise ValueError("invalid automatic fluid QC lifecycle observation")
    return row[0]


def record(con, version_id, report_id, submitted_at, state):
    """Append within the caller's writer transaction; identical repeats are no-ops."""
    if not con.in_transaction or state not in STATES:
        raise ValueError("automatic QC observation requires a writer transaction and valid state")
    if latest(con, version_id, report_id, submitted_at) != state:
        con.execute("INSERT INTO audit_log(tool, profile, args_sha256, outcome) VALUES (?,?,?,?)",
                    (TOOL, PROFILE, submission_key(version_id, report_id, submitted_at), state))
