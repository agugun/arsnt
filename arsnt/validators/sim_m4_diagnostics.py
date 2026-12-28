"""Read-only deterministic M4 diagnostics for operational controls and history alignment (#612 / #442).

Pure Python stdlib (no optional numpy/pandas/opm required).
Separates operational shortfall (informational) from hard errors, and distinguishes
imposed historical rate controls from independent historical observations.
"""
from __future__ import annotations

import math
from typing import Any

# Maps well_events.control (upper-case) to (well_events column, simulated summary vector prefix)
_CONTROL_SPECS: dict[str, tuple[str, str]] = {
    "ORAT": ("oil_rate", "WOPR"),
    "WRAT": ("water_rate", "WWPR"),
    "GRAT": ("gas_rate", "WGPR"),
    "BHP": ("bhp", "WBHP"),
    "THP": ("thp", "WTHP"),
    "RATE": ("oil_rate", "WOPR"),
    "RESV": ("oil_rate", "WOPR"),
}

# Maps historical summary prefix (*H) -> (simulated prefix, role)
# role distinguishes imposed historical controls from independent observations (#102).
_HISTORY_PAIR_SPECS: dict[str, tuple[str, str]] = {
    "FOPRH": ("FOPR", "imposed_control_or_rate"),
    "FWPRH": ("FWPR", "imposed_control_or_rate"),
    "FGPRH": ("FGPR", "imposed_control_or_rate"),
    "FOPTH": ("FOPT", "cumulative_rate"),
    "FWPTH": ("FWPT", "cumulative_rate"),
    "FGPTH": ("FGPT", "cumulative_rate"),
    "FWCTH": ("FWCT", "independent_observation"),
    "FGORH": ("FGOR", "independent_observation"),
    "WOPRH": ("WOPR", "imposed_control_or_rate"),
    "WWPRH": ("WWPR", "imposed_control_or_rate"),
    "WGPRH": ("WGPR", "imposed_control_or_rate"),
    "WOPTH": ("WOPT", "cumulative_rate"),
    "WWPTH": ("WWPT", "cumulative_rate"),
    "WGPTH": ("WGPT", "cumulative_rate"),
    "WWCTH": ("WWCT", "independent_observation"),
    "WGORH": ("WGOR", "independent_observation"),
    "WBHPH": ("WBHP", "independent_observation"),
    "WTHPH": ("WTHP", "independent_observation"),
}


def _finite_list(raw: Any) -> list[float]:
    if not isinstance(raw, list):
        return []
    out: list[float] = []
    for v in raw:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fv = float(v)
            if math.isfinite(fv):
                out.append(fv)
    return out


def _series_map(series: dict[str, dict], vector: str) -> dict[float, float] | None:
    s = series.get(vector)
    if not isinstance(s, dict):
        return None
    ts = s.get("time_days") or []
    vs = s.get("values") or []
    if not ts or len(ts) != len(vs):
        return None
    out: dict[float, float] = {}
    for t, v in zip(ts, vs):
        if isinstance(t, (int, float)) and isinstance(v, (int, float)) and not isinstance(t, bool) and not isinstance(v, bool):
            ft, fv = float(t), float(v)
            if math.isfinite(ft) and math.isfinite(fv):
                out[ft] = fv
    return out or None


def evaluate_operational_controls(
    well_events: list[dict],
    series: dict[str, dict],
    *,
    shortfall_tolerance: float = 0.05,
) -> dict:
    """Compare scheduled well_events targets against actual simulated summary responses.

    Per Studio #102: target shortfall alone is informational (``shortfall_info``), never an error.
    Missing simulated vectors are marked ``not_tested`` (never silently ``met``).
    """
    if not well_events:
        return {
            "status": "not_available",
            "reason": "no scheduled well_events recorded for deck well model",
            "shortfall_tolerance": float(shortfall_tolerance),
            "counts": {"met": 0, "shortfall_info": 0, "bhp_limit_reached": 0, "not_tested": 0},
            "wells": [],
        }

    # Keep the latest scheduled event per well_name (deterministic order)
    latest_by_well: dict[str, dict] = {}
    for ev in well_events:
        if not isinstance(ev, dict):
            continue
        wname = str(ev.get("well_name") or "").strip()
        if not wname:
            continue
        prev = latest_by_well.get(wname)
        if prev is None or str(ev.get("event_date") or "") >= str(prev.get("event_date") or ""):
            latest_by_well[wname] = ev

    rows: list[dict] = []
    for wname in sorted(latest_by_well):
        ev = latest_by_well[wname]
        ctrl = str(ev.get("control") or "").strip().upper()
        spec = _CONTROL_SPECS.get(ctrl)
        if spec is None:
            rows.append({
                "well_name": wname,
                "control": ctrl or None,
                "target_vector": None,
                "scheduled_target": None,
                "achieved_peak": None,
                "achieved_last": None,
                "shortfall_pct": None,
                "bhp_limit": ev.get("bhp"),
                "min_bhp": None,
                "status": "not_tested",
                "detail": f"unsupported or empty control mode {ctrl!r}",
            })
            continue

        col, prefix = spec
        raw_target = ev.get(col)
        target = float(raw_target) if isinstance(raw_target, (int, float)) and not isinstance(raw_target, bool) and math.isfinite(float(raw_target)) else None
        vec_name = f"{prefix}:{wname}"
        vals = _finite_list((series.get(vec_name) or {}).get("values"))
        bhp_vals = _finite_list((series.get(f"WBHP:{wname}") or {}).get("values"))
        min_bhp = min(bhp_vals) if bhp_vals else None
        raw_bhp = ev.get("bhp")
        bhp_limit = float(raw_bhp) if isinstance(raw_bhp, (int, float)) and not isinstance(raw_bhp, bool) and math.isfinite(float(raw_bhp)) else None

        if target is None or target <= 0.0:
            rows.append({
                "well_name": wname,
                "control": ctrl,
                "target_vector": vec_name,
                "scheduled_target": target,
                "achieved_peak": max(vals) if vals else None,
                "achieved_last": vals[-1] if vals else None,
                "shortfall_pct": None,
                "bhp_limit": bhp_limit,
                "min_bhp": min_bhp,
                "status": "not_tested",
                "detail": f"no positive scheduled {col} target on well_events",
            })
            continue

        if not vals:
            rows.append({
                "well_name": wname,
                "control": ctrl,
                "target_vector": vec_name,
                "scheduled_target": target,
                "achieved_peak": None,
                "achieved_last": None,
                "shortfall_pct": None,
                "bhp_limit": bhp_limit,
                "min_bhp": min_bhp,
                "status": "not_tested",
                "detail": f"simulated summary vector {vec_name} not present",
            })
            continue

        peak = max(vals)
        last = vals[-1]
        shortfall = max(0.0, (target - peak) / target)
        shortfall_pct = shortfall * 100.0

        hit_bhp = (
            ctrl != "BHP"
            and bhp_limit is not None
            and min_bhp is not None
            and min_bhp <= bhp_limit * 1.02
        )

        if shortfall <= float(shortfall_tolerance):
            status = "met"
            detail = f"peak {vec_name}={peak:g} met scheduled {ctrl} target {target:g}"
        elif hit_bhp:
            status = "bhp_limit_reached"
            detail = f"peak {vec_name}={peak:g} below target {target:g} ({shortfall_pct:.2g}% shortfall) while WBHP reached limit {bhp_limit:g}; informational"
        else:
            status = "shortfall_info"
            detail = f"peak {vec_name}={peak:g} below target {target:g} ({shortfall_pct:.2g}% shortfall); target shortfall alone is not an error"

        rows.append({
            "well_name": wname,
            "control": ctrl,
            "target_vector": vec_name,
            "scheduled_target": target,
            "achieved_peak": peak,
            "achieved_last": last,
            "shortfall_pct": shortfall_pct,
            "bhp_limit": bhp_limit,
            "min_bhp": min_bhp,
            "status": status,
            "detail": detail,
        })

    counts = {
        "met": sum(1 for r in rows if r["status"] == "met"),
        "shortfall_info": sum(1 for r in rows if r["status"] == "shortfall_info"),
        "bhp_limit_reached": sum(1 for r in rows if r["status"] == "bhp_limit_reached"),
        "not_tested": sum(1 for r in rows if r["status"] == "not_tested"),
    }
    tested = len(rows) - counts["not_tested"]
    if tested == 0:
        status = "not_available"
        reason = "no well had both a positive scheduled target and matching simulated summary vector"
    elif counts["not_tested"] > 0:
        status = "partial"
        reason = f"{counts['not_tested']} well(s) not tested due to missing targets or summary vectors"
    else:
        status = "available"
        reason = None

    return {
        "status": status,
        "reason": reason,
        "shortfall_tolerance": float(shortfall_tolerance),
        "counts": counts,
        "wells": rows,
    }


def evaluate_history_alignment(series: dict[str, dict]) -> dict:
    """Compare stored historical summary vectors (*H) against simulated counterparts on exact timestamps.

    No interpolation. Computes n_points, coverage_pct, RMSE, MAE, and bias (sim - obs), and
    explicitly labels whether each pair represents an imposed control or an independent observation.
    """
    if not series:
        return {
            "status": "not_available",
            "reason": "no stored summary vectors",
            "counts": {"pairs": 0, "independent_observations": 0, "imposed_controls": 0},
            "pairs": [],
        }

    pairs: list[dict] = []
    for hist_vec in sorted(series):
        prefix, sep, entity = hist_vec.partition(":")
        spec = _HISTORY_PAIR_SPECS.get(prefix.upper())
        if spec is None:
            continue
        sim_prefix, role = spec
        sim_vec = f"{sim_prefix}:{entity}" if sep else sim_prefix
        if sim_vec not in series:
            continue

        h_map = _series_map(series, hist_vec)
        s_map = _series_map(series, sim_vec)
        if not h_map or not s_map:
            continue

        common = sorted(set(h_map) & set(s_map))
        if not common:
            continue

        diffs = [s_map[t] - h_map[t] for t in common]
        n = len(diffs)
        rmse = math.sqrt(sum(d * d for d in diffs) / n)
        mae = sum(abs(d) for d in diffs) / n
        bias = sum(diffs) / n
        coverage_pct = (n / len(h_map)) * 100.0

        pairs.append({
            "observed_vector": hist_vec,
            "simulated_vector": sim_vec,
            "entity": entity if sep else "FIELD",
            "role": role,
            "n_points": n,
            "observed_points": len(h_map),
            "coverage_pct": coverage_pct,
            "rmse": rmse,
            "mae": mae,
            "bias": bias,
        })

    if not pairs:
        return {
            "status": "not_available",
            "reason": "no matched historical (*H) and simulated summary vector pairs found",
            "counts": {"pairs": 0, "independent_observations": 0, "imposed_controls": 0},
            "pairs": [],
        }

    return {
        "status": "available",
        "reason": None,
        "counts": {
            "pairs": len(pairs),
            "independent_observations": sum(1 for p in pairs if p["role"] == "independent_observation"),
            "imposed_controls": sum(1 for p in pairs if p["role"] == "imposed_control_or_rate"),
        },
        "pairs": pairs,
    }
