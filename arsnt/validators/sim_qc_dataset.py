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
        "pct": raw.get("pct"),
        "sim_s": raw.get("sim_s"),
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

    total_steps = _last_int(r"^\s*Total\s+time\s+steps\s*:\s*(\d+)")
    nl_iters = _last_int(r"^\s*(?:Total\s+)?nonlinear\s+iterations\s*:\s*(\d+)")
    lin_iters = _last_int(r"^\s*(?:Total\s+)?linear\s+iterations\s*:\s*(\d+)")
    failed_steps = _last_int(r"^\s*(?:Number\s+of\s+)?failed\s+time\s+steps\s*:\s*(\d+)")
    solver_s = _last_float(r"^\s*(?:Solver|Linear\s+solve)\s+time\s*:\s*([\d.]+)\s*s")

    cut_re = re.compile(r"chopping\s+time\s+step|reducing\s+time\s+step|time\s+step\s+failed", re.IGNORECASE)
    warn_re = re.compile(r"convergence\s+fail|material\s+balance|linear\s+solver\s+failed", re.IGNORECASE)
    cuts = 0
    warnings: list[str] = []
    for ln in text.splitlines():
        if cut_re.search(ln):
            cuts += 1
        if warn_re.search(ln) and len(warnings) < 20:
            warnings.append(ln.strip())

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
) -> dict:
    """Assemble the deterministic arsnt.sim_qc_dataset v1 payload."""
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

    scope_gaps = []
    if not results:
        scope_gaps.append("no_summary_results")
    if log_diagnostics.get("status") != "available":
        scope_gaps.append("log_file_unavailable")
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
            "qc_evaluated": False,
            "human_review_required": True,
        },
    }
