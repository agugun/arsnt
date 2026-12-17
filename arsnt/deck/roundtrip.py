"""Round-trip comparison of two OPM runs (original vs rebuilt deck), in three levels:

1. static  - INIT file: pore volume, permeability, porosity, NTG, transmissibilities, depth, regions
2. init    - the initial state, report step 0 at day 0 of both runs: pressure, saturations, Rs/Rv
3. dynamic - summary vectors over time

Levels stop at the first failure, because a static difference explains any later one. Each level has a status
(done, unavailable) and the comparison a verdict: match (every level done and the same), differs (a level differs),
incomplete (none differs, but a level couldn't be compared).

The initial states are compared only when both are the state at time zero (#393). A run whose deck asks for restarts
only in SCHEDULE may begin its restart file at step 1 (OPM Flow 2024.10 does; 2026.04 writes step 0 anyway), while a
rebuilt deck asks in SOLUTION and begins at step 0. Then both decks are run again for time zero alone, each with the
same output-only change, and those are compared; if that can't be done, the level is unavailable, with the reason.
A later common step is never compared instead: it would not show that the initial states are the same.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

from ..sim.runner import prepare

STATIC = ["PORV", "PERMX", "PERMY", "PERMZ", "PORO", "NTG", "TRANX", "TRANY", "TRANZ", "DEPTH", "DX", "DY", "DZ",
          "SATNUM", "PVTNUM", "EQLNUM", "FIPNUM", "IMBNUM"]
# plus every end-point scaling array (SWL, ISWL, KRW, ...) the INIT files contain: unset cells are -1e20 there
INIT = ["PRESSURE", "SWAT", "SGAS", "RS", "RV"]
TOL = {"static": 1e-6, "init": 1e-6, "dynamic": 1e-4}   # INIT/UNRST are single precision (eps 1.2e-7)


def _rel(a, b) -> tuple[float | None, int, int]:
    """The largest relative difference over the samples finite on both sides, where it is, and how many samples are
    invalid (NaN or infinite on either side, #400): (None, -1, n) when none is finite on both, or the shapes differ
    (n None). A NaN never hides a difference, nor counts as the same."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if a.shape != b.shape:
        return None, -1, None
    ok = np.isfinite(a) & np.isfinite(b)
    bad = int(ok.size - ok.sum())
    if not ok.any():
        return (0.0 if not ok.size else None), -1, bad
    scale = max(np.abs(a[ok]).max(initial=0.0), 1e-30)
    d = np.where(ok, np.abs(np.where(ok, a, 0.0) - np.where(ok, b, 0.0)) / scale, 0.0)
    i = int(d.argmax())
    return float(d.max()), i, bad


def _judge(k: str, a, b, tol: float, out: dict, fails: list, invalid: dict) -> tuple[float | None, int]:
    """One array or vector: recorded in out[k] (JSON-safe: no NaN or infinity); a finite difference over tol fails it,
    whatever else is invalid; invalid samples leave it unverified (invalid[k]: how many). Returns (d, i)."""
    d, i, bad = _rel(a, b)
    if bad is None:
        out[k] = {"shape": [list(np.shape(a)), list(np.shape(b))]}
        fails.append(k)
        return None, -1
    out[k] = {"max_rel_diff": d}
    if bad:
        out[k]["invalid_samples"] = bad
        invalid[k] = bad
    if d is not None and d > tol:
        fails.append(k)
    return d, i


def _settle(r: dict, invalid: dict, why: str) -> dict:
    """A level's status from what it compared: nothing compared (#397), or invalid samples and no difference (#400),
    is no evidence of a match: unavailable, with why. A difference stands, invalid samples or not."""
    if invalid:
        r["invalid"] = invalid
    if r["failed"]:
        return r
    if not r["arrays"]:
        r.update(status="unavailable", passed=None, reason=f"nothing to compare: {why}")
    elif invalid:
        named = ", ".join(f"{k} ({n})" for k, n in list(invalid.items())[:8])
        r.update(status="unavailable", passed=None,
                 reason=f"invalid samples (NaN or infinite) in {named}: those can't be shown to be the same")
    return r


def _ijk(idx, actnum_to_global, nx, ny):
    g = actnum_to_global[idx] if actnum_to_global is not None and idx < len(actnum_to_global) else idx
    return (g % nx + 1, (g // nx) % ny + 1, g // (nx * ny) + 1)


def compare_static(run_a: Path, run_b: Path, stem_a: str, stem_b: str, tol=TOL["static"]) -> dict:
    from opm.io.ecl import EclFile, EGrid
    A, B = EclFile(str(run_a / f"{stem_a}.INIT")), EclFile(str(run_b / f"{stem_b}.INIT"))
    names_a = {x[0] for x in A.arrays}
    names_b = {x[0] for x in B.arrays}
    g = EGrid(str(run_a / f"{stem_a}.EGRID"))
    nx, ny, _ = g.dimension
    act = np.flatnonzero(np.array(g.export_actnum()) > 0) if hasattr(g, "export_actnum") else None
    from .importer import ENDPOINT_KWS
    out, fails, invalid = {}, [], {}
    for k in STATIC + sorted(ENDPOINT_KWS & (names_a | names_b)):
        if k not in names_a and k not in names_b:
            continue
        if (k in names_a) != (k in names_b):
            out[k] = {"missing_in": "rebuilt" if k in names_a else "original"}
            fails.append(k)
            continue
        d, i = _judge(k, A[k], B[k], tol, out, fails, invalid)
        if d is not None and d > tol:
            a, b = np.asarray(A[k]), np.asarray(B[k])
            out[k]["first_cell"] = _ijk(i, act, nx, ny) if i >= 0 else None
            out[k]["values"] = [float(a[i]), float(b[i])] if i >= 0 and i < len(a) and i < len(b) else None
    return _settle({"level": "static", "status": "done", "passed": not fails, "failed": fails, "arrays": out},
                   invalid, "the INIT files share no static array")


def compare_static_decks(deck_a: Path, deck_b: Path, tol=TOL["static"]) -> dict:
    """Static comparison from the parsed decks (no simulator output needed): final cell properties,
    active cells, and per-cell depth and volume from OPM's processed grid."""
    from .importer import GRID_PROPS, REGION_PROPS, parse
    (_, sa), (_, sb) = parse(deck_a), parse(deck_b)
    ga, gb = sa.grid(), sb.grid()
    out, fails = {}, []
    if (ga.nx, ga.ny, ga.nz, ga.nactive) != (gb.nx, gb.ny, gb.nz, gb.nactive):
        return {"level": "static", "status": "done", "passed": False, "failed": ["GRID"],
                "arrays": {"GRID": {"original": [ga.nx, ga.ny, ga.nz, ga.nactive], "rebuilt": [gb.nx, gb.ny, gb.nz, gb.nactive]}}}
    fa, fb = sa.field_props(), sb.field_props()
    invalid = {}
    for k in GRID_PROPS + ["SWATINIT", "PORV"] + REGION_PROPS:   # PORV with every edit applied (#175)
        vals = []
        for f in (fa, fb):
            v = None
            for getter in (f.get_double_array, f.get_int_array):
                try:
                    v = np.asarray(getter(k))
                    break
                except Exception:  # noqa: BLE001
                    continue
            vals.append(v)
        if vals[0] is None and vals[1] is None:
            continue
        if (vals[0] is None) != (vals[1] is None):
            out[k] = {"missing_in": "rebuilt" if vals[1] is None else "original"}
            fails.append(k)
            continue
        _judge(k, vals[0], vals[1], tol, out, fails, invalid)
    n = ga.cartesianSize
    depth_a = np.array([ga.getCellDepth(g) for g in range(n)])
    depth_b = np.array([gb.getCellDepth(g) for g in range(n)])
    vol_a = np.array([ga.getCellVolume(g) for g in range(n)])
    vol_b = np.array([gb.getCellVolume(g) for g in range(n)])
    for k, a, b in (("CELL_DEPTH", depth_a, depth_b), ("CELL_VOLUME", vol_a, vol_b)):
        d, i = _judge(k, a, b, tol, out, fails, invalid)
        if d is not None and d > tol:
            out[k]["first_cell"] = (i % ga.nx + 1, (i // ga.nx) % ga.ny + 1, i // (ga.nx * ga.ny) + 1)
    return _settle({"level": "static", "status": "done", "passed": not fails, "failed": fails, "arrays": out},
                   invalid, "the decks share no cell property")


def _restart(path: Path):
    from opm.io.ecl import ERst
    return ERst(str(path))


def _time_zero(run: Path, stem: str) -> tuple[int | None, dict]:
    """The report step holding the state at time zero in a run's restart file (0), or None; and what the file begins
    with ({file, step, days}), for the record."""
    path = run / f"{stem}.UNRST"
    if not path.is_file():
        return None, {"file": path.name, "missing": True}
    rst = _restart(path)
    steps = list(rst.report_steps)
    if not steps:
        return None, {"file": path.name, "step": None}
    first = steps[0]
    try:
        days = float(rst["DOUBHEAD", first][0])         # the days since the start, of that report step
    except Exception:  # noqa: BLE001
        days = None
    return (0 if first == 0 and days in (0.0, None) else None), {"file": path.name, "step": first, "days": days}


def not_time_zero(run: Path, stem: str) -> str | None:
    """Why a run's restart file holds no state at time zero (report step 0, day 0), or None."""
    step, seen = _time_zero(Path(run), stem)
    if step is not None:
        return None
    if seen.get("missing"):
        return "it has no restart file"
    if seen.get("step") is None:
        return "its restart file is empty"
    at = f" (day {seen['days']:g})" if seen.get("days") is not None else ""
    return f"its restart file begins at report step {seen['step']}{at}, not at time zero"


def _lacking(who: str, seen: dict) -> str:
    if seen.get("missing"):
        return f"the {who} run has no restart file"
    if seen.get("step") is None:
        return f"the {who} run's restart file is empty"
    at = f" (day {seen['days']:g})" if seen.get("days") is not None else ""
    return f"the {who} run's restart file begins at report step {seen['step']}{at}"


def compare_init(run_a: Path, run_b: Path, stem_a: str, stem_b: str, tol=TOL["init"], *, time_zero=None) -> dict:
    """The initial states: report step 0 of both runs. time_zero: when either run lacks it, a callable that runs both
    decks for time zero alone and returns (run_a, run_b, stem_a, stem_b) of those runs, or raises why it can't."""
    (sa, seen_a), (sb, seen_b) = _time_zero(run_a, stem_a), _time_zero(run_b, stem_b)
    records = {"original": seen_a, "rebuilt": seen_b, "from": "the runs"}
    if sa is None or sb is None:
        why = "no state at time zero to compare: " + "; ".join(
            _lacking(who, seen) for who, seen, step in (("original", seen_a, sa), ("rebuilt", seen_b, sb))
            if step is None)
        if time_zero is None:
            return {"level": "init", "status": "unavailable", "passed": None, "reason": why, "records": records}
        try:
            run_a, run_b, stem_a, stem_b = time_zero()
        except Exception as e:  # noqa: BLE001 - why is the result
            return {"level": "init", "status": "unavailable", "passed": None, "records": records,
                    "reason": f"{why}; running both decks for time zero failed: {getattr(e, 'message', None) or e}"}
        (sa, seen_a), (sb, seen_b) = _time_zero(run_a, stem_a), _time_zero(run_b, stem_b)
        records = {"original": seen_a, "rebuilt": seen_b, "from": "time-zero runs of both decks", "because": why}
        if sa is None or sb is None:
            return {"level": "init", "status": "unavailable", "passed": None, "records": records,
                    "reason": f"{why}; the time-zero runs of both decks have none either"}
    A, B = _restart(run_a / f"{stem_a}.UNRST"), _restart(run_b / f"{stem_b}.UNRST")
    out, fails, invalid = {}, [], {}
    for k in INIT:
        ha, hb = A.has(k, sa) if hasattr(A, "has") else (k, sa) in A, B.has(k, sb) if hasattr(B, "has") else (k, sb) in B
        if not ha and not hb:
            continue
        if ha != hb:
            out[k] = {"missing_in": "rebuilt" if ha else "original"}
            fails.append(k)
            continue
        _judge(k, A[k, sa], B[k, sb], tol, out, fails, invalid)
    return _settle({"level": "init", "status": "done", "passed": not fails, "failed": fails, "arrays": out,
                    "records": records}, invalid, "neither initial state holds PRESSURE, SWAT, SGAS, RS or RV")


def time_zero_text(text: str) -> str:
    """A deck for its state at time zero alone: the initialisation view's deck (SUMMARY and SCHEDULE replaced, one
    1e-4 day step without wells, restarts asked for in SOLUTION too, so OPM Flow writes report step 0, #394). Output
    keywords only: the initial state is the deck's own."""
    from .init_view import _section_index, init_deck_text
    if _section_index(text.splitlines(), "SOLUTION") is None:
        raise ValueError("the deck has no SOLUTION section")
    return init_deck_text(text)


def run_time_zero(deck: Path, out: Path, flow: str, timeout: int = 1800) -> tuple[Path, str]:
    """Run a deck for time zero alone in out: a copy, its includes linked; the deck itself unchanged. (out, stem)."""
    if out.exists():
        shutil.rmtree(out)
    copy = prepare(deck, out)
    copy.write_text(time_zero_text(copy.read_text(errors="replace")))
    with open(out / "run.log", "w") as fh:
        r = subprocess.run([flow, str(copy), f"--output-dir={out}"], stdout=fh, stderr=subprocess.STDOUT, cwd=out,
                           timeout=timeout)
    if r.returncode != 0:
        tail = (out / "run.log").read_text(errors="replace").strip().splitlines()[-3:]
        raise RuntimeError(f"OPM Flow failed on {Path(deck).name}: {' | '.join(tail)}")
    return out, copy.stem


def _summary(path: Path):
    from opm.io.ecl import ESmry
    return ESmry(str(path))


def compare_summary(smspec_a: Path, smspec_b: Path, tol=TOL["dynamic"]) -> dict:
    A, B = _summary(smspec_a), _summary(smspec_b)
    ka, kb = set(A.keys()), set(B.keys())
    skip = {"TIME", "YEARS", "DAY", "MONTH", "YEAR", "TIMESTEP", "TCPU", "TCPUDAY", "TCPUTS", "ELAPSED", "MSUMLINS",
            "MSUMNEWT", "NEWTON", "NLINEARS", "NLINSMAX", "NLINSMIN", "MLINEARS"}
    ta, tb = np.asarray(A["TIME"]), np.asarray(B["TIME"])
    common_t = np.intersect1d(np.round(ta, 6), np.round(tb, 6))
    ia = np.isin(np.round(ta, 6), common_t)
    ib = np.isin(np.round(tb, 6), common_t)
    out, fails, unreadable, invalid, arrays = {}, [], [], {}, {}
    common = sorted((ka & kb) - skip)
    for k in common if common_t.size else []:
        try:
            a, b = np.asarray(A[k])[ia], np.asarray(B[k])[ib]
        except Exception:  # noqa: BLE001
            unreadable.append(k)
            continue
        d, _i = _judge(k, a, b, tol, arrays, fails, invalid)
        if d is not None:                   # a finite sample on both sides was compared
            out[k] = d
    missing = sorted((ka ^ kb) - skip)
    worst = sorted(out.items(), key=lambda kv: -kv[1])[:10]
    why = ("the runs share no report time" if not common_t.size else
           "the runs share no summary vector" if not common else
           f"none of the {len(common)} summary vectors they share could be read" if not arrays else
           "no summary vector has a finite sample in both runs")
    r = {"level": "dynamic", "status": "done", "passed": not fails, "failed": fails, "vectors_compared": len(out),
         "times_compared": int(len(common_t)), "missing_vectors": missing[:20], "worst": worst,
         "unreadable_vectors": unreadable[:20], "arrays": out}
    _settle(r, invalid, why)            # nothing compared (#397), invalid samples (#400)
    del r["arrays"]
    return r


def compare(run_a: Path, run_b: Path, stem_a: str, stem_b: str, deck_a: Path | None = None, deck_b: Path | None = None,
            *, flow: str | None = None, work: Path | None = None) -> dict:
    """The three levels and the verdict. flow and work: the OPM Flow binary and a folder for time-zero runs of both
    decks, used when a run's restart file lacks the state at time zero; without them that level is unavailable."""
    time_zero = None
    if flow and work is not None and deck_a is not None and deck_b is not None:
        def time_zero():
            (ra, sa), (rb, sb) = (run_time_zero(Path(deck_a), Path(work) / "time_zero_original", flow),
                                  run_time_zero(Path(deck_b), Path(work) / "time_zero_rebuilt", flow))
            return ra, rb, sa, sb
    levels = []
    both_init = (run_a / f"{stem_a}.INIT").exists() and (run_b / f"{stem_b}.INIT").exists()
    static = (lambda: compare_static(run_a, run_b, stem_a, stem_b)) if both_init else \
             (lambda: compare_static_decks(deck_a, deck_b))
    for level, fn in (("static", static),
                      ("init", lambda: compare_init(run_a, run_b, stem_a, stem_b, time_zero=time_zero)),
                      ("dynamic", lambda: compare_summary(run_a / f"{stem_a}.SMSPEC", run_b / f"{stem_b}.SMSPEC"))):
        try:
            r = fn()
        except Exception as e:  # noqa: BLE001
            r = {"level": level, "status": "done", "passed": False, "error": f"{type(e).__name__}: {e}"}
        levels.append(r)
        if r["passed"] is False:            # a difference explains any later one; an unavailable level explains none
            break
    v = verdict(levels)
    return {"passed": v == "match", "verdict": v, "levels": levels}


def verdict(levels: list[dict]) -> str:
    """match: the three levels compared and the same; differs: one differs; incomplete: none differs, but not all three
    were compared."""
    if any(lv.get("passed") is False for lv in levels):
        return "differs"
    same = {lv["level"] for lv in levels if lv.get("status", "done") == "done" and lv.get("passed")}
    return "match" if same >= {"static", "init", "dynamic"} else "incomplete"
