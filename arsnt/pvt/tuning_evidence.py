"""Versioned observation of the existing PVT tuning comparison (D4).

This is not a repeat of EOS calculations, an approved fit policy or a trusted
input/decision record. It captures the reported maximum signed fractional
errors and the actual tolerance configuration at tuning time.
"""
from __future__ import annotations

import hashlib
import json
import math

from . import tuning_pairs

SCHEMA = "arsnt.fluid_tuning_observation.v1"
SCHEMA_V2 = "arsnt.fluid_tuning_observation.v2"
_KEYS = ("psat", "bo", "rs", "gor", "bo_fb", "mu_o")
_TOL = {"psat": "psat", "bo": "bo", "rs": "rs", "gor": "gor", "bo_fb": "bo", "mu_o": "mu_o"}


def _number(value):
    if type(value) not in (float, int):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _positive(value):
    return _number(value) and value > 0


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def _row_targets(rows, column):
    """Count potential relative-error targets, without claiming model pairing."""
    values = [row.get(column) for row in rows]
    return {
        "rows": len(rows), "positive_targets": sum(_positive(v) for v in values),
        "zero_targets": sum(_number(v) and v == 0 for v in values),
        "missing_targets": sum(v is None for v in values),
        "invalid_targets": sum(v is not None and not (_number(v) and v >= 0) for v in values),
    }


def capture(*, psat_lab, lab_dl, lab_viscosity, measured_gor, measured_bo,
            summary_stages, stage_source, tolerances, checks, regress_dl, recombine, comparison_capture=None):
    """Capture actual arguments and reported check results, not invented pairs.

    A noncanonical record cannot be persisted as checked evidence. Return an
    explicit unavailable state rather than disrupting historical tuning behavior.
    """
    schema = SCHEMA if comparison_capture is None else SCHEMA_V2
    try:
        # No defaults are applied here: the caller supplies the actual copied
        # effective configuration, including any custom GOR tolerance.
        dl, viscosity = lab_dl or [], lab_viscosity or []
        inputs = {"psat_lab": psat_lab, "dl": dl, "viscosity": viscosity,
                  "measured_gor": measured_gor, "measured_bo": measured_bo,
                  "summary_stages": summary_stages, "summary_stage_source": stage_source,
                  "regress_dl": regress_dl, "recombine": recombine}
        if schema == SCHEMA_V2:
            # NeqSim/JPype can return JSON-serializable float subclasses.
            # Evaluate exactly the detached JSON values that read_stored will
            # replay, rather than mixing JVM/Python runtime numeric types.
            inputs, tolerances, checks, comparison_capture = json.loads(json.dumps(
                [inputs, tolerances, checks, comparison_capture], allow_nan=False))
            dl, viscosity = inputs["dl"], inputs["viscosity"]
            psat_lab = inputs["psat_lab"]
            measured_gor, measured_bo = inputs["measured_gor"], inputs["measured_bo"]
        targets = {
            "psat": (True, _positive(psat_lab), "required_saturation_pressure", None),
            "bo": (bool(dl), False, "dl_not_supplied", _row_targets(dl, "bo")),
            "rs": (bool(dl), False, "dl_not_supplied", _row_targets(dl, "rs")),
            "gor": (not dl and measured_gor is not None, _positive(measured_gor),
                    "dl_path_selected" if dl else "summary_gor_not_supplied", None),
            "bo_fb": (not dl and measured_bo is not None, _positive(measured_bo),
                      "dl_path_selected" if dl else "summary_bo_not_supplied", None),
            "mu_o": (bool(viscosity), False, "viscosity_not_supplied", _row_targets(viscosity, "mu_o")),
        }
        observations = []
        for key in _KEYS:
            applies, valid, absent, counts = targets[key]
            if counts is not None:
                valid = counts["positive_targets"] > 0
            tol_key = "rs" if key == "gor" and "gor" not in tolerances else _TOL[key]
            threshold = tolerances.get(tol_key)
            check = checks.get(key)
            result, reason = "not_evaluated", "reported_check_unavailable"
            if not applies:
                if check is None:
                    result, reason = "not_applicable", absent
                else:
                    reason = "unexpected_reported_check"
            elif not valid:
                reason = "no_positive_relative_error_target"
            elif not _number(threshold) or threshold < 0:
                reason = "configured_tolerance_invalid_or_missing"
            elif check is not None:
                error = check.get("error")
                reported_tol = check.get("tolerance")
                reported_pass = check.get("passed")
                if (not _number(error) or not _number(reported_tol) or
                        reported_tol != threshold or type(reported_pass) is not bool):
                    reason = "reported_check_invalid_or_tolerance_mismatch"
                else:
                    compared = abs(error) <= threshold
                    if compared != reported_pass:
                        reason = "reported_comparison_inconsistent"
                    else:
                        result = "pass" if compared else "fail"
                        reason = "reported_error_within_tolerance" if compared else "reported_error_outside_tolerance"
            observations.append({"check": key, "applicable_target": applies, "input_counts": counts,
                                 "tolerance_config_key": tol_key, "configured_tolerance": threshold,
                                 "reported_check": check, "comparison_result": result, "reason": reason})
        body = {
            "schema": schema, "capture_state": "recorded", "inputs": inputs,
            "configured_tolerances": tolerances, "reported_checks": checks, "observations": observations,
            "unit_system": "METRIC", "pressure_unit": "bar absolute", "error_unit": "fraction",
            "basis": {"psat": "saturation pressure", "bo": "DL residual oil",
                      "rs": "DL ideal gas at standard conditions / residual oil",
                      "gor": "separator train gas / stock tank oil", "bo_fb": "separator train Bo at Pb",
                      "mu_o": "reservoir-fluid oil viscosity"},
            "scope": "reported_tuning_comparisons_only",
            "not_evaluated": ["raw_workbook_provenance", "sample_compatibility", "pair_completeness",
                              "independent_eos_reproduction", "cce_fit_threshold", "dl_density_fit_threshold",
                              "deck_table_equivalence", "engineering_acceptance"],
            "engineering_acceptance": "not_evaluated",
        }
        if comparison_capture is not None:
            body["comparison_capture"] = comparison_capture
            body["pair_coverage"] = tuning_pairs.review(inputs, checks, observations, comparison_capture)
        # Detach the record from mutable caller data and bind a canonical digest.
        digest = _digest(body)
        return {**json.loads(json.dumps(body, allow_nan=False)), "sha256": digest}
    except (TypeError, ValueError, OverflowError, AttributeError):
        return {"schema": schema, "capture_state": "unavailable",
                "reason": "noncanonical_tuning_input_or_result", "engineering_acceptance": "not_evaluated"}


def read_stored(spec):
    """Historical specs never acquire fabricated tune-time evidence."""
    if not isinstance(spec, dict) or "tuning_evidence" not in spec:
        return {"schema": SCHEMA, "capture_state": "unavailable", "reason": "tune_time_capture_missing",
                "engineering_acceptance": "not_evaluated"}
    record = spec["tuning_evidence"]
    try:
        if isinstance(record, dict) and record.get("schema") in (SCHEMA, SCHEMA_V2):
            schema = record["schema"]
            if record.get("capture_state") == "unavailable":
                if record == {"schema": schema, "capture_state": "unavailable",
                              "reason": "noncanonical_tuning_input_or_result",
                              "engineering_acceptance": "not_evaluated"}:
                    return dict(record)
            elif record.get("capture_state") == "recorded":
                body = {k: v for k, v in record.items() if k != "sha256"}
                # Replay the source-defined applicability, tolerance and pair
                # review from captured operands. A re-hashed false observation
                # must not be treated as semantically consistent.
                inputs = body["inputs"]
                replay = capture(
                    psat_lab=inputs["psat_lab"], lab_dl=inputs["dl"], lab_viscosity=inputs["viscosity"],
                    measured_gor=inputs["measured_gor"], measured_bo=inputs["measured_bo"],
                    summary_stages=inputs["summary_stages"], stage_source=inputs["summary_stage_source"],
                    tolerances=body["configured_tolerances"], checks=body["reported_checks"],
                    regress_dl=inputs["regress_dl"], recombine=inputs["recombine"],
                    comparison_capture=body["comparison_capture"] if schema == SCHEMA_V2 else None,
                )
                if (record.get("sha256") == _digest(body)
                        and _digest(record) == _digest(replay)
                        and _digest(body["reported_checks"]) == _digest(spec.get("checks"))):
                    # Cross-check the existing Psat report where stored, without
                    # manufacturing it for standalone or historical captures.
                    psat = spec.get("psat_tuning")
                    if schema == SCHEMA_V2 and psat is not None and body["comparison_capture"]["state"] == "captured":
                        if (psat.get("psat_after") != body["comparison_capture"]["scalar_models"].get("psat")
                                or psat.get("psat_error_after") != body["reported_checks"].get("psat", {}).get("error")):
                            raise ValueError("stored saturation report disagrees")
                    if schema == SCHEMA_V2 and "separator_stages" in spec:
                        saved_stages = spec["separator_stages"]
                        stage_source = inputs["summary_stage_source"]
                        if (stage_source == "explicit" and saved_stages != inputs["summary_stages"]
                                or stage_source == "default" and saved_stages):
                            raise ValueError("stored separator basis disagrees")
                    return json.loads(json.dumps(record, allow_nan=False))
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        pass
    return {"schema": SCHEMA, "capture_state": "unavailable", "reason": "invalid_or_inconsistent_capture",
            "engineering_acceptance": "not_evaluated"}


def read_pair_coverage(spec):
    """Read verified semantic pair observations, without a historical backfill."""
    record = read_stored(spec)
    if record["capture_state"] != "recorded":
        return {"state": "unavailable", "reason": record["reason"]}
    if record["schema"] == SCHEMA:
        return {"state": "unavailable", "reason": "historical_tune_time_pair_capture_missing"}
    return record["pair_coverage"]
