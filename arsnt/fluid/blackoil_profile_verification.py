"""Direct-import black-oil profile assessment and OPM Flow renderer comparison (#658).

Read-only verification helper for the narrow direct-import black-oil profile
defined in #650 (METRIC/FIELD, OIL+GAS, DISGAS=1, VAPOIL=0, optional WATER,
PVTO/PVDG/DENSITY, PVTW iff WATER, optional RSVD/PBVD, multi-region NTPVT).

Explicit boundaries:
- Diagnostic and verification evidence only; never unlocks engineering
  acceptance, never alters `acceptance_enabled=False`, and makes no claim of
  field-model accuracy.
- Reports explicit `skipped` status when OPM Flow is unavailable.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from typing import Any


PROFILE_SCHEMA = "arsnt.fluid.direct_import_blackoil_profile.v1"
VERIFICATION_SCHEMA = "arsnt.fluid.blackoil_flow_verification.v1"

ALLOWED_UNITS = frozenset({"METRIC", "FIELD"})
ALLOWED_PHASES = frozenset({"OIL", "GAS", "WATER"})


def _phase_set(phases_raw: Any) -> set[str]:
    if not isinstance(phases_raw, str):
        return set()
    return {p.strip().upper() for p in phases_raw.split(",") if p.strip()}


def _region_ids(rows: list[dict] | None) -> set[int]:
    if not rows:
        return set()
    return {int(r["pvtnum"]) for r in rows if r.get("pvtnum") is not None}


def assess_direct_import_profile(fluid_model: dict) -> dict[str, Any]:
    """Check whether a stored fluid model matches the narrow #650 direct-import black-oil profile."""
    header = fluid_model.get("header") or {}
    tables = fluid_model.get("tables") or {}
    blockers: list[str] = []

    origin = header.get("origin")
    if origin != "imported":
        blockers.append("origin_not_imported")

    unit = str(header.get("unit_system") or "").upper()
    if unit not in ALLOWED_UNITS:
        blockers.append(f"unsupported_unit_system:{unit or 'missing'}")

    model_type = str(header.get("model_type") or "")
    if model_type != "black_oil":
        blockers.append(f"unsupported_model_type:{model_type or 'missing'}")

    phases = _phase_set(header.get("phases"))
    if not ({"OIL", "GAS"} <= phases):
        blockers.append("missing_required_oil_gas_phases")
    extra_phases = sorted(phases - ALLOWED_PHASES)
    if extra_phases:
        blockers.append("unsupported_phases:" + ",".join(extra_phases))

    if header.get("has_disgas") != 1:
        blockers.append("disgas_not_enabled")
    if header.get("has_vapoil") != 0:
        blockers.append("vapoil_not_supported")

    has_water = "WATER" in phases

    # Alternate / unsupported families must not be populated (never silently dropped)
    for alt in ("pvdo", "pvtg"):
        if tables.get(alt):
            blockers.append(f"alternate_table_populated:{alt}")

    if not has_water and tables.get("pvtw"):
        blockers.append("undeclared_phase_table_populated:pvtw")

    required_tables = ["pvto", "pvdg", "density"] + (["pvtw"] if has_water else [])
    for tbl in required_tables:
        if not tables.get(tbl):
            blockers.append(f"missing_required_table:{tbl}")

    # Multi-region coverage across required tables
    all_regions: set[int] = set()
    for tbl in required_tables:
        all_regions |= _region_ids(tables.get(tbl))
    ntpvt = max(all_regions) if all_regions else 0
    if ntpvt < 1:
        blockers.append("no_pvt_regions")
    else:
        expected_regions = set(range(1, ntpvt + 1))
        for tbl in required_tables:
            present = _region_ids(tables.get(tbl))
            if present != expected_regions:
                blockers.append(f"incomplete_region_coverage:{tbl}")

    has_rsvd = bool(tables.get("rsvd"))
    has_pbvd = bool(tables.get("pbvd"))
    if has_rsvd and has_pbvd:
        blockers.append("conflicting_rsvd_and_pbvd")

    return {
        "schema": PROFILE_SCHEMA,
        "in_profile": len(blockers) == 0,
        "blockers": blockers,
        "origin": origin,
        "unit_system": unit,
        "phases": sorted(phases),
        "has_water": has_water,
        "ntpvt": ntpvt,
        "has_rsvd": has_rsvd,
        "has_pbvd": has_pbvd,
        "engineering_acceptance": "not_evaluated",
    }


def _flow_version(flow_exe: str) -> str:
    try:
        out = subprocess.run(
            [flow_exe, "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        text = (out.stdout or out.stderr or "").strip().splitlines()
        return text[0] if text else "unknown"
    except Exception:
        return "unknown"


def _run_single_flow(flow_exe: str, deck_path: Path, run_dir: Path, timeout: int = 120) -> tuple[int, str]:
    run_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            flow_exe,
            str(deck_path),
            f"--output-dir={run_dir}",
            "--enable-opm-rst-file=true",
            "--threads-per-process=1",
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    tail = "\n".join((proc.stdout + "\n" + proc.stderr).splitlines()[-25:])
    return proc.returncode, tail


def _read_initial_metrics(run_dir: Path, stem: str) -> dict[str, float]:
    from opm.io.ecl import EclFile, ESmry

    metrics: dict[str, float] = {}
    smspec = run_dir / f"{stem}.SMSPEC"
    if smspec.exists():
        smry = ESmry(str(smspec))
        for key in ("FOIP", "FGIP", "FWIP", "FOIPL", "FGIPG", "FGIPL", "FPR"):
            if key in smry:
                vals = smry[key]
                if len(vals) > 0:
                    metrics[key] = float(vals[0])

    unrst = run_dir / f"{stem}.UNRST"
    if unrst.exists():
        rst = EclFile(str(unrst))
        for arr_key, metric_key in (
            ("PRESSURE", "INIT_PRESSURE_MEAN"),
            ("RS", "INIT_RS_MEAN"),
            ("SWAT", "INIT_SWAT_MEAN"),
            ("SGAS", "INIT_SGAS_MEAN"),
        ):
            if rst.count(arr_key) > 0:
                vals = rst[arr_key, 0]
                if len(vals) > 0:
                    metrics[metric_key] = float(sum(vals) / len(vals))
    return metrics


def run_flow_init_comparison(
    source_deck_path: str | Path,
    rendered_deck_text: str,
    work_dir: str | Path,
    *,
    flow_bin: str = "flow",
    rel_tol: float = 1e-4,
    abs_tol: float = 1e-6,
) -> dict[str, Any]:
    """Run OPM Flow on both source and rendered decks and compare initial fluid-in-place & pressure."""
    flow_exe = shutil.which(flow_bin)
    if not flow_exe:
        return {
            "schema": VERIFICATION_SCHEMA,
            "status": "skipped",
            "reason": "opm_flow_unavailable",
            "flow_version": None,
            "metrics": {},
            "engineering_acceptance": "not_evaluated",
        }

    version = _flow_version(flow_exe)
    work = Path(work_dir)
    src_dir = work / "source_run"
    ren_dir = work / "rendered_run"
    src_dir.mkdir(parents=True, exist_ok=True)
    ren_dir.mkdir(parents=True, exist_ok=True)

    src_path = Path(source_deck_path).resolve()
    src_deck = src_dir / "SOURCE.DATA"
    shutil.copy2(src_path, src_deck)
    for sib in src_path.parent.iterdir():
        if sib != src_path and sib.is_file() and sib.suffix.upper() not in (
            ".SMSPEC", ".UNSMRY", ".UNRST", ".INIT", ".EGRID", ".PRT", ".DBG", ".ESMRY", ".RFT"
        ):
            dst_sib = src_dir / sib.name
            if not dst_sib.exists():
                shutil.copy2(sib, dst_sib)
    ren_deck = ren_dir / "RENDERED.DATA"
    ren_deck.write_text(rendered_deck_text, encoding="utf-8")

    src_rc, src_tail = _run_single_flow(flow_exe, src_deck, src_dir)
    ren_rc, ren_tail = _run_single_flow(flow_exe, ren_deck, ren_dir)

    if src_rc != 0 or ren_rc != 0:
        return {
            "schema": VERIFICATION_SCHEMA,
            "status": "failed",
            "reason": "flow_execution_failed",
            "flow_version": version,
            "source_exit_code": src_rc,
            "rendered_exit_code": ren_rc,
            "source_log_tail": src_tail,
            "rendered_log_tail": ren_tail,
            "metrics": {},
            "engineering_acceptance": "not_evaluated",
        }

    src_metrics = _read_initial_metrics(src_dir, "SOURCE")
    ren_metrics = _read_initial_metrics(ren_dir, "RENDERED")
    common_keys = sorted(set(src_metrics) & set(ren_metrics))
    if not common_keys:
        return {
            "schema": VERIFICATION_SCHEMA,
            "status": "failed",
            "reason": "no_comparable_summary_metrics",
            "flow_version": version,
            "source_exit_code": src_rc,
            "rendered_exit_code": ren_rc,
            "metrics": {},
            "engineering_acceptance": "not_evaluated",
        }

    comparisons: dict[str, dict[str, Any]] = {}
    all_ok = True
    for key in common_keys:
        s_val = src_metrics[key]
        r_val = ren_metrics[key]
        abs_delta = abs(r_val - s_val)
        denom = max(abs(s_val), 1e-12)
        rel_delta = abs_delta / denom
        ok = (abs_delta <= abs_tol) or (rel_delta <= rel_tol)
        if not ok:
            all_ok = False
        comparisons[key] = {
            "source": s_val,
            "rendered": r_val,
            "abs_delta": abs_delta,
            "rel_delta": rel_delta,
            "within_tolerance": ok,
        }

    return {
        "schema": VERIFICATION_SCHEMA,
        "status": "verified" if all_ok else "failed",
        "reason": "initial_metrics_match_within_tolerance" if all_ok else "initial_metrics_mismatch",
        "flow_version": version,
        "rel_tol": rel_tol,
        "abs_tol": abs_tol,
        "source_exit_code": src_rc,
        "rendered_exit_code": ren_rc,
        "metrics": comparisons,
        "engineering_acceptance": "not_evaluated",
    }
