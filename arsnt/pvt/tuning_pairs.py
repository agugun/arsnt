"""Actual tuning comparison pairs, not a rerun or an engineering fit rule.

The pair population is captured from the final comparison calls that feed the
legacy checks. Positive-denominator coverage and aggregate reconciliation are
separate diagnostics. No claim about workbook/sample authenticity is made.
"""
from __future__ import annotations

from collections import defaultdict, deque
import math

SCHEMA = "arsnt.fluid_tuning_pairs.v1"
_SERIES = {"bo": "dl", "rs": "dl", "mu_o": "viscosity"}
_SCALARS = {"psat": "psat_lab", "gor": "measured_gor", "bo_fb": "measured_bo"}


def _finite(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def _positive(value):
    return _finite(value) and value > 0


def capture_pairs(*, lab_dl, dl_rows, lab_viscosity, viscosity_rows, psat_model, summary_model, checks):
    """Detach actual comparator operands only, without calling EOS again.

    compare_dl returns the original lab row object for each matched row in
    input order. Index those exact objects; never match by approximate pressure
    here. The existing viscosity comparator consumes an ordered zip.
    """
    try:
        series = {key: [] for key in _SERIES}
        by_identity = defaultdict(deque)
        for i, row in enumerate(lab_dl or []):
            by_identity[id(row)].append(i)
        for row in dl_rows or []:
            i = by_identity[id(row["lab"])].popleft()
            for key, model_key in (("bo", "bo_d"), ("rs", "rs_d")):
                if row[key] is not None:  # exactly the existing check's filter
                    series[key].append({"lab_index": i, "model_pressure": row["model"]["pressure"],
                                        "model_value": row["model"][model_key], "error": row[key]})
        for i, (model, lab) in enumerate(zip(viscosity_rows or [], lab_viscosity or [])):
            if model["mu_o"] and lab.get("mu_o"):  # exactly the existing check's filter
                series["mu_o"].append({"lab_index": i, "model_pressure": model["pressure"],
                                       "model_value": model["mu_o"],
                                       "error": (model["mu_o"] - lab["mu_o"]) / lab["mu_o"]})
        scalars = {"psat": psat_model}
        for key in ("gor", "bo_fb"):
            if key in checks:
                scalars[key] = summary_model[key]
        return {"schema": SCHEMA, "state": "captured", "series": series, "scalar_models": scalars}
    except (KeyError, TypeError, ValueError, OverflowError, IndexError, ZeroDivisionError, AttributeError):
        # Diagnostic collection cannot change the existing tune decision.
        return {"schema": SCHEMA, "state": "unavailable", "reason": "comparison_operands_unavailable"}


def _stage_basis_valid(inputs):
    stages = inputs["summary_stages"]
    return (inputs["summary_stage_source"] in ("explicit", "default")
            and type(stages) is list and bool(stages)
            and all(type(s) is dict and _positive(s.get("pressure"))
                    and _finite(s.get("temperature")) for s in stages))


def _same_error(model, target, error):
    # These are exact operands and the same arithmetic, not another tolerance.
    try:
        return (_finite(model) and _finite(target) and target != 0 and _finite(error)
                and (model - target) / target == error)
    except (OverflowError, ZeroDivisionError):
        return False


def _model_valid(key, value):
    return _finite(value) and (value >= 0 if key in ("rs", "gor") else value > 0)


def _aggregate(errors, check):
    if not errors and check is None:
        return "no_reported_comparison"
    if not errors or type(check) is not dict or not _finite(check.get("error")):
        return "mismatch"
    return "consistent" if max(errors, key=abs) == check["error"] else "mismatch"


def _series_review(key, inputs, raw, check, observation):
    lab = inputs[_SERIES[key]]
    rows = raw["series"][key]
    positive = {i for i, row in enumerate(lab) if _positive(row.get(key))}
    used, valid, errors, issues = set(), set(), [], []
    modes = {"rounded_pressure": 0, "at_saturation_fallback": 0, "ordered_pressure": 0}
    last = -1
    for pair in rows:
        i = pair["lab_index"]
        if type(i) is not int or i < 0 or i >= len(lab) or i <= last or i in used:
            issues.append("invalid_duplicate_or_out_of_order_lab_index")
            continue
        used.add(i)
        last = i
        target = lab[i].get(key)
        lp, mp, value, error = lab[i].get("pressure"), pair["model_pressure"], pair["model_value"], pair["error"]
        if not _same_error(value, target, error):
            issues.append("relative_error_mismatch")
            continue
        errors.append(error)
        mode = None
        if _positive(lp) and _positive(mp):
            if key == "mu_o" and lp == mp:
                mode = "ordered_pressure"
            elif key != "mu_o":
                if round(float(lp), 3) == round(float(mp), 3):
                    mode = "rounded_pressure"
                elif lp >= mp and mp == raw["scalar_models"].get("psat"):
                    mode = "at_saturation_fallback"
        if mode is None:
            issues.append("comparison_pressure_basis_mismatch")
            continue
        if i not in positive or not _model_valid(key, value):
            issues.append("invalid_relative_pair_value")
            continue
        valid.add(i)
        modes[mode] += 1
    aggregate = _aggregate(errors, check)
    if aggregate == "mismatch":
        issues.append("legacy_max_error_mismatch")
    if not lab and not rows and observation["comparison_result"] == "not_applicable":
        state = "not_applicable"
    elif issues:
        state = "inconsistent"
    elif not positive:
        state = "no_positive_targets"
    elif valid == positive:
        state = "complete_positive_targets"
    elif valid:
        state = "partial_positive_targets"
    else:
        state = "no_positive_pairs"
    return {"check": key, "state": state, "positive_target_count": len(positive),
            "paired_positive_count": len(valid), "unpaired_positive_indices": sorted(positive - valid),
            "actual_pair_count": len(rows), "basis_counts": modes, "legacy_aggregate": aggregate,
            "issues": sorted(set(issues))}


def _scalar_review(key, inputs, raw, check, observation):
    target = inputs[_SCALARS[key]]
    models = raw["scalar_models"]
    if observation["comparison_result"] == "not_applicable" and key not in models and check is None:
        return {"check": key, "state": "not_applicable", "legacy_aggregate": "no_reported_comparison"}
    if not _positive(target):
        return {"check": key, "state": "no_positive_targets", "legacy_aggregate": "not_verified"}
    if key != "psat" and inputs["dl"]:
        return {"check": key, "state": "inconsistent", "legacy_aggregate": "not_verified",
                "reason": "dl_path_selected"}
    if key != "psat" and not _stage_basis_valid(inputs):
        return {"check": key, "state": "inconsistent", "legacy_aggregate": "not_verified",
                "reason": "summary_separator_basis_unavailable"}
    if key not in models or check is None:
        return {"check": key, "state": "no_positive_pairs", "legacy_aggregate": "not_verified"}
    valid = _model_valid(key, models[key]) and _same_error(models[key], target, check.get("error"))
    return {"check": key, "state": "complete_positive_targets" if valid else "inconsistent",
            "legacy_aggregate": "consistent" if valid else "mismatch"}


def review(inputs, checks, observations, raw):
    """Reconcile the captured operands against the exact recorded input basis.

    The result reports positive-target coverage only. Zero, missing and invalid
    denominators remain explicit in the enclosing tuning observation. It does
    not assert independent EOS pairing, workbook completeness or authorization.
    """
    try:
        if raw == {"schema": SCHEMA, "state": "unavailable", "reason": "comparison_operands_unavailable"}:
            return {"state": "unavailable", "reason": raw["reason"]}
        if (type(raw) is not dict or set(raw) != {"schema", "state", "series", "scalar_models"}
                or raw["schema"] != SCHEMA or raw["state"] != "captured"
                or type(raw["series"]) is not dict or set(raw["series"]) != set(_SERIES)
                or type(raw["scalar_models"]) is not dict
                or not set(raw["scalar_models"]) <= set(_SCALARS)
                or not all(type(rows) is list and all(type(p) is dict and set(p) ==
                    {"lab_index", "model_pressure", "model_value", "error"} for p in rows)
                    for rows in raw["series"].values())):
            raise ValueError("invalid comparison operands")
        out = []
        for obs in observations:
            key = obs["check"]
            if key in _SERIES:
                out.append(_series_review(key, inputs, raw, checks.get(key), obs))
            else:
                out.append(_scalar_review(key, inputs, raw, checks.get(key), obs))
        return {"state": "captured", "scope": "actual_final_tuning_positive_target_coverage_only",
                "checks": out, "engineering_acceptance": "not_evaluated"}
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError, IndexError):
        return {"state": "unavailable", "reason": "invalid_comparison_operands"}
