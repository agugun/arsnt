"""Read-only, versioned simulation run QA/QC dataset builder (arsnt.sim_qc_dataset v1, #518 / #442).

Separates simulation execution status from engineering QC, indexes stored summary vectors
deterministically, parses existing Flow log progress when present, and lists output artifacts
lazily without loading 3D grid/restart arrays into memory.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from pathlib import Path

from ..sim import runner as sim_runner

SCHEMA_NAME = "arsnt.sim_qc_dataset"
SCHEMA_VERSION = 1


def _finite(val) -> float:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"non-finite numeric value in stored simulation results: {val!r}")
    return f


def _classify_vector(vector: str) -> tuple[str, str, str | None]:
    if ":" in vector:
        qty, entity = vector.split(":", 1)
    else:
        qty, entity = vector, None
    prefix = qty[:1].upper()
    if prefix == "F" and entity is None:
        scope = "field"
    elif prefix == "W":
        scope = "well"
    elif prefix == "G":
        scope = "group"
    else:
        scope = "other"
    return scope, qty, entity


def _capture(con: sqlite3.Connection, run_id: int) -> tuple[dict, dict, list[tuple[str, float, float]]]:
    run_row = con.execute(
        """SELECT id, deck_id, status, engine, out_dir, pid, returncode,
                  log_path, smspec_path, note, started_at, finished_at, created_at
             FROM runs WHERE id = ?""",
        (run_id,),
    ).fetchone()
    if run_row is None:
        raise LookupError(f"simulation run {run_id} not found")
    run = dict(run_row)

    deck_row = con.execute(
        """SELECT id, name, status, origin, fluid_version_id, geo_version_id,
                  well_version_id, res_version_id, deck_file_id, created_at
             FROM decks WHERE id = ?""",
        (run["deck_id"],),
    ).fetchone()
    if deck_row is None:
        raise LookupError(f"deck {run['deck_id']} referenced by run {run_id} not found")
    deck = dict(deck_row)

    res_rows = con.execute(
        """SELECT vector, time_days, value
             FROM results
            WHERE run_id = ?
            ORDER BY vector, time_days""",
        (run_id,),
    ).fetchall()
    results = [(str(r["vector"]), _finite(r["time_days"]), _finite(r["value"])) for r in res_rows]
    return run, deck, results


def _capture_well_events(con: sqlite3.Connection, well_version_id: int | None) -> list[dict]:
    """Read scheduled well_events for a deck's well_version_id strictly read-only."""
    if not isinstance(well_version_id, int) or well_version_id < 1:
        return []
    rows = con.execute(
        """SELECT well_name, event_date, mode, status, control,
                  oil_rate, water_rate, gas_rate, bhp, thp
             FROM well_events
            WHERE version_id = ?
            ORDER BY well_name, event_date""",
        (well_version_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def inspect_log(log_path: str | None) -> dict:
    """Read-only Flow log inspection via existing sim.runner.progress (no wall-clock fields)."""
    if not log_path or not str(log_path).strip():
        return {"status": "not_available", "reason": "no log_path recorded on run", "errors": []}
    p = Path(log_path)
    if not p.is_file():
        return {"status": "not_available", "reason": f"log file not found at {log_path}", "errors": []}
    raw = sim_runner.progress(p)
    return {
        "status": "available",
        "state": raw.get("state"),
        "report_step": raw.get("report_step"),
        "report_steps": raw.get("report_steps"),
        "date": raw.get("date"),
        "total_days": raw.get("total_days"),
        "day": raw.get("day"),
        "pct": raw.get("percent"),
        "sim_s": raw.get("simulation_seconds"),
        "errors": list(raw.get("errors") or []),
    }


def inspect_output_artifacts(out_dir: str | None) -> dict:
    """Lazy inventory of simulator output files in out_dir (sizes only; never loads 3D arrays)."""
    if not out_dir or not str(out_dir).strip():
        return {"status": "not_available", "reason": "no out_dir recorded on run", "files": []}
    d = Path(out_dir)
    if not d.is_dir():
        return {"status": "not_available", "reason": f"out_dir not found at {out_dir}", "files": []}
    files = []
    for entry in sorted(d.iterdir(), key=lambda x: x.name):
        if entry.is_file() and entry.suffix.upper() in sim_runner.OUTPUTS:
            files.append({
                "name": entry.name,
                "ext": entry.suffix.upper(),
                "size_bytes": entry.stat().st_size,
            })
    return {"status": "available", "files": files}


def inspect_numerical_diagnostics(log_path: str | None) -> dict:
    """Read-only OPM Flow numerical convergence & timestep-cut parser (bounded memory)."""
    import re

    empty = {
        "status": "not_available",
        "reason": None,
        "total_time_steps": None,
        "nonlinear_iterations": None,
        "linear_iterations": None,
        "failed_time_steps": None,
        "timestep_cuts": 0,
        "solver_time_s": None,
        "cnv_max": None,
        "mb_max": None,
        "step_series": [],
        "convergence_warnings": [],
    }
    if not log_path or not str(log_path).strip():
        return {**empty, "reason": "no log_path recorded on run"}
    p = Path(log_path)
    if not p.is_file():
        return {**empty, "reason": f"log file not found at {log_path}"}

    text = p.read_text(encoding="utf-8", errors="replace")

    def _last_int(pattern: str) -> int | None:
        m = re.findall(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        return int(m[-1]) if m else None

    def _last_float(pattern: str) -> float | None:
        m = re.findall(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        return float(m[-1]) if m else None

    # OPM Flow's closing summary: "Number of timesteps:", "Overall Newton Iterations:", "Overall Linear Iterations:"
    # (#825); the other wordings are kept for logs read before
    total_steps = _last_int(r"^\s*(?:Total\s+time\s+steps|Number\s+of\s+timesteps)\s*:\s*(\d+)")
    nl_iters = _last_int(r"^\s*(?:(?:Total\s+)?nonlinear|Overall\s+Newton)\s+iterations\s*:\s*(\d+)")
    lin_iters = _last_int(r"^\s*(?:Total\s+|Overall\s+)?linear\s+iterations\s*:\s*(\d+)")
    failed_steps = _last_int(r"^\s*(?:Number\s+of\s+)?failed\s+time\s+steps\s*:\s*(\d+)")
    solver_s = _last_float(r"^\s*(?:Solver|Linear\s+solve)\s+time\s*:\s*([\d.]+)\s*s")

    # Flow's own: "Timestep chopped to 0.33 days"
    cut_re = re.compile(r"time\s*step\s+chopped|chopping\s+time\s+step|reducing\s+time\s+step|time\s+step\s+failed", re.IGNORECASE)
    warn_re = re.compile(r"convergence\s+fail|material\s+balance|linear\s+solver\s+failed", re.IGNORECASE)
    step_re = re.compile(r"Report\s+step\s+(\d+)\s*/\s*\d+\s+at\s+day\s+([\d.]+)", re.IGNORECASE)
    cnv_re = re.compile(r"\bCNV\s*[:=]\s*([\d.eE+-]+)", re.IGNORECASE)
    mb_re = re.compile(r"\bMB\s*[:=]\s*([\d.eE+-]+)", re.IGNORECASE)

    cuts = 0
    warnings: list[str] = []
    step_series: list[dict] = []
    prev_day = 0.0
    cnv_max: float | None = None
    mb_max: float | None = None

    for ln in text.splitlines():
        if cut_re.search(ln):
            cuts += 1
        if warn_re.search(ln) and len(warnings) < 20:
            warnings.append(ln.strip())
        sm = step_re.search(ln)
        if sm and len(step_series) < 2000:
            step_num = int(sm.group(1))
            day = float(sm.group(2))
            if math.isfinite(day):
                dt = max(0.0, day - prev_day)
                step_series.append({"step": step_num, "day": day, "dt_days": dt})
                prev_day = day
        cm = cnv_re.search(ln)
        if cm:
            try:
                val = abs(float(cm.group(1)))
                if math.isfinite(val):
                    cnv_max = val if cnv_max is None else max(cnv_max, val)
            except ValueError:
                pass
        mm = mb_re.search(ln)
        if mm:
            try:
                val = abs(float(mm.group(1)))
                if math.isfinite(val):
                    mb_max = val if mb_max is None else max(mb_max, val)
            except ValueError:
                pass

    has_metrics = any(v is not None for v in (total_steps, nl_iters, lin_iters, failed_steps, solver_s))
    status = "available" if has_metrics else "partial"
    reason = None if has_metrics else "log file contains no OPM Flow numerical summary lines"
    return {
        "status": status,
        "reason": reason,
        "total_time_steps": total_steps,
        "nonlinear_iterations": nl_iters,
        "linear_iterations": lin_iters,
        "failed_time_steps": failed_steps,
        "timestep_cuts": cuts,
        "solver_time_s": solver_s,
        "cnv_max": cnv_max,
        "mb_max": mb_max,
        "step_series": step_series,
        "convergence_warnings": warnings,
    }


_CUMULATIVE_VECTORS = frozenset({"FOPT", "FGPT", "FWPT", "FWIT", "FGIT"})
_WELL_CUMULATIVE_PREFIXES = frozenset({"WOPT", "WGPT", "WWPT", "WWIT", "WGIT"})
_NON_NEGATIVE_VECTORS = frozenset({
    "FOPR", "FGPR", "FWPR", "FWIR", "FGIR",
    "FOPT", "FGPT", "FWPT", "FWIT", "FGIT",
})
_WELL_NON_NEGATIVE_PREFIXES = frozenset({
    "WOPR", "WGPR", "WWPR", "WWIR", "WGIR",
    "WOPT", "WGPT", "WWPT", "WWIT", "WGIT",
})


def evaluate_summary_checks(series: dict[str, dict]) -> dict:
    """Evaluate deterministic, read-only physical/numerical checks on stored summary vectors."""
    if not series:
        return {
            "status": "not_available",
            "reason": "no stored summary vectors",
            "counts": {"pass": 0, "warn": 0, "fail": 0},
            "checks": [],
        }

    checks: list[dict] = []

    def _add(vector: str, check: str, status: str, detail: str) -> None:
        checks.append({
            "vector": vector,
            "check": check,
            "status": status,
            "detail": detail,
        })

    for vec in sorted(series):
        raw_vals = (series.get(vec) or {}).get("values") or []
        vals = [float(v) for v in raw_vals if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))]
        if not vals:
            continue

        prefix, sep, _entity = vec.partition(":")
        is_well = bool(sep)

        if vec in _CUMULATIVE_VECTORS or (is_well and prefix in _WELL_CUMULATIVE_PREFIXES):
            drops = sum(1 for i in range(1, len(vals)) if vals[i] < vals[i - 1] - 1e-9)
            if drops > 0:
                _add(vec, "cumulative_monotonic", "fail", f"{drops} step(s) decreased in cumulative vector {vec}")
            else:
                _add(vec, "cumulative_monotonic", "pass", f"{len(vals)} point(s) non-decreasing")

        if vec in _NON_NEGATIVE_VECTORS or (is_well and prefix in _WELL_NON_NEGATIVE_PREFIXES):
            vmin = min(vals)
            if vmin < -1e-9:
                _add(vec, "non_negative_volumes_and_rates", "fail", f"minimum value {vmin:g} < 0")
            else:
                _add(vec, "non_negative_volumes_and_rates", "pass", f"all {len(vals)} point(s) >= 0 (min={vmin:g})")

        if vec == "FPR" or (is_well and prefix == "WBHP"):
            vmin = min(vals)
            if vmin < 0.0:
                _add(vec, "pressure_non_negative", "fail", f"minimum pressure {vmin:g} < 0")
            else:
                _add(vec, "pressure_non_negative", "pass", f"all {len(vals)} point(s) >= 0 (min={vmin:g})")

        if vec == "FWCT" or (is_well and prefix == "WWCT"):
            vmin, vmax = min(vals), max(vals)
            if vmin < -1e-6 or vmax > 1.0 + 1e-6:
                _add(vec, "water_cut_bounds", "fail", f"range [{vmin:g}, {vmax:g}] outside [0, 1]")
            else:
                _add(vec, "water_cut_bounds", "pass", f"all {len(vals)} point(s) within [0, 1]")

    if not checks:
        return {
            "status": "not_available",
            "reason": "no recognized field or pressure summary vectors for consistency checks",
            "counts": {"pass": 0, "warn": 0, "fail": 0},
            "checks": [],
        }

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


DEFAULT_MATERIAL_BALANCE_TOLERANCE = 1e-3  # 0.1% relative residual vs scale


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
        ft, fv = float(t), float(v)
        if math.isfinite(ft) and math.isfinite(fv):
            out[ft] = fv
    return out or None


def evaluate_material_balance(
    series: dict[str, dict],
    *,
    relative_tolerance: float = DEFAULT_MATERIAL_BALANCE_TOLERANCE,
) -> dict:
    """Independently reconcile oil, water, and gas inventories against cumulative production/injection/influx.

    Uses exact aligned timestamps (no interpolation). Missing vectors or <2 aligned steps are marked
    ``not_tested`` (never silently ``pass``).
    """
    if not isinstance(relative_tolerance, (int, float)) or isinstance(relative_tolerance, bool) or not math.isfinite(float(relative_tolerance)) or float(relative_tolerance) <= 0.0:
        raise ValueError("relative_tolerance must be a finite positive number")
    tol = float(relative_tolerance)

    specs = (
        (
            "oil",
            "FOIP",
            "FOPT",
            "FOIT",
            None,
            "Reconciles ΔFOIP = FOIP(t0) - FOIP(t) against ΔFOPT - ΔFOIT; FOIP represents total surface-equivalent oil (free + vaporized oil where enabled).",
        ),
        (
            "water",
            "FWIP",
            "FWPT",
            "FWIT",
            "FAQT",
            "Reconciles ΔFWIP = FWIP(t0) - FWIP(t) against ΔFWPT - ΔFWIT - ΔFAQT (aquifer influx FAQT included when stored).",
        ),
        (
            "gas",
            "FGIP",
            "FGPT",
            "FGIT",
            None,
            "Reconciles ΔFGIP = FGIP(t0) - FGIP(t) against ΔFGPT - ΔFGIT; FGIP represents total surface-equivalent gas (free + dissolved gas where enabled).",
        ),
    )

    phases: list[dict] = []
    for phase, ip_vec, prod_vec, inj_vec, influx_vec, assumptions in specs:
        ip_map = _series_map(series, ip_vec)
        prod_map = _series_map(series, prod_vec)
        inj_map = _series_map(series, inj_vec) if inj_vec else None
        influx_map = _series_map(series, influx_vec) if influx_vec else None

        missing = []
        if ip_map is None:
            missing.append(ip_vec)
        if prod_map is None:
            missing.append(prod_vec)

        if missing:
            phases.append({
                "phase": phase,
                "status": "not_tested",
                "reason": f"missing required summary vector(s): {', '.join(missing)}",
                "inventory_vector": ip_vec,
                "production_vector": prod_vec,
                "injection_vector": inj_vec if inj_map is not None else None,
                "influx_vector": influx_vec if influx_map is not None else None,
                "point_count": 0,
                "initial_in_place": None,
                "final_in_place": None,
                "net_produced": None,
                "cumulative_injected": None,
                "cumulative_influx": None,
                "max_abs_residual": None,
                "max_rel_residual": None,
                "worst_time_days": None,
                "series": {"time_days": [], "abs_residual": [], "rel_residual": []},
                "assumptions": assumptions,
            })
            continue

        common = set(ip_map) & set(prod_map)
        if inj_map is not None:
            common &= set(inj_map)
        if influx_map is not None:
            common &= set(influx_map)
        times = sorted(common)
        if len(times) < 2:
            phases.append({
                "phase": phase,
                "status": "not_tested",
                "reason": f"fewer than 2 exact aligned timestamps across {ip_vec}/{prod_vec}",
                "inventory_vector": ip_vec,
                "production_vector": prod_vec,
                "injection_vector": inj_vec if inj_map is not None else None,
                "influx_vector": influx_vec if influx_map is not None else None,
                "point_count": len(times),
                "initial_in_place": ip_map[times[0]] if times else None,
                "final_in_place": ip_map[times[-1]] if times else None,
                "net_produced": None,
                "cumulative_injected": None,
                "cumulative_influx": None,
                "max_abs_residual": None,
                "max_rel_residual": None,
                "worst_time_days": None,
                "series": {"time_days": [], "abs_residual": [], "rel_residual": []},
                "assumptions": assumptions,
            })
            continue

        t0, t_end = times[0], times[-1]
        ip0 = ip_map[t0]
        ip_end = ip_map[t_end]
        p0 = prod_map[t0]
        i0 = inj_map[t0] if inj_map is not None else 0.0
        q0 = influx_map[t0] if influx_map is not None else 0.0

        net_prod_end = prod_map[t_end] - p0
        cum_inj_end = (inj_map[t_end] - i0) if inj_map is not None else 0.0
        cum_influx_end = (influx_map[t_end] - q0) if influx_map is not None else 0.0
        scale = max(abs(ip0), abs(net_prod_end), abs(cum_inj_end), abs(cum_influx_end), 1e-12)

        abs_res_list: list[float] = []
        rel_res_list: list[float] = []
        max_abs = 0.0
        max_rel = 0.0
        worst_t = t0

        for t in times:
            delta_ip = ip0 - ip_map[t]
            dp = prod_map[t] - p0
            di = (inj_map[t] - i0) if inj_map is not None else 0.0
            dq = (influx_map[t] - q0) if influx_map is not None else 0.0
            net_out = dp - di - dq
            res = delta_ip - net_out
            abs_r = abs(res)
            rel_r = abs_r / scale
            abs_res_list.append(abs_r)
            rel_res_list.append(rel_r)
            if rel_r > max_rel or (rel_r == max_rel and abs_r > max_abs):
                max_rel = rel_r
                max_abs = abs_r
                worst_t = t

        phase_status = "pass" if max_rel <= tol else "fail"
        phases.append({
            "phase": phase,
            "status": phase_status,
            "reason": None if phase_status == "pass" else f"max relative residual {max_rel * 100.0:.4g}% exceeds tolerance {tol * 100.0:.4g}% at day {worst_t:g}",
            "inventory_vector": ip_vec,
            "production_vector": prod_vec,
            "injection_vector": inj_vec if inj_map is not None else None,
            "influx_vector": influx_vec if influx_map is not None else None,
            "point_count": len(times),
            "initial_in_place": ip0,
            "final_in_place": ip_end,
            "net_produced": net_prod_end,
            "cumulative_injected": cum_inj_end,
            "cumulative_influx": cum_influx_end,
            "max_abs_residual": max_abs,
            "max_rel_residual": max_rel,
            "worst_time_days": worst_t,
            "series": {
                "time_days": times,
                "abs_residual": abs_res_list,
                "rel_residual": rel_res_list,
            },
            "assumptions": assumptions,
        })

    counts = {
        "pass": sum(1 for p in phases if p["status"] == "pass"),
        "fail": sum(1 for p in phases if p["status"] == "fail"),
        "not_tested": sum(1 for p in phases if p["status"] == "not_tested"),
    }
    tested = counts["pass"] + counts["fail"]
    if tested == 0:
        status = "not_available"
        reason = "no phase had both stored inventory (FOIP/FWIP/FGIP) and cumulative production vectors"
    elif tested < len(phases):
        status = "partial"
        reason = f"{counts['not_tested']} phase(s) not tested due to missing summary vectors"
    else:
        status = "available"
        reason = None

    return {
        "status": status,
        "reason": reason,
        "relative_tolerance": tol,
        "normalization": "max(|initial_in_place|, |net_produced|, |cumulative_injected|, |cumulative_influx|)",
        "counts": counts,
        "phases": phases,
    }


def _fingerprint(run: dict, deck: dict, results: list[tuple[str, float, float]]) -> str:
    payload = {"run": run, "deck": deck, "results": results}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def build(
    run: dict,
    deck: dict,
    results: list[tuple[str, float, float]],
    log_diagnostics: dict,
    output_artifacts: dict,
    numerical_diagnostics: dict | None = None,
    well_events: list[dict] | None = None,
) -> dict:
    """Assemble the deterministic arsnt.sim_qc_dataset v1 payload."""
    from .sim_m4_diagnostics import evaluate_history_alignment, evaluate_operational_controls

    if numerical_diagnostics is None:
        numerical_diagnostics = {
            "status": "not_available",
            "reason": "numerical diagnostics not inspected",
            "total_time_steps": None,
            "nonlinear_iterations": None,
            "linear_iterations": None,
            "failed_time_steps": None,
            "timestep_cuts": 0,
            "solver_time_s": None,
            "cnv_max": None,
            "mb_max": None,
            "step_series": [],
            "convergence_warnings": [],
        }

    grouped: dict[str, tuple[list[float], list[float]]] = {}
    for vec, t, v in results:
        ts, vs = grouped.setdefault(vec, ([], []))
        ts.append(t)
        vs.append(v)

    summary_vectors = []
    series = {}
    scope_counts = {"field": 0, "well": 0, "group": 0, "other": 0}
    for vec in sorted(grouped):
        ts, vs = grouped[vec]
        scope, qty, entity = _classify_vector(vec)
        scope_counts[scope] += 1
        summary_vectors.append({
            "vector": vec,
            "scope": scope,
            "quantity": qty,
            "entity": entity,
            "point_count": len(ts),
            "time_min_days": ts[0],
            "time_max_days": ts[-1],
            "value_min": min(vs),
            "value_max": max(vs),
            "value_last": vs[-1],
        })
        series[vec] = {"time_days": ts, "values": vs}

    summary_checks = evaluate_summary_checks(series)
    material_balance = evaluate_material_balance(series)
    operational_controls = evaluate_operational_controls(well_events or [], series)
    history_alignment = evaluate_history_alignment(series)

    scope_gaps = []
    if not results:
        scope_gaps.append("no_summary_results")
    if log_diagnostics.get("status") != "available":
        scope_gaps.append("log_file_unavailable")
    # what the log says, apart from the stored status: a run can be stored though it stopped partway (#801)
    ended = log_diagnostics.get("state") == "finished" if log_diagnostics.get("status") == "available" else None
    if ended is False and run["status"] not in ("queued", "running"):
        scope_gaps.append("simulation_did_not_reach_its_end")
    if output_artifacts.get("status") != "available":
        scope_gaps.append("out_dir_unavailable")
    else:
        exts = {f["ext"] for f in output_artifacts.get("files") or []}
        if ".UNRST" not in exts:
            scope_gaps.append("no_3d_restart_file")
    if numerical_diagnostics.get("status") != "available":
        scope_gaps.append("numerical_convergence_not_evaluated")
    if summary_checks["counts"]["fail"] > 0:
        scope_gaps.append("summary_consistency_check_failures")
    if material_balance["status"] == "not_available":
        scope_gaps.append("material_balance_not_evaluated")
    elif material_balance["counts"]["fail"] > 0:
        scope_gaps.append("material_balance_check_failures")
    if history_alignment["status"] != "available":
        scope_gaps.append("history_alignment_not_evaluated")

    return {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "run": {
            "id": run["id"],
            "deck_id": run["deck_id"],
            "status": run["status"],
            "engine": run["engine"],
            "out_dir": run["out_dir"],
            "pid": run["pid"],
            "returncode": run["returncode"],
            "log_path": run["log_path"],
            "smspec_path": run["smspec_path"],
            "note": run["note"],
            "started_at": run["started_at"],
            "finished_at": run["finished_at"],
            "created_at": run["created_at"],
        },
        "deck": {
            "id": deck["id"],
            "name": deck["name"],
            "status": deck["status"],
            "origin": deck["origin"],
            "fluid_version_id": deck["fluid_version_id"],
            "geo_version_id": deck["geo_version_id"],
            "well_version_id": deck["well_version_id"],
            "res_version_id": deck["res_version_id"],
            "deck_file_id": deck["deck_file_id"],
            "created_at": deck["created_at"],
        },
        "stored_source_fingerprint": _fingerprint(run, deck, results),
        "summary_vectors": summary_vectors,
        "series": series,
        "summary_checks": summary_checks,
        "material_balance": material_balance,
        "operational_controls": operational_controls,
        "history_alignment": history_alignment,
        "log_diagnostics": log_diagnostics,
        "numerical_diagnostics": numerical_diagnostics,
        "output_artifacts": output_artifacts,
        "counts": {
            "vectors": len(summary_vectors),
            "field_vectors": scope_counts["field"],
            "well_vectors": scope_counts["well"],
            "group_vectors": scope_counts["group"],
            "other_vectors": scope_counts["other"],
            "total_points": len(results),
            "log_errors": len(log_diagnostics.get("errors") or []),
            "convergence_warnings": len(numerical_diagnostics.get("convergence_warnings") or []),
            "output_files": len(output_artifacts.get("files") or []),
        },
        "scope_gaps": scope_gaps,
        "execution_vs_qc": {
            "execution_status": run["status"],
            "returncode": run["returncode"],
            "simulation_ended": ended,
            "qc_evaluated": False,
            "human_review_required": True,
        },
    }
