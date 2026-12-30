"""Read-only, versioned initialization & fluid-in-place QA/QC dataset builder (arsnt.init_qc_dataset v1, #522 / #441).

Exposes exact component revisions, stored init_view.json fluids-in-place & checks, and hash-bound
init_review acceptance freshness (accepted_current vs stale_acceptance vs rejected vs pending)
without mutating the database or invoking OPM Flow.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

SCHEMA_NAME = "arsnt.init_qc_dataset"
SCHEMA_VERSION = 1

_COMPONENT_SPECS = (
    ("fluid", "fluid_version_id", "fluid_model_versions", "fluid_models", "fluid_model_id"),
    ("geo", "geo_version_id", "geo_model_versions", "geo_models", "geo_model_id"),
    ("well", "well_version_id", "well_model_versions", "well_models", "well_model_id"),
    ("res", "res_version_id", "res_model_versions", "res_models", "res_model_id"),
)


def _capture(con: sqlite3.Connection, deck_id: int) -> tuple[dict, list[dict], dict | None, int]:
    deck_row = con.execute(
        """SELECT id, name, requirement_text, status, origin,
                  fluid_version_id, geo_version_id, well_version_id, res_version_id,
                  deck_file_id, created_at
             FROM decks WHERE id = ?""",
        (deck_id,),
    ).fetchone()
    if deck_row is None:
        raise LookupError(f"deck {deck_id} not found")
    deck = dict(deck_row)

    components = []
    for kind, fk_col, vtable, mtable, m_fk in _COMPONENT_SPECS:
        vid = deck.get(fk_col)
        row = con.execute(
            f"""SELECT v.id AS version_id, m.name AS model_name, v.version, v.status, v.unit_system
                  FROM {vtable} v
                  JOIN {mtable} m ON m.id = v.{m_fk}
                 WHERE v.id = ?""",
            (vid,),
        ).fetchone()
        if row is None:
            components.append({
                "kind": kind,
                "version_id": vid,
                "model_name": None,
                "version": None,
                "status": "missing",
                "unit_system": None,
            })
        else:
            components.append({"kind": kind, **dict(row)})

    rev_count = con.execute(
        "SELECT COUNT(*) FROM init_reviews WHERE deck_id = ?",
        (deck_id,),
    ).fetchone()[0]
    latest_row = con.execute(
        """SELECT id, decision, reviewer, comment, init_view_sha256, decided_at
             FROM init_reviews
            WHERE deck_id = ?
            ORDER BY id DESC
            LIMIT 1""",
        (deck_id,),
    ).fetchone()
    latest_review = dict(latest_row) if latest_row is not None else None
    return deck, components, latest_review, int(rev_count)


def inspect_init_view(file_store: Path, deck_name: str, deck_id: int) -> dict:
    """Read-only inspection of <file_store>/init_views/<deck_name>_deck<deck_id>/init_view.json."""
    folder = Path(file_store) / "init_views" / f"{deck_name}_deck{deck_id}"
    view_file = folder / "init_view.json"
    if not view_file.is_file():
        return {
            "status": "not_available",
            "reason": f"init_view.json not found at {view_file}",
            "view_sha256": None,
            "in_place": {},
            "units": {},
            "regions": [],
            "pressure": None,
            "hydrocarbon_pv_fraction": None,
            "checks": [],
            "made_from": None,
        }
    try:
        raw = view_file.read_bytes()
        view_sha = hashlib.sha256(raw).hexdigest()
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("init_view.json top-level is not a JSON object")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return {
            "status": "corrupt",
            "reason": f"could not read init_view.json ({exc})",
            "view_sha256": None,
            "in_place": {},
            "units": {},
            "regions": [],
            "pressure": None,
            "hydrocarbon_pv_fraction": None,
            "checks": [],
            "made_from": None,
        }

    regions = data.get("regions")
    if isinstance(regions, dict):
        region_list = [{"region": k, **v} if isinstance(v, dict) else {"region": k, "value": v}
                       for k, v in sorted(regions.items())]
    elif isinstance(regions, list):
        region_list = regions
    else:
        region_list = []

    return {
        "status": "available",
        "reason": None,
        "view_sha256": view_sha,
        "in_place": data.get("in_place") if isinstance(data.get("in_place"), dict) else {},
        "units": data.get("units") if isinstance(data.get("units"), dict) else {},
        "regions": region_list,
        "pressure": data.get("pressure"),
        "hydrocarbon_pv_fraction": data.get("hydrocarbon_pv_fraction"),
        "checks": list(data.get("checks") or []),
        "made_from": data.get("made_from") if isinstance(data.get("made_from"), dict) else None,
        "independent_fip": data.get("independent_fip") if isinstance(data.get("independent_fip"), dict) else None,
        "depth_profiles": data.get("depth_profiles") if isinstance(data.get("depth_profiles"), dict) else None,
        "saturation_distributions": data.get("saturation_distributions")
        if isinstance(data.get("saturation_distributions"), dict) else None,
        "region_references": data.get("region_references") if isinstance(data.get("region_references"), dict)
        else None,
        "table_coverage": data.get("table_coverage") if isinstance(data.get("table_coverage"), dict) else None,
        "completions": data.get("completions") if isinstance(data.get("completions"), dict) else None,
    }


def _review_state(latest_review: dict | None, init_view: dict) -> str:
    if latest_review is None:
        return "pending"
    decision = latest_review.get("decision")
    if decision == "rejected":
        return "rejected"
    if decision == "accepted":
        view_sha = init_view.get("view_sha256")
        if init_view.get("status") == "available" and view_sha and latest_review.get("init_view_sha256") == view_sha:
            return "accepted_current"
        return "stale_acceptance"
    return "pending"


FIP_PHASE_PAIRS = (
    ("oil", "FOIP", "ROIP"),
    ("gas", "FGIP", "RGIP"),
    ("water", "FWIP", "RWIP"),
)
FIP_CLOSURE_REL_TOL = 1e-4


def reconcile_regional_fip(init_view: dict) -> dict:
    """Deterministic arithmetic closure check: sum of stored regional FIP vs stored field total.

    Does not replace an independent 3D cell-by-cell pore-volume recalculation.
    """
    import math

    base = {
        "status": "not_available",
        "reason": None,
        "basis": "stored_region_sum_vs_field_total",
        "relative_tolerance": FIP_CLOSURE_REL_TOL,
        "phases": [],
        "all_closed": None,
    }
    if init_view.get("status") != "available":
        return {**base, "reason": "init_view is not available"}

    regions = [r for r in (init_view.get("regions") or []) if isinstance(r, dict)]
    if not regions:
        return {**base, "reason": "no regional FIP entries recorded in init_view"}

    in_place = init_view.get("in_place") or {}
    units = init_view.get("units") or {}
    phases = []
    for phase, fkey, rkey in FIP_PHASE_PAIRS:
        fval = in_place.get(fkey)
        if not (isinstance(fval, (int, float)) and not isinstance(fval, bool) and math.isfinite(float(fval))):
            continue
        rvals = [
            float(r[rkey]) for r in regions
            if isinstance(r.get(rkey), (int, float))
            and not isinstance(r.get(rkey), bool)
            and math.isfinite(float(r[rkey]))
        ]
        if not rvals:
            continue
        f_num = float(fval)
        r_sum = sum(rvals)
        abs_delta = r_sum - f_num
        rel_delta = 0.0 if (f_num == 0.0 and r_sum == 0.0) else abs(abs_delta) / max(abs(f_num), 1.0)
        phases.append({
            "phase": phase,
            "field_key": fkey,
            "region_key": rkey,
            "region_count": len(rvals),
            "field_value": f_num,
            "region_sum": r_sum,
            "abs_delta": abs_delta,
            "rel_delta": rel_delta,
            "unit": units.get(fkey),
            "closed": rel_delta <= FIP_CLOSURE_REL_TOL,
        })

    if not phases:
        return {**base, "status": "partial", "reason": "regions recorded without matching ROIP/RGIP/RWIP phase totals"}

    return {
        **base,
        "status": "available",
        "phases": phases,
        "all_closed": all(p["closed"] for p in phases),
    }


def evaluate_deck_checks(
    components: list[dict],
    init_view: dict,
    review_state: str,
) -> dict:
    """Evaluate deterministic, read-only deck/initialization consistency checks."""
    import math

    checks: list[dict] = []

    def _add(area: str, check: str, status: str, detail: str) -> None:
        checks.append({
            "area": area,
            "check": check,
            "status": status,
            "detail": detail,
        })

    # 1. Component approval completeness
    unapproved = [str(c.get("kind") or "?") for c in components if c.get("status") != "approved"]
    if not components:
        _add("components", "components_approved", "warn", "no linked component revisions recorded")
    elif unapproved:
        _add("components", "components_approved", "fail", f"unapproved component(s): {', '.join(unapproved)}")
    else:
        _add("components", "components_approved", "pass", f"all {len(components)} linked component(s) approved")

    # 2. Unit-system uniformity
    unit_systems = sorted({str(c["unit_system"]).upper() for c in components if c.get("unit_system")})
    if not unit_systems:
        _add("components", "unit_system_uniformity", "warn", "no unit system recorded on linked components")
    elif len(unit_systems) > 1:
        _add("components", "unit_system_uniformity", "fail", f"mixed unit systems: {', '.join(unit_systems)}")
    else:
        _add("components", "unit_system_uniformity", "pass", f"uniform unit system: {unit_systems[0]}")

    # 3. Non-negative field & regional FIP / pressure
    if init_view.get("status") == "available":
        neg_items: list[str] = []
        checked_count = 0
        in_place = init_view.get("in_place") or {}
        for k in ("FOIP", "FGIP", "FWIP", "FPR"):
            v = in_place.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                checked_count += 1
                if float(v) < 0.0:
                    neg_items.append(f"Field {k}={float(v):g}")
        for idx, reg in enumerate(init_view.get("regions") or [], 1):
            if not isinstance(reg, dict):
                continue
            rlabel = f"Region {reg.get('region', idx)}"
            for k in ("ROIP", "RGIP", "RWIP"):
                v = reg.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                    checked_count += 1
                    if float(v) < 0.0:
                        neg_items.append(f"{rlabel} {k}={float(v):g}")
        if checked_count > 0:
            if neg_items:
                _add("fip", "fip_non_negative", "fail", f"negative value(s): {', '.join(neg_items[:4])}")
            else:
                _add("fip", "fip_non_negative", "pass", f"all {checked_count} stored FIP/pressure value(s) >= 0")

    # 4. Each region number names a table the deck has (#618): one check per array evaluated
    refs = init_view.get("region_references") if init_view.get("status") == "available" else None
    ref_arrays = refs.get("arrays") or [] if isinstance(refs, dict) and refs.get("status") == "available" else []
    for a in ref_arrays:
        if a.get("status") not in ("pass", "fail"):
            continue
        bad = [f"{a['array']} {v['value']} ({v['cells']} cells): no {', '.join(v['missing'])}"
               for v in a.get("values") or [] if v.get("status") == "fail"]
        unused = len(a.get("unused") or [])
        tail = f"; {unused} stored table(s) no cell uses" if unused else ""
        if bad:
            _add("regions", f"{a['array'].lower()}_tables", "fail", "; ".join(bad[:4]) + tail)
        else:
            _add("regions", f"{a['array'].lower()}_tables", "pass",
                 f"every {a['array']} value ({len(a.get('values') or [])}) has its tables" + tail)

    # 5. Acceptance hash freshness
    if review_state == "accepted_current":
        _add("acceptance", "acceptance_hash_freshness", "pass", "init_view SHA-256 matches accepted review")
    elif review_state == "stale_acceptance":
        _add("acceptance", "acceptance_hash_freshness", "fail", "init_view SHA-256 changed since acceptance")
    elif review_state == "rejected":
        _add("acceptance", "acceptance_hash_freshness", "fail", "latest initialization review decision is rejected")
    else:
        _add("acceptance", "acceptance_hash_freshness", "warn", "initialization acceptance is pending")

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


def independent_fip_block(init_view: dict) -> dict:
    """The init view's fluid in place from its cells beside Flow's (#608), as the view recorded it; a view made before
    #608, or none, says so. Passed through: nothing is recomputed or judged here."""
    if init_view.get("status") != "available":
        return {"status": "not_available", "reason": "no initialization view"}
    block = init_view.get("independent_fip")
    if not isinstance(block, dict):
        return {"status": "not_available",
                "reason": "the initialization view was made before fluid in place from the cells (#608); make it again"}
    return block


def depth_profiles_block(init_view: dict) -> dict:
    """The init view's pressure and saturations against depth (#609), as it recorded them; passed through."""
    if init_view.get("status") != "available":
        return {"status": "not_available", "reason": "no initialization view"}
    block = init_view.get("depth_profiles")
    if not isinstance(block, dict):
        return {"status": "not_available",
                "reason": "the initialization view was made before depth profiles (#609); make it again"}
    if block.get("status") == "available" and "ratio_quantities" not in block:
        why = "the initialization view was made before Rs and Rv by depth (#743); make it again"
        block = {**block, "ratio_quantities": [], "ratios_not_available": {"RS": why, "RV": why}}
    if block.get("status") == "available" and "density_quantities" not in block:
        why = "the initialization view was made before densities and the hydrostatic profile (#751); make it again"
        none = {"status": "not_available", "reason": why, "columns": []}
        block = {**block, "density_quantities": [], "saturation_pressures": [],
                 "densities_not_available": {k: why for k in ("OIL_DEN", "GAS_DEN", "WAT_DEN")},
                 "saturation_pressures_not_available": {k: why for k in ("PBUB", "PDEW")},
                 "regions": [{**r, "hydrostatic": none} for r in block.get("regions") or []]}
    return block


def saturation_distributions_block(init_view: dict) -> dict:
    """The init view's saturation histograms (#743), as it recorded them; passed through."""
    if init_view.get("status") != "available":
        return {"status": "not_available", "reason": "no initialization view"}
    block = init_view.get("saturation_distributions")
    if not isinstance(block, dict):
        return {"status": "not_available",
                "reason": "the initialization view was made before saturation histograms (#743); make it again"}
    return block


VIEW_BLOCKS = ("independent_fip", "depth_profiles", "region_references", "table_coverage",     # #608, #609, #618, #638
               "completions", "saturation_distributions")                                       # #642, #743


def completions_block(init_view: dict) -> dict:
    """The deck's well connections against the initialized grid (#642), as the init view recorded them; passed
    through."""
    if init_view.get("status") != "available":
        return {"status": "not_available", "reason": "no initialization view"}
    block = init_view.get("completions")
    if not isinstance(block, dict):
        return {"status": "not_available",
                "reason": "the initialization view was made before the completion checks (#642); make it again"}
    return block


def table_coverage_partial(block: dict) -> bool:
    """Whether any array, table or region value of an available #638 block wasn't evaluated."""
    for a in block.get("arrays") or []:
        if a.get("status") != "evaluated":
            return True
        for t in a.get("tables") or []:
            if t.get("status") != "evaluated" or any(v.get("status") != "evaluated" for v in t.get("values") or []):
                return True
    return False


def table_coverage_block(init_view: dict) -> dict:
    """The init view's stored tables beside the initial state (#638), as it recorded them; passed through."""
    if init_view.get("status") != "available":
        return {"status": "not_available", "reason": "no initialization view"}
    block = init_view.get("table_coverage")
    if not isinstance(block, dict):
        return {"status": "not_available",
                "reason": "the initialization view was made before table coverage (#638); make it again"}
    return block


def region_references_block(init_view: dict) -> dict:
    """The init view's region numbers beside the stored tables (#618), as it recorded them; passed through."""
    if init_view.get("status") != "available":
        return {"status": "not_available", "reason": "no initialization view"}
    block = init_view.get("region_references")
    if not isinstance(block, dict):
        return {"status": "not_available",
                "reason": "the initialization view was made before region references (#618); make it again"}
    return block


def _fingerprint(deck: dict, components: list[dict], latest_review: dict | None, view_sha256: str | None) -> str:
    payload = {
        "deck": deck,
        "components": components,
        "latest_review": latest_review,
        "view_sha256": view_sha256,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def build(
    deck: dict,
    components: list[dict],
    latest_review: dict | None,
    review_count: int,
    init_view: dict,
) -> dict:
    """Assemble the deterministic arsnt.init_qc_dataset v1 payload."""
    review_state = _review_state(latest_review, init_view)
    fip_rec = reconcile_regional_fip(init_view)
    deck_checks = evaluate_deck_checks(components, init_view, review_state)
    checks = init_view.get("checks") or []
    warn_checks = sum(1 for c in checks if isinstance(c, dict) and str(c.get("status") or "").lower() == "warn")
    fail_checks = sum(1 for c in checks if isinstance(c, dict) and str(c.get("status") or "").lower() == "fail")

    unit_systems = sorted({str(c["unit_system"]).upper() for c in components if c.get("unit_system")})
    unapproved = [c["kind"] for c in components if c.get("status") != "approved"]

    scope_gaps = []
    if init_view.get("status") != "available":
        scope_gaps.append("init_view_unavailable")
    elif init_view.get("current") is False:
        scope_gaps.append("init_view_not_current")      # it no longer describes the deck as it is (#622)
    if review_state == "stale_acceptance":
        scope_gaps.append("stale_init_acceptance")
    if unapproved:
        scope_gaps.append("unapproved_component_models")
    if len(unit_systems) > 1:
        scope_gaps.append("unit_system_mismatch")
    if fip_rec.get("status") == "available" and fip_rec.get("all_closed") is False:
        scope_gaps.append("regional_fip_closure_mismatch")
    if deck_checks["counts"]["fail"] > 0:
        scope_gaps.append("deck_consistency_check_failures")
    ifip = independent_fip_block(init_view)
    if ifip["status"] != "available":
        scope_gaps.append("independent_fip_reconciliation_not_evaluated")
    else:
        scope_gaps.append("fip_pvt_evaluation_not_independent")         # Flow's FVFs are used (#608 D2)
        if any(c.get("status") != "evaluated" for c in ifip.get("field") or []):
            scope_gaps.append("independent_fip_partial")
    refs = region_references_block(init_view)
    if refs["status"] != "available":
        scope_gaps.append("region_references_not_evaluated")
    elif any(a.get("status") == "not_evaluated" for a in refs.get("arrays") or []):
        scope_gaps.append("region_references_partial")
    coverage = table_coverage_block(init_view)
    if coverage["status"] != "available":
        scope_gaps.append("table_coverage_not_evaluated")
    elif table_coverage_partial(coverage):
        scope_gaps.append("table_coverage_partial")
    completions = completions_block(init_view)
    if completions["status"] != "available":
        scope_gaps.append("completion_checks_not_evaluated")
    profiles = depth_profiles_block(init_view)
    if profiles["status"] != "available":
        scope_gaps.append("pressure_saturation_depth_profiles_not_extracted")
    else:
        computed = [(r.get("hydrostatic") or {}).get("status") == "available" for r in profiles.get("regions") or []]
        if not any(computed):                                           # #751 D7
            scope_gaps.append("hydrostatic_profile_not_computed")
        elif not all(computed):
            scope_gaps.append("hydrostatic_profile_partial")
    distributions = saturation_distributions_block(init_view)
    if distributions["status"] != "available":
        scope_gaps.append("saturation_distributions_not_extracted")

    return {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "deck": {
            "id": deck["id"],
            "name": deck["name"],
            "requirement_text": deck["requirement_text"],
            "status": deck["status"],
            "origin": deck["origin"],
            "deck_file_id": deck["deck_file_id"],
            "created_at": deck["created_at"],
        },
        "components": components,
        "stored_source_fingerprint": _fingerprint(deck, components, latest_review, init_view.get("view_sha256")),
        "init_view": {k: v for k, v in init_view.items() if k not in VIEW_BLOCKS},    # given on their own
        "fip_reconciliation": fip_rec,
        "independent_fip": ifip,
        "depth_profiles": profiles,
        "saturation_distributions": distributions,
        "region_references": refs,
        "table_coverage": coverage,
        "completions": completions,
        "deck_checks": deck_checks,
        "init_review": {
            "state": review_state,
            "review_count": review_count,
            "latest": latest_review,
        },
        "counts": {
            "components": len(components),
            "approved_components": len(components) - len(unapproved),
            "regions": len(init_view.get("regions") or []),
            "checks": len(checks),
            "warn_checks": warn_checks,
            "fail_checks": fail_checks,
            "reviews": review_count,
        },
        "scope_gaps": scope_gaps,
        "acceptance_gate": {
            "deck_status": deck["status"],
            "review_state": review_state,
            "view_sha256": init_view.get("view_sha256"),
            "view_current": init_view.get("current"),
            "accepted_sha256": (latest_review or {}).get("init_view_sha256"),
            "unit_systems": unit_systems,
            "all_components_approved": not unapproved,
            "human_acceptance_required": True,
        },
    }
