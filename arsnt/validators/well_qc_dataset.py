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
            SELECT g.id AS version_id, gm.name AS model_name, g.version, g.status, g.unit_system,
                   g.nx, g.ny, g.nz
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


def evaluate_well_checks(
    tables: dict[str, list[dict]],
    geo_revision: dict | None = None,
) -> dict:
    """Evaluate deterministic, read-only trajectory, completion, and control consistency checks."""
    wells = tables.get("wells") or []
    if not wells:
        return {
            "status": "not_available",
            "reason": "no wells stored for this revision",
            "counts": {"pass": 0, "warn": 0, "fail": 0},
            "checks": [],
        }

    well_type_by_name = {w["well_name"]: str(w.get("well_type") or "").upper() for w in wells}
    traj_by_well: dict[str, list[dict]] = {}
    for r in tables.get("well_trajectory") or []:
        traj_by_well.setdefault(r["well_name"], []).append(r)
    comp_by_well: dict[str, list[dict]] = {}
    for r in tables.get("well_completions") or []:
        comp_by_well.setdefault(r["well_name"], []).append(r)
    ev_by_well: dict[str, list[dict]] = {}
    for r in tables.get("well_events") or []:
        ev_by_well.setdefault(r["well_name"], []).append(r)

    nx = geo_revision.get("nx") if isinstance(geo_revision, dict) else None
    ny = geo_revision.get("ny") if isinstance(geo_revision, dict) else None
    nz = geo_revision.get("nz") if isinstance(geo_revision, dict) else None

    checks: list[dict] = []

    def _add(area: str, check: str, well_name: str | None, status: str, detail: str) -> None:
        checks.append({
            "area": area,
            "check": check,
            "well_name": well_name,
            "status": status,
            "detail": detail,
        })

    # 1. Trajectory checks: MD monotonicity and TVD <= MD
    traj_md_range: dict[str, tuple[float, float]] = {}
    for w in wells:
        name = w["well_name"]
        stations = traj_by_well.get(name) or []
        if not stations:
            continue
        mds: list[float] = []
        non_mono = False
        tvd_exceeds = 0
        for st in stations:
            md = st.get("md")
            tvd = st.get("tvd")
            if md is None or not isinstance(md, (int, float)) or isinstance(md, bool):
                non_mono = True
                continue
            md_f = float(md)
            if mds and md_f <= mds[-1]:
                non_mono = True
            mds.append(md_f)
            if tvd is not None and isinstance(tvd, (int, float)) and not isinstance(tvd, bool):
                if float(tvd) > md_f + 1e-6:
                    tvd_exceeds += 1
        if mds:
            traj_md_range[name] = (min(mds), max(mds))
        if non_mono:
            _add("trajectory", "md_monotonic", name, "fail", f"{len(stations)} stations contain non-increasing or missing MD")
        else:
            _add("trajectory", "md_monotonic", name, "pass", f"{len(stations)} stations strictly increasing in MD")
        if tvd_exceeds > 0:
            _add("trajectory", "tvd_le_md", name, "fail", f"{tvd_exceeds} station(s) have TVD > MD")
        else:
            _add("trajectory", "tvd_le_md", name, "pass", f"all {len(stations)} stations satisfy TVD <= MD")

    # 2. Completion MD and IJK bounds
    for w in wells:
        name = w["well_name"]
        comps = comp_by_well.get(name) or []
        if not comps:
            continue
        md_issues: list[str] = []
        has_md = False
        ijk_issues: list[str] = []
        has_ijk = False
        diam_issues: list[str] = []
        has_diam = False
        md_bounds = traj_md_range.get(name)

        for c in comps:
            top_md, bot_md = c.get("top_md"), c.get("bottom_md")
            if top_md is not None or bot_md is not None:
                has_md = True
                if top_md is not None and bot_md is not None and float(top_md) > float(bot_md):
                    md_issues.append(f"top_md ({top_md}) > bottom_md ({bot_md})")
                if md_bounds is not None:
                    lo, hi = md_bounds
                    if top_md is not None and float(top_md) < lo - 1e-6:
                        md_issues.append(f"top_md ({top_md}) < trajectory min MD ({lo})")
                    if bot_md is not None and float(bot_md) > hi + 1e-6:
                        md_issues.append(f"bottom_md ({bot_md}) > trajectory max MD ({hi})")

            ci, cj, ck1, ck2 = c.get("i"), c.get("j"), c.get("k1"), c.get("k2")
            if any(v is not None for v in (ci, cj, ck1, ck2)):
                has_ijk = True
                if ck1 is not None and ck2 is not None and int(ck1) > int(ck2):
                    ijk_issues.append(f"k1 ({ck1}) > k2 ({ck2})")
                for label, val, limit in (("i", ci, nx), ("j", cj, ny), ("k1", ck1, nz), ("k2", ck2, nz)):
                    if val is None:
                        continue
                    ival = int(val)
                    if ival < 1:
                        ijk_issues.append(f"{label}={ival} < 1")
                    elif limit is not None and ival > int(limit):
                        ijk_issues.append(f"{label}={ival} > {int(limit)}")

            diam = c.get("diameter")
            if diam is not None and isinstance(diam, (int, float)) and not isinstance(diam, bool):
                has_diam = True
                if float(diam) <= 0.0:
                    diam_issues.append(f"diameter={diam} <= 0")

        if has_md:
            if md_issues:
                _add("completions", "completion_md_bounds", name, "fail", "; ".join(md_issues[:4]))
            else:
                _add("completions", "completion_md_bounds", name, "pass", f"{len(comps)} completion(s) within MD bounds")
        if has_ijk:
            if ijk_issues:
                _add("completions", "completion_ijk_bounds", name, "fail", "; ".join(ijk_issues[:4]))
            else:
                grid_note = f" within {nx}x{ny}x{nz}" if (nx and ny and nz) else ""
                _add("completions", "completion_ijk_bounds", name, "pass", f"{len(comps)} completion(s) valid IJK{grid_note}")
        if has_diam:
            if diam_issues:
                _add("completions", "completion_diameter_positive", name, "fail", "; ".join(diam_issues[:4]))
            else:
                _add("completions", "completion_diameter_positive", name, "pass", f"all completion diameter(s) > 0")

    # 3. Event well-reference, control consistency, and date/mode uniqueness
    unknown_ev_wells = sorted({e["well_name"] for e in (tables.get("well_events") or []) if e["well_name"] not in well_type_by_name})
    if unknown_ev_wells:
        _add(
            "events",
            "event_well_reference",
            None,
            "fail",
            f"events reference unknown well(s): {', '.join(unknown_ev_wells[:5])}",
        )

    rate_keys = ("oil_rate", "water_rate", "gas_rate", "liquid_rate", "bhp", "thp")
    for w in wells:
        name = w["well_name"]
        evs = ev_by_well.get(name) or []
        if not evs:
            continue
        wtype = well_type_by_name[name]
        fail_reasons: list[str] = []
        warn_reasons: list[str] = []
        seen_dm: set[tuple[str, str]] = set()
        dup_dm: list[str] = []
        for e in evs:
            for rk in rate_keys:
                rv = e.get(rk)
                if rv is not None and isinstance(rv, (int, float)) and not isinstance(rv, bool) and float(rv) < 0:
                    fail_reasons.append(f"negative {rk}={rv}")
            ctrl = str(e.get("control") or "").upper()
            st = str(e.get("status") or "").upper()
            if wtype == "INJECTOR" and ctrl in ("ORAT", "LRAT"):
                fail_reasons.append(f"producer control '{ctrl}' on INJECTOR")
            elif wtype == "PRODUCER" and ctrl == "RATE":
                warn_reasons.append("injection control 'RATE' on PRODUCER")
            elif st == "OPEN" and not ctrl:
                warn_reasons.append("OPEN event missing control mode")
            edate = str(e.get("event_date") or "").strip()
            emode = str(e.get("mode") or "").upper()
            if edate:
                key = (edate, emode)
                if key in seen_dm:
                    dup_dm.append(f"{edate} ({emode or 'unspecified'})")
                else:
                    seen_dm.add(key)
        if fail_reasons:
            _add("events", "event_control_consistency", name, "fail", "; ".join(fail_reasons[:4]))
        elif warn_reasons:
            _add("events", "event_control_consistency", name, "warn", "; ".join(warn_reasons[:4]))
        else:
            _add("events", "event_control_consistency", name, "pass", f"{len(evs)} event(s) consistent with {wtype}")
        if dup_dm:
            _add("events", "event_date_uniqueness", name, "warn", f"duplicate (date, mode) event(s): {', '.join(dup_dm[:4])}")
        elif seen_dm:
            _add("events", "event_date_uniqueness", name, "pass", f"{len(seen_dm)} unique (date, mode) event(s)")

    counts = {
        "pass": sum(1 for c in checks if c["status"] == "pass"),
        "warn": sum(1 for c in checks if c["status"] == "warn"),
        "fail": sum(1 for c in checks if c["status"] == "fail"),
    }
    return {
        "status": "available",
        "reason": None,
        "counts": counts,
        "checks": checks,
    }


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
    well_checks = evaluate_well_checks(tables, geo_revision)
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
    if well_checks["counts"]["fail"] > 0:
        scope_gaps.append("well_consistency_check_failures")

    return {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "revision": revision,
        "stored_source_fingerprint": _fingerprint(revision, tables),
        "tables": tables,
        "well_summaries": summaries,
        "well_checks": well_checks,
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
