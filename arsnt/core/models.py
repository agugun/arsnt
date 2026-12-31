"""Model, review and deck services: the logic behind the data server's tools.

Everything here takes an open sqlite3 connection and raises ToolError on failure,
so it can be tested without MCP.
"""
from __future__ import annotations

import difflib
import json
import math
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from .. import validators
from .db import atomic, transaction
from .errors import AMBIGUOUS, DB_RULE, FORBIDDEN, INVALID_INPUT, NOT_FOUND, VALIDATION_FAILED, ToolError

KINDS = {
    "fluid": {
        "models": "fluid_models", "versions": "fluid_model_versions", "fk": "fluid_model_id",
        "sources": "fluid_version_sources",
        "tables": ["pvto", "pvdo", "pvdg", "pvtg", "pvtw", "density", "rsvd", "pbvd"],
    },
    "geo": {
        "models": "geo_models", "versions": "geo_model_versions", "fk": "geo_model_id",
        "sources": "geo_version_sources",
        "tables": ["geo_properties", "faults", "fault_multipliers"],
    },
    "res": {
        "models": "res_models", "versions": "res_model_versions", "fk": "res_model_id",
        "sources": "res_version_sources",
        "tables": ["res_properties", "swof", "sgof", "swfn", "sgfn", "sof3", "rock", "contacts", "aquifers", "aquifer_connections",
                   "rock_lab_series", "rock_lab_points"],
    },
    "well": {
        "models": "well_models", "versions": "well_model_versions", "fk": "well_model_id",
        "sources": "well_version_sources",
        "tables": ["well_groups", "wells", "well_trajectory", "well_completions", "well_events",
                   "well_econ_limits", "group_controls", "vfp_tables"],
    },
}
# header columns a writer may never set directly
PROTECTED = {"id", "version", "status", "qc_json", "qc_report_file_id", "created_at", "qc_ready_at", "decided_at"}
DRAFT_EDITABLE = {"user_description", "spec_json", "assumptions_json", "start_date", "geo_version_id",
                  "minpv", "pinch_threshold"}


def _k(kind: str) -> dict:
    if kind not in KINDS:
        raise ToolError(INVALID_INPUT, f"unknown model kind '{kind}'", {"allowed": list(KINDS)})
    return KINDS[kind]


def _columns(con, table: str) -> list[str]:
    return [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]


def _db(fn, *args):
    try:
        return fn(*args)
    except sqlite3.IntegrityError as e:
        raise ToolError(DB_RULE, str(e)) from e
    except sqlite3.OperationalError as e:
        raise ToolError(DB_RULE, str(e)) from e


def _jsonify(v):
    return json.dumps(v) if isinstance(v, (dict, list)) else v


# ----------------------------------------------------------------- versions
def create_version(con, kind: str, model_name: str, header: dict, *, origin: str = "built",
                   description: str | None = None, source_file_ids: list[int] | None = None) -> dict:
    with transaction(con):
        return _create_version_locked(con, kind, model_name, header, origin=origin,
                                      description=description, source_file_ids=source_file_ids)


def _create_version_locked(con, kind: str, model_name: str, header: dict, *, origin: str = "built",
                           description: str | None = None, source_file_ids: list[int] | None = None) -> dict:
    """Shared insert implementation; caller owns the transaction and must propagate failure."""
    if not con.in_transaction:
        raise RuntimeError("model creation requires an owned transaction")
    k = _k(kind)
    allowed = set(_columns(con, k["versions"])) - PROTECTED - {k["fk"]}
    bad = set(header) - allowed
    if bad:
        raise ToolError(INVALID_INPUT, f"unknown or protected header fields: {sorted(bad)}", {"allowed": sorted(allowed)})
    header = {kk: _jsonify(v) for kk, v in header.items()}
    header["origin"] = origin
    row = con.execute(f"SELECT id FROM {k['models']} WHERE name = ?", (model_name,)).fetchone()
    model_id = row["id"] if row else _db(con.execute, f"INSERT INTO {k['models']}(name, description) VALUES (?,?)",
                                         (model_name, description)).lastrowid
    cols = [k["fk"], "version", *header]
    cur = _db(con.execute, f"INSERT INTO {k['versions']}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
              (model_id, 0, *header.values()))
    vid = cur.lastrowid
    for fid in source_file_ids or []:
        _db(con.execute, f"INSERT INTO {k['sources']}(version_id, file_id) VALUES (?,?)", (vid, fid))
    v = con.execute(f"SELECT version FROM {k['versions']} WHERE id=?", (vid,)).fetchone()["version"]
    return {"kind": kind, "model_name": model_name, "version_id": vid, "version": v, "status": "draft", "origin": origin}

def update_draft(con, kind: str, version_id: int, fields: dict) -> dict:
    k = _k(kind)
    bad = set(fields) - DRAFT_EDITABLE
    if bad:
        raise ToolError(INVALID_INPUT, f"fields not editable: {sorted(bad)}", {"editable": sorted(DRAFT_EDITABLE)})
    present = set(_columns(con, k["versions"]))
    fields = {kk: _jsonify(v) for kk, v in fields.items() if kk in present}
    _require_status(con, kind, version_id, {"draft"})
    if fields:
        sets = ", ".join(f"{c} = ?" for c in fields)
        _db(con.execute, f"UPDATE {k['versions']} SET {sets} WHERE id = ?", (*fields.values(), version_id))
    return header(con, kind, version_id)


def write_tables(con, kind: str, version_id: int, table: str, rows: list[dict], *, replace: bool = False) -> dict:
    with transaction(con):
        return _write_tables_locked(con, kind, version_id, table, rows, replace=replace)


def _write_tables_locked(con, kind: str, version_id: int, table: str, rows: list[dict], *,
                         replace: bool = False) -> dict:
    """Shared row writer; caller owns the transaction and must propagate failure."""
    if not con.in_transaction:
        raise RuntimeError("table writes require an owned transaction")
    k = _k(kind)
    if table not in k["tables"]:
        raise ToolError(INVALID_INPUT, f"table '{table}' does not belong to a {kind} model", {"tables": k["tables"]})
    _require_status(con, kind, version_id, {"draft"})
    cols = [c for c in _columns(con, table) if c not in ("version_id", "id")]
    for i, r in enumerate(rows):
        bad = set(r) - set(cols)
        if bad:
            raise ToolError(INVALID_INPUT, f"row {i}: unknown columns {sorted(bad)}", {"columns": cols})
    if replace:
        _db(con.execute, f"DELETE FROM {table} WHERE version_id = ?", (version_id,))
    for i, r in enumerate(rows):
        names = ["version_id", *r]
        try:
            con.execute(f"INSERT INTO {table}({','.join(names)}) VALUES ({','.join('?' * len(names))})",
                        (version_id, *r.values()))
        except sqlite3.DatabaseError as e:
            raise ToolError(DB_RULE, f"{table} row {i}: {e}", {"row": r}) from e
    n = con.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE version_id=?", (version_id,)).fetchone()["n"]
    return {"table": table, "written": len(rows), "rows_now": n}


def create_validated_fluid_draft(con, model_name: str, header: dict, tables: dict[str, list[dict]], *,
                                 expected_latest_version_id: int | None) -> dict:
    """Internal draft-only unit of work for already-admitted tabular data.

    Owns a transaction; no submission, approval, source admission, adoption,
    or trusted policy outcome. Expected latest identity is a stale-write
    guard, not an authorization credential or an idempotency receipt.
    """
    with transaction(con):
        return _create_validated_fluid_draft_locked(
            con, model_name, header, tables, expected_latest_version_id=expected_latest_version_id)


def _create_validated_fluid_draft_locked(con, model_name: str, header: dict, tables: dict[str, list[dict]], *,
                                         expected_latest_version_id: int | None) -> dict:
    """Shared draft creation body. Caller owns the writer transaction."""
    if not con.in_transaction:
        raise RuntimeError("validated draft requires an owned transaction")
    if type(model_name) is not str or not model_name.strip():
        raise ToolError(INVALID_INPUT, "model name must be nonblank")
    if expected_latest_version_id is not None and (
            type(expected_latest_version_id) is not int or expected_latest_version_id < 1):
        raise ToolError(INVALID_INPUT, "expected latest version ID must be a positive integer or None")
    if type(header) is not dict or type(tables) is not dict or not tables:
        raise ToolError(INVALID_INPUT, "fluid header and nonempty table map are required")
    # Initial slice: live-oil, dry-gas black oil rows only. The protected
    # source, description, spec and tuning-evidence admission is separate.
    if (set(header) != {"unit_system", "model_type", "phases", "has_disgas", "has_vapoil"}
            or type(header["unit_system"]) is not str or header["unit_system"] not in ("METRIC", "FIELD")
            or header["model_type"] != "black_oil" or header["phases"] != "OIL,WATER,GAS"
            or type(header["has_disgas"]) is not int or header["has_disgas"] != 1
            or type(header["has_vapoil"]) is not int or header["has_vapoil"] != 0):
        raise ToolError(INVALID_INPUT, "complete draft requires the supported explicit black-oil header")
    if any(type(key) is not str or key not in {"pvto", "pvdg", "pvtw", "density", "rsvd", "pbvd"} for key in tables):
        raise ToolError(INVALID_INPUT, "unknown fluid table in complete draft")
    if any(type(rows) is not list or any(type(row) is not dict for row in rows) for rows in tables.values()):
        raise ToolError(INVALID_INPUT, "each fluid table requires a list of rows")
    # The entry point only accepts already-admitted numerical row data.
    # Reject nonfinite or nonnumeric values rather than relying on SQLite coercion.
    for rows in tables.values():
        for row in rows:
            if any(type(key) is not str or type(value) not in (int, float)
                   or (type(value) is float and not math.isfinite(value))
                   or (type(value) is int and not -(1 << 63) <= value < (1 << 63))
                   for key, value in row.items()):
                raise ToolError(INVALID_INPUT, "fluid row must contain finite numeric fields")
            if any(key in row and (type(row[key]) is not int or row[key] < 1)
                   for key in ("pvtnum", "eqlnum")):
                raise ToolError(INVALID_INPUT, "region identifiers must be positive integers")
            if "is_saturated" in row and (type(row["is_saturated"]) is not int or row["is_saturated"] not in (0, 1)):
                raise ToolError(INVALID_INPUT, "saturation marker must be integer zero or one")
    row = con.execute(
        "SELECT v.id FROM fluid_model_versions v JOIN fluid_models m ON m.id=v.fluid_model_id "
        "WHERE m.name=? ORDER BY v.version DESC LIMIT 1", (model_name,)).fetchone()
    latest = row["id"] if row else None
    if latest != expected_latest_version_id:
        raise ToolError(INVALID_INPUT, "latest fluid revision changed; refresh before creating a draft",
                        {"expected_latest_version_id": expected_latest_version_id,
                         "current_latest_version_id": latest})
    version = _create_version_locked(con, "fluid", model_name, header)
    vid = version["version_id"]
    for table in KINDS["fluid"]["tables"]:
        if table in tables:
            _write_tables_locked(con, "fluid", vid, table, tables[table])
    result = run_validator(con, "fluid", vid)
    if not result["passed"]:
        raise ToolError(VALIDATION_FAILED, "complete fluid draft failed legacy validation", result)
    return {**version, "validator": result}

def header(con, kind: str, version_id: int) -> dict:
    k = _k(kind)
    row = con.execute(
        f"SELECT v.*, m.name AS model_name FROM {k['versions']} v JOIN {k['models']} m ON m.id = v.{k['fk']} WHERE v.id = ?",
        (version_id,)).fetchone()
    if not row:
        raise ToolError(NOT_FOUND, f"{kind} version {version_id} not found")
    d = dict(row)
    for j in ("spec_json", "assumptions_json", "qc_json"):
        if d.get(j):
            try:
                d[j] = json.loads(d[j])
            except ValueError:
                pass
    return d


def get_model(con, kind: str, version_id: int, *, approved_only: bool = False, tables: bool = True) -> dict:
    h = header(con, kind, version_id)
    if approved_only and h["status"] != "approved":
        raise ToolError(FORBIDDEN, f"{kind} {h['model_name']} v{h['version']} is {h['status']}, not approved")
    out = {"header": h}
    if tables:
        out["tables"] = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE version_id=?", (version_id,))]
                         for t in _k(kind)["tables"]}
    return out


def list_models(con, kind: str | None = None, status: str | None = None) -> list[dict]:
    out = []
    for kd in ([kind] if kind else KINDS):
        k = _k(kd)
        sql = (f"SELECT v.id AS version_id, m.name AS model_name, v.version, v.status, v.origin, v.unit_system, v.created_at "
               f"FROM {k['versions']} v JOIN {k['models']} m ON m.id = v.{k['fk']}")
        args = ()
        if status:
            sql += " WHERE v.status = ?"
            args = (status,)
        out += [{"kind": kd, **dict(r)} for r in con.execute(sql + " ORDER BY m.name, v.version", args)]
    return out


def _require_status(con, kind, version_id, allowed: set[str]):
    h = header(con, kind, version_id)
    if h["status"] not in allowed:
        raise ToolError(FORBIDDEN, f"{kind} {h['model_name']} v{h['version']} is {h['status']}; needs {sorted(allowed)}")
    return h


# ----------------------------------------------------------------- validation and review
def run_validator(con, kind: str, version_id: int) -> dict:
    header(con, kind, version_id)
    issues = validators.run(kind, con, version_id)
    errors, warnings = validators.split(issues)
    return {"passed": not errors, "errors": errors, "warnings": warnings}


QC_AGAIN = "run the QC notebook again (run_qc_notebook) and submit the report it returns"


def check_qc_report(con, file_id: int | None) -> dict:
    """The file a version is submitted with is a QC report the reviewer can open (#338): registered as a qc_report,
    on disk, and its bytes the ones registered. Returns its row."""
    from pathlib import Path
    from .files import sha256_of
    if file_id is None:
        raise ToolError(INVALID_INPUT, f"a version is submitted with its QC report file: {QC_AGAIN}")
    f = con.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    if f is None:
        raise ToolError(NOT_FOUND, f"QC report file {file_id} is not registered: {QC_AGAIN}")
    if f["kind"] != "qc_report":
        raise ToolError(INVALID_INPUT, f"file {file_id} ({Path(f['path']).name}) is a {f['kind']}, not a QC report: "
                                       f"{QC_AGAIN}")
    if not Path(f["path"]).is_file():
        raise ToolError(NOT_FOUND, f"QC report file {file_id} is no longer on disk ({f['path']}): {QC_AGAIN}")
    if sha256_of(Path(f["path"])) != f["sha256"]:
        raise ToolError(INVALID_INPUT, f"QC report file {file_id} ({f['path']}) has changed since it was "
                                       f"registered: {QC_AGAIN}")
    return dict(f)


def submit_for_review(con, kind: str, version_id: int, qc_report_file_id: int, metrics: dict | None = None,
                      accept_validator_errors: bool = False) -> dict:
    """Re-run the validator server-side; only a clean result moves the version to qc_ready.
    accept_validator_errors is for imported models only: the data is stored as it ran in OPM and the
    validator findings go to the reviewer in qc_json instead of blocking."""
    k = _k(kind)
    h = _require_status(con, kind, version_id, {"draft"})
    check_qc_report(con, qc_report_file_id)
    result = run_validator(con, kind, version_id)
    if not result["passed"] and not (accept_validator_errors and h["origin"] == "imported"):
        raise ToolError(VALIDATION_FAILED, f"{len(result['errors'])} validator error(s); fix and resubmit", result)
    qc = {"validator": {"errors": len(result["errors"]), "error_list": result["errors"], "warnings": result["warnings"],
                        "accepted_as_imported": bool(result["errors"])}, "metrics": metrics or {}}
    with transaction(con):
        # the submission's identity (#339): later than this version's previous submission, whatever the clock says,
        # so a resubmission with the same report is always another submission. qc_json keeps the previous time
        # through a return to draft, which clears qc_ready_at; the schema's own stamp is the fallback
        prev = (header(con, kind, version_id)["qc_json"] or {}).get("submitted_at")
        qc["submitted_at"] = submitted = submission_time(prev)
        if kind == "fluid":
            # Atomic with the legacy submission; a crash before capture is
            # observable without modifying the frozen engineering header.
            from ..fluid.capture_lifecycle import record
            record(con, version_id, qc_report_file_id, submitted, "pending")
        elif kind in ("geo", "res", "well"):
            # #669: the same for geological, rock and well, under each kind's own tool name
            from .auto_qc import record as record_qc
            record_qc(con, kind, version_id, qc_report_file_id, submitted, "pending")
        _db(con.execute, f"UPDATE {k['versions']} SET qc_json = ?, qc_report_file_id = ? WHERE id = ?",
            (json.dumps(qc), qc_report_file_id, version_id))
        _db(con.execute, f"UPDATE {k['versions']} SET status = 'qc_ready', qc_ready_at = ? WHERE id = ?",
            (submitted, version_id))
        # Return this transaction's submission identity, not a later concurrent revision.
        h = header(con, kind, version_id)
    return h


def _now() -> datetime:
    return datetime.now(timezone.utc)


def submission_time(prev: str | None = None) -> str:
    """Now, in UTC to the microsecond as SQLite writes datetimes ('2026-12-15 10:00:00.123456'), and always later
    than prev (a version's previous submission), even when the clock hasn't moved or went back (#339)."""
    t = _now().replace(tzinfo=None)
    if prev:
        last = datetime.fromisoformat(prev)
        if t <= last:
            t = last + timedelta(microseconds=1)
    return t.strftime("%Y-%m-%d %H:%M:%S.%f")


def return_to_draft(con, kind: str, version_id: int) -> dict:
    k = _k(kind)
    _require_status(con, kind, version_id, {"qc_ready"})
    _db(con.execute, f"UPDATE {k['versions']} SET status = 'draft' WHERE id = ?", (version_id,))
    return header(con, kind, version_id)


def list_pending(con) -> list[dict]:
    return list_models(con, status="qc_ready")


def get_qc_report(con, kind: str, version_id: int) -> dict:
    h = header(con, kind, version_id)
    f = None
    if h["qc_report_file_id"]:
        r = con.execute("SELECT id, path FROM files WHERE id=?", (h["qc_report_file_id"],)).fetchone()
        f = dict(r) if r else None
    return {"kind": kind, "model_name": h["model_name"], "version": h["version"], "status": h["status"],
            "qc_ready_at": h["qc_ready_at"], "qc_report": f, "qc": h["qc_json"], "assumptions": h["assumptions_json"]}


def open_change_comments(con, kind: str, version_id: int) -> list[int]:
    """Open change comments on a version: while any is open, the version can't be approved (#336)."""
    return [r[0] for r in con.execute("SELECT id FROM review_feedback WHERE model_kind = ? AND version_id = ? AND "
                                      "status = 'open' AND severity = 'change' ORDER BY id", (kind, version_id))]


class _ReviewGuardError(ToolError):
    """Stable preflight reason, without changing the existing decision error payload."""

    def __init__(self, code: str, reason: str, message: str):
        super().__init__(code, message)
        self.reason = reason


def _still_as_submitted(con, name: str, file_id: int) -> None:
    """The version's QC report is still the file submitted (#379): on disk, its bytes the registered ones."""
    from pathlib import Path
    from .files import sha256_of
    f = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (file_id,)).fetchone()
    reason = what = None
    try:
        if f is None or not Path(f["path"]).is_file():
            reason, what = "report_missing", "is no longer on disk"
        elif sha256_of(Path(f["path"])) != f["sha256"]:
            reason, what = "report_changed", "has changed since it was submitted"
    except OSError:
        reason, what = "report_unreadable", "could not be read"
    if what:
        raise _ReviewGuardError(INVALID_INPUT, reason,
                                f"{name}'s QC report (file {file_id}) {what}, so what you looked at may not be "
                                "what was submitted: the modeler returns the version to draft, runs QC again "
                                "and resubmits; nothing was recorded")


def _check_review_guard(con, kind: str, h: dict, decision: str, qc_report_file_id: int | None,
                        qc_ready_at: str | None) -> None:
    """Common existing decision guards. Caller supplies a header from its current DB transaction.

    This is the legacy review policy, not the new versioned engineering eligibility policy (#439).
    The actual writer calls this again in its write transaction, never trusting a prior read.
    """
    name = f"{kind} {h['model_name']} v{h['version']}"
    if h["status"] != "qc_ready":
        raise _ReviewGuardError(FORBIDDEN, "not_qc_ready", f"{name} is {h['status']}; needs ['qc_ready']")
    if not qc_report_file_id:
        raise _ReviewGuardError(INVALID_INPUT, "report_required",
                                f"say which QC report of {name} you decided on (qc_report_file_id "
                                f"{h['qc_report_file_id']} is its report)")
    if int(qc_report_file_id) != h["qc_report_file_id"]:
        raise _ReviewGuardError(INVALID_INPUT, "stale_report",
                                f"{name}'s QC report changed since you looked at it (now file "
                                f"{h['qc_report_file_id']}, you were shown file {qc_report_file_id}): "
                                "look at the new report, then decide; nothing was recorded")
    if qc_ready_at and qc_ready_at != h["qc_ready_at"]:
        raise _ReviewGuardError(INVALID_INPUT, "stale_submission",
                                f"{name} was resubmitted since you looked at it (at {h['qc_ready_at']}, "
                                f"you were shown the one submitted at {qc_ready_at}): look at it again, "
                                "then decide; nothing was recorded")
    _still_as_submitted(con, name, h["qc_report_file_id"])
    if decision == "approved":
        from .warning_review import failed, findings
        try:
            found = findings(con, kind, h)          # readable, and those submitted (#815)
        except ToolError as e:
            raise _ReviewGuardError(e.code, "qc_summary_changed", e.message) from e
        if why := failed(found):                    # nobody overrides one, [study] auto_approve included (#818)
            raise _ReviewGuardError(INVALID_INPUT, "mandatory_check_failed",
                                    f"{name} failed a mandatory QC check: {why}. Correct the version and resubmit it, "
                                    "or reject it")
    blockers = open_change_comments(con, kind, h["id"]) if decision == "approved" else []
    if blockers:
        raise _ReviewGuardError(INVALID_INPUT, "open_change_comments", f"open change comment(s) on {name}: "
                                + ", ".join(f"#{i}" for i in blockers)
                                + "; they are answered first (or reject the version)")


def review_readiness(con, kind: str, version_id: int, *, qc_report_file_id: int | None = None,
                     qc_ready_at: str | None = None) -> dict:
    """Read the exact version in the caller's read snapshot. No approvals or other writes.

    Omitted identities mean the current submission was queried, not that an engineer saw it.
    A successful legacy guard is neither engineering eligibility under #439 nor authorization.
    """
    from . import warning_review
    h = header(con, kind, version_id)
    try:
        found = warning_review.findings(con, kind, h)
    except ToolError:
        found = None                                # the guard says why
    f = con.execute("SELECT id, path, sha256 FROM files WHERE id = ?", (h["qc_report_file_id"],)).fetchone()
    record = con.execute(
        "SELECT id, decision, reviewer, comment, qc_report_file_id, decided_at FROM approvals "
        "WHERE model_kind = ? AND version_id = ? ORDER BY id DESC LIMIT 1", (kind, version_id)).fetchone()
    history = dict(record) if record else None
    if history:
        history["justifications"] = warning_review.recorded(con, history["id"])       # #815
        # A stored reviewer name is historical provenance, not proof of human identity.
        history["provenance"] = ("legacy_auto" if history["reviewer"] == "auto (approval disabled)"
                                 else "recorded_reviewer")
    try:
        _check_review_guard(con, kind, h, "approved",
                            h["qc_report_file_id"] if qc_report_file_id is None else qc_report_file_id,
                            qc_ready_at)
    except _ReviewGuardError as e:
        legacy = {"guard_passed": False, "reason": e.reason, "message": e.message}
    else:
        legacy = {"guard_passed": True, "reason": None,
                  "message": "Current review guards passed; a decision must still be made through the reviewer."}
    return {
        "kind": kind, "version_id": version_id, "model_name": h["model_name"], "version": h["version"],
        "status": h["status"], "qc_ready_at": h["qc_ready_at"], "qc_report": dict(f) if f else None,
        "open_change_comments": open_change_comments(con, kind, version_id), "qc_findings": found,
        "recorded_decision": history, "legacy_review": legacy,
        "engineering_acceptance": {"state": "not_evaluated", "reason": "versioned_policy_unavailable",
                                   "message": "Versioned rule, evidence and dependency eligibility is not yet evaluated."},
    }


def decide(con, kind: str, version_id: int, decision: str, reviewer: str, qc_report_file_id: int,
           comment: str | None = None, qc_ready_at: str | None = None, justifications: dict[str, str] | None = None,
           automatic: bool = False) -> dict:
    """Record a person's decision on a qc_ready version. Every path (the terminal, the review workbench, the
    reviewer server) comes here, so the rules are kept once (#336), checked and recorded in one transaction:
    qc_report_file_id is the report the reviewer was shown, and must still be the version's; qc_ready_at, when
    given, is when the version they were shown was submitted (a version taken back to draft, changed and resubmitted
    with the same report is another submission); approval needs no open change comment, and a justification of each
    material warning (justifications: finding -> text, warning_review.findings; #815), recorded with it. automatic:
    [study] auto_approve, where no person decides, so none is justified
    (a failed mandatory check still blocks). The schema keeps every qc_ready version with a
    report."""
    from . import warning_review
    if decision not in ("approved", "rejected"):
        raise ToolError(INVALID_INPUT, "decision must be 'approved' or 'rejected'")
    if decision == "rejected" and not (comment or "").strip():
        raise ToolError(INVALID_INPUT, "a rejection needs a comment")
    with atomic(con):
        h = header(con, kind, version_id)
        _check_review_guard(con, kind, h, decision, qc_report_file_id, qc_ready_at)
        justified = [] if automatic or decision == "rejected" else warning_review.check(con, kind, h, justifications)
        cur = _db(con.execute, "INSERT INTO approvals(model_kind, version_id, decision, reviewer, comment, "
                               "qc_report_file_id) VALUES (?,?,?,?,?,?)",
                  (kind, version_id, decision, reviewer, comment, qc_report_file_id))
        warning_review.record(con, cur.lastrowid, kind, version_id, justified)
    return header(con, kind, version_id)


def approve_together(con, versions: list[dict], reviewer: str, comment: str | None = None) -> list[dict]:
    """Approve several versions, all or none (#814): each through decide, so by the same rules and with the same
    record as approving it alone, in one transaction. versions: kind, version_id, qc_report_file_id,
    qc_ready_at and justifications of each, as decide takes them. Returns their headers, geo first: res and well are built on it."""
    order = ("geo", "fluid", "res", "well")
    keys = [(v["kind"], int(v["version_id"])) for v in versions]
    if len(keys) < 2:
        raise ToolError(INVALID_INPUT, "name two or more versions to approve together")
    if twice := sorted({k for k in keys if keys.count(k) > 1}):
        raise ToolError(INVALID_INPUT, "named twice: " + ", ".join(f"{k} version {i}" for k, i in twice))
    for kind, _ in keys:
        _k(kind)
    with atomic(con):
        return [{"kind": v["kind"], **decide(con, v["kind"], int(v["version_id"]), "approved", reviewer,
                                             v["qc_report_file_id"], comment, v.get("qc_ready_at"),
                                             v.get("justifications"))}
                for v in sorted(versions, key=lambda v: (order.index(v["kind"]), int(v["version_id"])))]


# ----------------------------------------------------------------- spoken names
_NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                   "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_KIND_WORDS = {"fluid": "fluid", "pvt": "fluid", "oil": None, "geo": "geo", "grid": "geo", "geological": "geo",
               "well": "well", "wells": "well", "res": "res", "reservoir": "res", "scal": "res"}


def resolve_name(con, text: str, kind: str | None = None) -> dict:
    """Turn a spoken reference ('field A oil version three', 'latest approved geo') into version ids."""
    t = text.lower()
    m = re.search(r"\b(?:version|v)\s*(\d+|" + "|".join(_NUM) + r")\b", t)
    version = None
    if m:
        version = int(m.group(1)) if m.group(1).isdigit() else _NUM[m.group(1)]
        t = t[:m.start()] + t[m.end():]
    latest_approved = "latest approved" in t or "approved" in t and version is None
    latest = "latest" in t
    if kind is None:
        for w, kd in _KIND_WORDS.items():
            if kd and re.search(rf"\b{w}\b", t):
                kind = kd
                break
    words = [w for w in re.split(r"[\s_\-]+", re.sub(r"\b(latest|approved|the|model|version|deck|of|for)\b", " ", t)) if w]
    candidates = []
    for row in list_models(con, kind):
        name = row["model_name"].lower()
        compact = re.sub(r"[\s_\-]+", "", name)
        joined = "".join(words)
        score = max(difflib.SequenceMatcher(None, joined, compact).ratio(),
                    sum(w in name for w in words) / max(len(words), 1))
        if score >= 0.5:
            candidates.append({**row, "score": round(score, 2)})
    if version is not None:
        candidates = [c for c in candidates if c["version"] == version]
    elif latest_approved:
        candidates = [c for c in candidates if c["status"] == "approved"]
        candidates = _latest_per_model(candidates)
    elif latest:
        candidates = _latest_per_model(candidates)
    candidates.sort(key=lambda c: (-c["score"], c["model_name"], -c["version"]))
    if not candidates:
        raise ToolError(NOT_FOUND, f"no model matches '{text}'")
    top = [c for c in candidates if c["score"] == candidates[0]["score"]]
    if len(top) > 1 and len({(c["kind"], c["version_id"]) for c in top}) > 1:
        return {"match": None, "candidates": top, "ambiguous": True}
    return {"match": candidates[0], "candidates": candidates[:5], "ambiguous": False}


def _latest_per_model(cands):
    best = {}
    for c in cands:
        key = (c["kind"], c["model_name"])
        if key not in best or c["version"] > best[key]["version"]:
            best[key] = c
    return list(best.values())


# ----------------------------------------------------------------- decks
def create_deck(con, name: str, requirement_text: str, spec: dict, fluid_version_id: int, geo_version_id: int,
                well_version_id: int, res_version_id: int, origin: str = "built") -> dict:
    cur = _db(con.execute,
              "INSERT INTO decks(name, requirement_text, spec_json, fluid_version_id, geo_version_id, well_version_id, "
              "res_version_id, origin) VALUES (?,?,?,?,?,?,?,?)",
              (name, requirement_text, json.dumps(spec), fluid_version_id, geo_version_id, well_version_id,
               res_version_id, origin))
    return get_deck(con, cur.lastrowid)


def add_deck_file(con, deck_id: int, file_id: int, role: str, main: bool = False) -> dict:
    _db(con.execute, "INSERT OR REPLACE INTO deck_files(deck_id, file_id, role) VALUES (?,?,?)", (deck_id, file_id, role))
    if main:
        _db(con.execute, "UPDATE decks SET deck_file_id = ? WHERE id = ?", (file_id, deck_id))
    return get_deck(con, deck_id)


def run_file(con, deck_id: int) -> dict | None:
    """The file a run of the deck starts from (its role DATA file, the first registered), or the deck's main file if it
    has none: the one runs, the initialisation view and its gate all use (#341)."""
    r = con.execute("SELECT f.id, f.path FROM deck_files df JOIN files f ON f.id = df.file_id "
                    "WHERE df.deck_id = ? AND df.role = 'DATA' ORDER BY df.rowid LIMIT 1", (deck_id,)).fetchone()
    r = r or con.execute("SELECT f.id, f.path FROM decks d JOIN files f ON f.id = d.deck_file_id WHERE d.id = ?",
                         (deck_id,)).fetchone()
    return dict(r) if r else None


def set_deck_status(con, deck_id: int, status: str, validation_log: str | None = None) -> dict:
    _db(con.execute, "UPDATE decks SET status = ?, validation_log = COALESCE(?, validation_log) WHERE id = ?",
        (status, validation_log, deck_id))
    return get_deck(con, deck_id)


def get_deck(con, deck_id: int) -> dict:
    r = con.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if not r:
        raise ToolError(NOT_FOUND, f"deck {deck_id} not found")
    d = dict(r)
    d["spec_json"] = json.loads(d["spec_json"])
    d["files"] = [dict(x) for x in con.execute(
        "SELECT f.id, f.path, df.role FROM deck_files df JOIN files f ON f.id = df.file_id WHERE df.deck_id = ?", (deck_id,))]
    return d


def list_decks(con) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT id, name, status, origin, fluid_version_id, geo_version_id, "
                                         "res_version_id, well_version_id, created_at FROM decks ORDER BY id")]


def ambiguous(result: dict) -> None:
    if result.get("ambiguous"):
        raise ToolError(AMBIGUOUS, "more than one model matches; please choose", result["candidates"])


def review_state(submit_result: dict) -> str:
    """How a pipeline's summary describes a submitted version: waiting for review, or approved automatically."""
    if submit_result.get("auto_approved"):
        return "passed its validator and was approved automatically (approval is disabled)"
    return "is waiting for your review"

