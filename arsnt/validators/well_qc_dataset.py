"""Read-only versioned well QA/QC dataset for Studio and CLI consumers (#512).

Reads stored SQLite well tables for one exact well_model_versions row, computes a deterministic
stored-source fingerprint and per-well inventory summaries, and attaches recorded QC findings
without mutating the database, triggering builds, or bypassing engineering approval gates.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from .well_qc_schema import SCHEMA_NAME, SCHEMA_VERSION

FINGERPRINT_PREFIX = "arsnt.well_qc_source.v1"

_WELL_TABLES = (
    ("well_groups", "group_name"),
    ("wells", "well_name"),
    ("well_trajectory", "well_name, md"),
    ("well_completions", "well_name, event_date, id"),
    ("well_events", "well_name, event_date, mode, id"),
    ("well_econ_limits", "well_name"),
)


def _clean_value(v):
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def _row_dict(row) -> dict:
    return {k: _clean_value(row[k]) for k in row.keys() if k != "version_id"}


def _parse_json_field(raw, default):
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, type(default)) else default
    except (TypeError, ValueError):
        return default


def _capture(con, version_id: int) -> tuple[dict, dict | None, dict[str, list[dict]]]:
    """Capture one well revision, optional linked geo revision, and all stored well tables in one snapshot."""
    row = con.execute(
        """
        SELECT v.id, v.well_model_id, m.name AS model_name, v.version, v.status,
               v.unit_system, v.geo_version_id, v.start_date, v.user_description,
               v.assumptions_json, v.qc_report_file_id, v.origin, v.source_deck_file_id,
               v.created_by, v.created_at, v.qc_ready_at, v.decided_at
        FROM well_model_versions v
        JOIN well_models m ON m.id = v.well_model_id
        WHERE v.id = ?
        """,
        (version_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"well model version {version_id} not found")
    header = {k: _clean_value(row[k]) for k in row.keys()}

    geo_revision = None
    if header.get("geo_version_id") is not None:
        g = con.execute(
            """
            SELECT g.id AS version_id, gm.name AS model_name, g.version, g.status, g.unit_system
            FROM geo_model_versions g
            JOIN geo_models gm ON gm.id = g.geo_model_id
            WHERE g.id = ?
            """,
            (header["geo_version_id"],),
        ).fetchone()
        if g is not None:
            geo_revision = {k: _clean_value(g[k]) for k in g.keys()}

    tables: dict[str, list[dict]] = {}
    for table, order_by in _WELL_TABLES:
        rows = con.execute(
            f"SELECT * FROM {table} WHERE version_id = ? ORDER BY {order_by}",
            (version_id,),
        ).fetchall()
        tables[table] = [_row_dict(r) for r in rows]

    return header, geo_revision, tables


def _fingerprint(revision: dict, tables: dict[str, list[dict]]) -> str:
    payload = {
        "revision": {
            "version_id": revision["version_id"],
            "model_name": revision["model_name"],
            "version": revision["version"],
            "unit_system": revision["unit_system"],
            "geo_version_id": revision["geo_version_id"],
            "start_date": revision["start_date"],
            "origin": revision["origin"],
        },
        "tables": tables,
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return f"{FINGERPRINT_PREFIX}:{hashlib.sha256(blob).hexdigest()}"


def _summarize_wells(tables: dict[str, list[dict]]) -> list[dict]:
    traj_by_well: dict[str, list[dict]] = {}
    for r in tables["well_trajectory"]:
        traj_by_well.setdefault(r["well_name"], []).append(r)
    comp_by_well: dict[str, list[dict]] = {}
    for r in tables["well_completions"]:
        comp_by_well.setdefault(r["well_name"], []).append(r)
    ev_by_well: dict[str, list[dict]] = {}
    for r in tables["well_events"]:
        ev_by_well.setdefault(r["well_name"], []).append(r)
    econ_wells = {r["well_name"] for r in tables["well_econ_limits"]}

    summaries: list[dict] = []
    for w in tables["wells"]:
        name = w["well_name"]
        traj = traj_by_well.get(name, [])
        comps = comp_by_well.get(name, [])
        evs = ev_by_well.get(name, [])
        has_traj = len(traj) > 0
        has_ijk = any(c.get("i") is not None and c.get("j") is not None for c in comps) or (
            w.get("head_i") is not None and w.get("head_j") is not None
        )
        if has_traj and has_ijk:
            coord_mode = "trajectory_and_ijk"
        elif has_traj:
            coord_mode = "trajectory_only"
        else:
            coord_mode = "ijk_only"
        summaries.append({
            "well_name": name,
            "well_type": w["well_type"],
            "preferred_phase": w["preferred_phase"],
            "group_name": w["group_name"],
            "head_i": w.get("head_i"),
            "head_j": w.get("head_j"),
            "head_x": w.get("head_x"),
            "head_y": w.get("head_y"),
            "ref_depth": w.get("ref_depth"),
            "coordinate_mode": coord_mode,
            "has_trajectory": has_traj,
            "trajectory_station_count": len(traj),
            "completion_count": len(comps),
            "open_completion_count": sum(1 for c in comps if c.get("state") == "OPEN"),
            "history_event_count": sum(1 for e in evs if e.get("mode") == "HISTORY"),
            "prediction_event_count": sum(1 for e in evs if e.get("mode") == "PREDICTION"),
            "has_econ_limits": name in econ_wells,
        })
    return summaries


def load_qc_summary(qc_summary_path: Path | None) -> dict:
    """Read recorded qc_summary.json if present; never fabricate pass outcomes when absent."""
    if qc_summary_path is None or not qc_summary_path.is_file():
        return {"status": "not_available", "findings": [], "reason": "no recorded qc_summary.json for this revision"}
    try:
        raw = json.loads(qc_summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"status": "unreadable", "findings": [], "reason": f"could not read qc_summary.json: {exc}"}
    if not isinstance(raw, dict):
        return {"status": "unreadable", "findings": [], "reason": "qc_summary.json is not a JSON object"}
    findings = raw.get("findings")
    if not isinstance(findings, list):
        findings = []
    return {"status": "available", "findings": [f for f in findings if isinstance(f, dict)], "reason": None}


def build(
    header: dict,
    geo_revision: dict | None,
    tables: dict[str, list[dict]],
    qc_summary: dict | None = None,
) -> dict:
    """Assemble the versioned well QA/QC dataset payload from captured read-only records."""
    revision = {
        "version_id": header["id"],
        "well_model_id": header["well_model_id"],
        "model_name": header["model_name"],
        "version": header["version"],
        "status": header["status"],
        "unit_system": header["unit_system"],
        "origin": header["origin"],
        "start_date": header.get("start_date"),
        "geo_version_id": header.get("geo_version_id"),
        "geo_revision": geo_revision,
        "qc_report_file_id": header.get("qc_report_file_id"),
        "source_deck_file_id": header.get("source_deck_file_id"),
        "created_by": header.get("created_by"),
        "created_at": header.get("created_at"),
        "qc_ready_at": header.get("qc_ready_at"),
        "decided_at": header.get("decided_at"),
        "assumptions": _parse_json_field(header.get("assumptions_json"), []),
    }

    summaries = _summarize_wells(tables)
    qc = qc_summary if isinstance(qc_summary, dict) else {"status": "not_available", "findings": [], "reason": None}
    findings = qc.get("findings") or []

    status_counts = {"pass": 0, "warn": 0, "fail": 0, "other": 0}
    for f in findings:
        st = str(f.get("status") or "").lower()
        if st in ("pass", "warn", "fail"):
            status_counts[st] += 1
        else:
            status_counts["other"] += 1

    counts = {
        "wells": len(tables["wells"]),
        "producers": sum(1 for w in tables["wells"] if w.get("well_type") == "PRODUCER"),
        "injectors": sum(1 for w in tables["wells"] if w.get("well_type") == "INJECTOR"),
        "groups": len(tables["well_groups"]),
        "trajectory_stations": len(tables["well_trajectory"]),
        "wells_with_trajectory": sum(1 for s in summaries if s["has_trajectory"]),
        "completions": len(tables["well_completions"]),
        "events": len(tables["well_events"]),
        "history_events": sum(1 for e in tables["well_events"] if e.get("mode") == "HISTORY"),
        "prediction_events": sum(1 for e in tables["well_events"] if e.get("mode") == "PREDICTION"),
        "econ_limits": len(tables["well_econ_limits"]),
        "findings_total": len(findings),
        "findings_by_status": status_counts,
    }

    scope_gaps = [
        "read_only_snapshot_only",
        "no_simulator_well_index_recomputation",
    ]
    if counts["trajectory_stations"] == 0:
        scope_gaps.append("no_stored_trajectory_stations")
    if counts["history_events"] == 0:
        scope_gaps.append("no_stored_history_events")
    if qc.get("status") != "available":
        scope_gaps.append("recorded_qc_summary_not_available")

    return {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "revision": revision,
        "stored_source_fingerprint": _fingerprint(revision, tables),
        "tables": tables,
        "well_summaries": summaries,
        "qc_summary": {
            "status": qc.get("status", "not_available"),
            "reason": qc.get("reason"),
            "findings": findings,
        },
        "counts": counts,
        "scope_gaps": scope_gaps,
        "engineering_eligibility": {
            "read_only_inspection_only": True,
            "human_approval_required": True,
            "replaces_qc_or_simulator_validation": False,
        },
    }


def read_well_qc_dataset(con, version_id: int, *, qc_summary_path: Path | None = None) -> dict:
    """Read one exact well revision from an open SQLite connection into the versioned QC dataset."""
    header, geo_revision, tables = _capture(con, version_id)
    qc_summary = load_qc_summary(qc_summary_path)
    return build(header, geo_revision, tables, qc_summary)
