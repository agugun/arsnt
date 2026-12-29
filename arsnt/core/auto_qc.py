"""Automatic QC capture for geological, rock and well submissions (#669).

On submit, Core records whether the QC it already produced for that exact submission is present and readable: an
append-only observation in audit_log (pending, then captured or failed), bound to the submission as fluid's is
(#624), under each kind's own tool name, so fluid's lifecycle is untouched.

Captured means, for the submission's QC report and, where the build's QC run writes one, its qc_summary.json:
- the report is the registered QC report, on disk, with its registered bytes (models.check_qc_report);
- the summary is a JSON object naming this version. The notebook runner writes it when the build has a QC payload
  (payload.json in the version's QC folder) and fails without it; a build with no payload (a deck rebuild, an
  import) has a static report and no summary, recorded as "not_produced", never as failed.

Core adds no check, threshold or finding here, and this is never a decision: a pending or failed capture doesn't
stop a version being approved (#669 D2). Readiness (#660) shows it.
"""
from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path

from . import models
from .db import connect, transaction
from .files import sha256_of
from .errors import INVALID_INPUT, ToolError

KINDS = ("geo", "res", "well")
STATES = ("pending", "failed", "captured")
PROFILE = "core"
SCHEMA_VERSION = 1
STATUS_SCHEMA = "arsnt.model_auto_qc_status"
RETRY_SCHEMA = "arsnt.model_auto_qc_retry"
STATUS_ARGS = "<version_id> --json"
RETRY_ARGS = "<version_id> --report-id ID --submitted-at TIMESTAMP --json"
STATUS_FIELDS = ("schema", "kind", "version_id", "state", "report_file_id", "submitted_at", "evidence", "reason",
                 "retry_allowed", "engineering_acceptance")
RETRY_FIELDS = ("schema", "kind", "version_id", "state", "report_file_id", "submitted_at", "evidence",
                "engineering_acceptance")


class CaptureFailed(Exception):
    """The submission's QC isn't present or readable; the message says why, without local paths."""


class SubmissionChanged(ToolError):
    """A capture or retry named a submission that isn't the version's current one."""

    def __init__(self, message):
        super().__init__(INVALID_INPUT, message)


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ToolError(INVALID_INPUT, f"automatic QC capture is for {', '.join(KINDS)} models, not {kind!r}")
    return kind


def _tool(kind: str) -> str:
    return f"{_kind(kind)}_auto_qc_capture_v1"


def _evidence_tool(kind: str) -> str:
    return f"{_kind(kind)}_auto_qc_evidence_v1"


def submission_key(kind: str, version_id: int, report_id: int, submitted_at: str) -> str:
    """The submission's identity, with fluid's encoding (#624); the kind is in the tool name."""
    from ..fluid.capture_lifecycle import submission_key as key
    _kind(kind)
    return key(version_id, report_id, submitted_at)


def latest(con, kind: str, version_id: int, report_id: int, submitted_at: str) -> str | None:
    """pending, failed or captured for this exact submission; None when none was recorded (a submission from before
    #669). An unknown outcome raises ValueError: never read as captured."""
    row = con.execute("SELECT outcome FROM audit_log WHERE tool=? AND profile=? AND args_sha256=? "
                      "ORDER BY id DESC LIMIT 1",
                      (_tool(kind), PROFILE, submission_key(kind, version_id, report_id, submitted_at))).fetchone()
    if row is None:
        return None
    if row[0] not in STATES:
        raise ValueError(f"invalid automatic {kind} QC observation")
    return row[0]


def _latest_evidence(con, kind, version_id, report_id, submitted_at) -> dict | None:
    row = con.execute("SELECT outcome FROM audit_log WHERE tool=? AND profile=? AND args_sha256=? "
                      "ORDER BY id DESC LIMIT 1",
                      (_evidence_tool(kind), PROFILE,
                       submission_key(kind, version_id, report_id, submitted_at))).fetchone()
    if row is None:
        return None
    value = json.loads(row[0])
    if not isinstance(value, dict):
        raise ValueError(f"invalid automatic {kind} QC evidence")
    return value


def record(con, kind: str, version_id: int, report_id: int, submitted_at: str, state: str,
           evidence: dict | None = None) -> None:
    """Append within the caller's writer transaction; a repeat of the latest state with the same evidence is a
    no-op. Captured and failed carry their evidence (the digests, or the reason)."""
    if not con.in_transaction or state not in STATES:
        raise ValueError("automatic QC observation requires a writer transaction and a valid state")
    key = submission_key(kind, version_id, report_id, submitted_at)
    if (latest(con, kind, version_id, report_id, submitted_at) == state
            and _latest_evidence(con, kind, version_id, report_id, submitted_at) == evidence):
        return
    if evidence is not None:
        con.execute("INSERT INTO audit_log(tool, profile, args_sha256, outcome) VALUES (?,?,?,?)",
                    (_evidence_tool(kind), PROFILE, key, json.dumps(evidence, sort_keys=True,
                                                                     separators=(",", ":"))))
    con.execute("INSERT INTO audit_log(tool, profile, args_sha256, outcome) VALUES (?,?,?,?)",
                (_tool(kind), PROFILE, key, state))


def qc_folder(cfg, con, kind: str, version_id: int) -> Path:
    from ..notebooks import runner
    h = models.header(con, kind, version_id)
    return runner.qc_dir(cfg.file_store, h["model_name"], h["version"], kind=kind, version_id=h["id"])


def evidence(cfg, con, kind: str, version_id: int, report_id: int) -> dict:
    """The submission's QC as it is now: the report's digest and the summary's (or that the build writes none).
    Raises CaptureFailed with the reason."""
    report = _report(con, report_id)
    folder = qc_folder(cfg, con, kind, version_id)
    summary = folder / "qc_summary.json"
    out = {"report_file_id": report_id, "report_sha256": report["sha256"], "summary": "not_produced",
           "summary_sha256": None, "findings": None}
    if not (folder / "payload.json").is_file():
        if summary.is_file():          # written all the same: captured as it is
            out.update(_summary(summary, version_id))
        return out
    if not summary.is_file():
        raise CaptureFailed("the QC notebook ran for this build but its qc_summary.json is missing")
    out.update(_summary(summary, version_id))
    return out


def _report(con, report_id: int) -> dict:
    """The checks models.check_qc_report makes, each reason worded without the file's local path."""
    f = con.execute("SELECT * FROM files WHERE id = ?", (report_id,)).fetchone()
    if f is None:
        raise CaptureFailed(f"QC report file {report_id} is not registered")
    if f["kind"] != "qc_report":
        raise CaptureFailed(f"file {report_id} is a {f['kind']}, not a QC report")
    if not Path(f["path"]).is_file():
        raise CaptureFailed(f"QC report file {report_id} is no longer on disk")
    if sha256_of(Path(f["path"])) != f["sha256"]:
        raise CaptureFailed(f"QC report file {report_id} has changed since it was registered")
    return dict(f)


def _summary(path: Path, version_id: int) -> dict:
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except (OSError, ValueError):
        raise CaptureFailed("qc_summary.json can't be read as JSON") from None
    if not isinstance(data, dict):
        raise CaptureFailed("qc_summary.json is not a JSON object")
    if data.get("version_id") is not None and int(data["version_id"]) != int(version_id):
        raise CaptureFailed(f"qc_summary.json is for version {data['version_id']}, not {version_id}")
    findings = data.get("findings")
    return {"summary": "present", "summary_sha256": sha256_of(path),
            "findings": len(findings) if isinstance(findings, list) else None}


def _check_submission(con, kind, version_id, report_id, submitted_at) -> dict:
    h = models.header(con, kind, version_id)
    if h["status"] != "qc_ready" or h["qc_report_file_id"] != report_id or h["qc_ready_at"] != submitted_at:
        raise SubmissionChanged(f"{kind} version {version_id}'s submission changed, or it isn't waiting for review: "
                                "automatic QC capture refused")
    return h


def capture(cfg, con, kind: str, version_id: int, report_id: int, submitted_at: str) -> dict:
    """Capture the exact current submission's QC: records captured with its digests and returns them, or records
    failed with the reason and raises CaptureFailed. Refused (SubmissionChanged) if it isn't the current one."""
    with transaction(con):
        _check_submission(con, kind, version_id, report_id, submitted_at)
        try:
            ev = evidence(cfg, con, kind, version_id, report_id)
        except CaptureFailed as e:
            record(con, kind, version_id, report_id, submitted_at, "failed", {"reason": str(e)})
            failure = e
        else:
            record(con, kind, version_id, report_id, submitted_at, "captured", ev)
            return ev
    raise failure


def _open(cfg):
    return closing(connect(cfg.database))


def status(cfg, kind: str, version_id: int) -> dict:
    """The current submission's automatic QC, read only:
    - not_submitted: a draft, or never submitted;
    - not_recorded: submitted before #669, with no observation;
    - pending, failed (with the reason), captured;
    - stale: captured, but the report or summary now differs from what was captured."""
    _kind(kind)
    out = {"schema": {"name": STATUS_SCHEMA, "version": SCHEMA_VERSION}, "kind": kind, "version_id": version_id,
           "state": "not_submitted", "report_file_id": None, "submitted_at": None, "evidence": None,
           "reason": None, "retry_allowed": False, "engineering_acceptance": "not_evaluated"}
    with _open(cfg) as con:
        h = models.header(con, kind, version_id)
        if h["status"] == "draft" or not h["qc_ready_at"] or not h["qc_report_file_id"]:
            return out
        rid, at = h["qc_report_file_id"], h["qc_ready_at"]
        out.update(report_file_id=rid, submitted_at=at)
        state = latest(con, kind, version_id, rid, at)
        recorded = _latest_evidence(con, kind, version_id, rid, at)
        waiting = h["status"] == "qc_ready"
        if state is None:
            return dict(out, state="not_recorded", retry_allowed=waiting)
        if state == "failed":
            return dict(out, state="failed", reason=(recorded or {}).get("reason"), retry_allowed=waiting)
        if state == "pending":
            return dict(out, state="pending", retry_allowed=waiting)
        try:
            now = evidence(cfg, con, kind, version_id, rid)
        except CaptureFailed as e:
            return dict(out, state="stale", evidence=recorded, reason=str(e), retry_allowed=waiting)
        if now != recorded:
            return dict(out, state="stale", evidence=recorded,
                        reason="the QC report or qc_summary.json differs from what was captured",
                        retry_allowed=waiting)
        return dict(out, state="captured", evidence=recorded)


def retry(cfg, kind: str, version_id: int, report_id: int, submitted_at: str) -> dict:
    """Capture the exact current submission again (not a decision). Raises SubmissionChanged if it isn't the
    current one, CaptureFailed (recorded as failed) if its QC still isn't there."""
    _kind(kind)
    with _open(cfg) as con:
        ev = capture(cfg, con, kind, version_id, report_id, submitted_at)
    return {"schema": {"name": RETRY_SCHEMA, "version": SCHEMA_VERSION}, "kind": kind, "version_id": version_id,
            "state": "captured", "report_file_id": report_id, "submitted_at": submitted_at, "evidence": ev,
            "engineering_acceptance": "not_evaluated"}

