"""ROCK record selection QA/QC evidence for the rock dataset (#490): where the stored selector came from, whether the
selected region array has a ROCK record for every value it uses, and what is and isn't known about a deck's own
behaviour. Evidence only: no rule, outcome or threshold. The ROCKNUM checks mirror the deck build's (#485,
``arsnt/deck/build.py`` ``cross_checks``) without adding any; PVTNUM coverage needs the fluid's PVT region count
(#482), which a res version does not hold."""
from __future__ import annotations

import json
import math

DECK_BUILD_CHECKS = {
    "source": "arsnt/deck/build.py cross_checks (#482, #485)",
    "built_models": "refused: the deck is not built",
    "imported_models": "reported as cross_check_warnings: the data ran in OPM as it is",
}
_PROBLEMS = {
    "records_not_numbered_1_to_n": "ROCK records selected by ROCKNUM must be numbered 1..n without gaps or repeats "
                                   "(OPM reads them in order)",
    "no_rocknum_array": "the res model selects ROCK records by ROCKNUM but has no ROCKNUM array",
    "rocknum_value_without_record": "every ROCKNUM value needs a ROCK record",
}


def _spec(spec_json):
    """The stored res spec, or (None, reason)."""
    if spec_json is None:
        return None, "no_stored_spec"
    try:
        sj = json.loads(spec_json) if isinstance(spec_json, str) else spec_json
    except ValueError:
        return None, "stored_spec_unreadable"
    if not isinstance(sj, dict):
        return None, "stored_spec_unreadable"
    spec = sj.get("res_spec")
    if spec is None:
        return None, "no_res_spec"
    return (spec, None) if isinstance(spec, dict) else (None, "stored_spec_unreadable")


def provenance(header: dict) -> dict:
    selector, origin = header["rock_selector"], header["origin"]
    if origin == "imported":
        if selector == "ROCKNUM":
            return {"basis": "imported_deck_rockopts", "spec_rock_regions": None,
                    "reason": "the source deck's ROCKOPTS names ROCKNUM (item 3); the importer stored it (#485)"}
        return {"basis": "default_pvtnum", "spec_rock_regions": None,
                "reason": "imported: the source deck's ROCKOPTS did not name ROCKNUM, it had none, or it was imported "
                          "before #485; a ROCKOPTS kept as a pass-through keyword still governs a rebuilt deck"}
    spec, why = _spec(header.get("spec_json"))
    if spec is None:
        if why == "stored_spec_unreadable":
            return {"basis": "not_determined", "spec_rock_regions": None,
                    "reason": "the stored res spec can't be read; the stored selector column stands"}
        return {"basis": "default_pvtnum" if selector == "PVTNUM" else "not_determined", "spec_rock_regions": None,
                "reason": f"{why}: the stored selector column stands" + (" at its default" if selector == "PVTNUM"
                                                                          else "")}
    rr = spec.get("rock_regions")
    if rr is None:
        if selector == "PVTNUM":
            return {"basis": "default_pvtnum", "spec_rock_regions": None,
                    "reason": "the res spec gives no rock_regions (or the version was built before #485)"}
        return {"basis": "not_determined", "spec_rock_regions": None,
                "reason": "the stored selector is ROCKNUM but the res spec gives no rock_regions"}
    if isinstance(rr, str) and rr.strip().upper() == selector:
        return {"basis": "res_spec_rock_regions", "spec_rock_regions": rr,
                "reason": f"the res spec's rock_regions \"{rr}\""}
    return {"basis": "not_determined", "spec_rock_regions": rr if isinstance(rr, str) else json.dumps(rr),
            "reason": "the res spec's rock_regions does not match the stored selector; the stored column stands"}


IMPORTED_ROCKNUM = ("imported: no ROCKNUM on the res version: imported before #493, which kept it as a pass-through "
                    "REGIONS keyword a res version does not see, or the source deck has no ROCKNUM (OPM defaults "
                    "every cell to 1)")


def _region_values(src: dict, raw, imported: bool):
    """Distinct region values used by cells, or (None, state, reason)."""
    if src["source"] == "absent":
        return None, "not_evaluated", IMPORTED_ROCKNUM if imported else "no_rocknum_array"
    if src["source"] == "constant":
        c = raw
        return ((c,), None, None) if type(c) in (int, float) else (None, "not_evaluated", "invalid_constant")
    if raw is None:
        return None, "not_evaluated", src["array"]["reason"] or src["array"]["state"]
    return tuple(sorted(set(raw))), None, None


def coverage(selector: str, rock_regions: list, src: dict, raw, typed, imported: bool = False) -> dict:
    records = list(rock_regions)
    out = {"selected_array": selector, "records": [typed(r) for r in records]}
    if selector == "PVTNUM":
        return {**out, "state": "not_determined",
                "reason": "PVTNUM selection needs as many ROCK records as the fluid has PVT regions (NTPVT, #482); a "
                          "res version holds neither PVTNUM (a geo property) nor the fluid's NTPVT; the deck build "
                          "checks it",
                "numbering": None, "array": None, "value_coverage": None, "problems": []}
    numbering = "contiguous_from_1" if records == list(range(1, len(records) + 1)) else "gaps_or_repeats"
    problems = [] if numbering == "contiguous_from_1" else ["records_not_numbered_1_to_n"]
    array = {"source": src["source"], "file_id": src["file_id"], "state": src["array"]["state"],
             "reason": src["array"]["reason"]}
    values, vstate, vreason = _region_values(src, raw, imported)
    if vreason == "no_rocknum_array":
        problems.append("no_rocknum_array")
    if values is not None and not all(math.isfinite(v) and v >= 1 and float(v).is_integer() for v in values):
        values, vstate, vreason = None, "not_evaluated", "invalid_region_values (reported by the region rules)"
    if values is None:
        vc = {"state": vstate, "reason": vreason, "region_values": None, "missing_records": None,
              "records_not_referenced": None}
    else:
        used, have = sorted({int(v) for v in values}), set(records)
        missing = [v for v in used if v not in have]
        if missing:
            problems.append("rocknum_value_without_record")
        vc = {"state": "evaluated", "reason": None, "region_values": used, "missing_records": missing,
              "records_not_referenced": [r for r in records if r not in set(used)]}
    state = "evaluated" if vc["state"] == "evaluated" or "no_rocknum_array" in problems else "not_evaluated"
    return {**out, "state": state, "reason": None if state == "evaluated" else vc["reason"],
            "numbering": numbering, "array": array, "value_coverage": vc,
            "problems": [{"code": p, "message": _PROBLEMS[p]} for p in problems]}


def deck_behaviour(header: dict) -> dict:
    imported = header["origin"] == "imported"
    return {
        "state": "not_determined",
        "reason": "a res version does not see a deck's pass-through keywords",
        "rockopts": "a pass-through ROCKOPTS (item 3) takes precedence over the stored selector "
                    "(arsnt/deck/render.py rock_selector); kept from an imported source deck"
                    + (": this version is imported, so its rebuilt decks may carry one" if imported else ""),
        "rockcomp": "ROCKCOMP/ROCKTAB decks keep pass-through behaviour; a ROCKCOMP deck may select by ROCKNUM "
                    "differently (OPM RockConfig) and is not modelled",
        "deck_build_checks": dict(DECK_BUILD_CHECKS,
                                  applies_to_this_version="imported_models" if imported else "built_models"),
    }


def evaluate(header: dict, rock_rows, rocknum_src: dict, rocknum_raw, typed) -> dict:
    """The ``rock_record_selection_qc`` block. ``rocknum_raw``: the constant, or the verified array's values, or
    None when not read."""
    regions = [r["region"] for r in rock_rows]
    return {"stored_selector": header["rock_selector"],
            "provenance": provenance(header),
            "coverage": coverage(header["rock_selector"], regions, rocknum_src, rocknum_raw, typed,
                                 header["origin"] == "imported"),
            "deck_behaviour": deck_behaviour(header),
            "rule": None,
            "note": "evidence only: no rule, outcome or threshold; the deck build applies the ROCKNUM checks (#485)"}
