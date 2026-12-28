"""D4 captures actual tolerance observations; no EOS run or acceptance claim."""
from copy import deepcopy
import json

import pytest

from arsnt.core import db, models
from arsnt.pvt import tuning_evidence as evidence


def check(error, tolerance, passed=None):
    return dict(error=error, tolerance=tolerance,
                passed=abs(error) <= tolerance if passed is None else passed)


def capture(**kwargs):
    args = dict(psat_lab=150, lab_dl=None, lab_viscosity=None, measured_gor=None,
                measured_bo=None, summary_stages=None, stage_source="not_used",
                tolerances={"psat": .02, "bo": .02, "rs": .03, "mu_o": .1},
                checks={"psat": check(.02, .02)}, regress_dl=True, recombine=True)
    return evidence.capture(**{**args, **kwargs})


def observations(record):
    return {o["check"]: o for o in record["observations"]}


@pytest.mark.parametrize("error,expected", [(0, "pass"), (.02, "pass"), (-.02, "pass"),
                                              (.020001, "fail"), (-.021, "fail")])
def test_inclusive_signed_error_against_captured_config(error, expected):
    r = capture(checks={"psat": check(error, .02)})
    o = observations(r)
    assert o["psat"]["comparison_result"] == expected
    assert o["psat"]["reported_check"]["error"] == error
    assert o["psat"]["configured_tolerance"] == .02
    assert all(o[k]["comparison_result"] == "not_applicable" for k in o if k != "psat")
    assert r["engineering_acceptance"] == "not_evaluated"
    assert r["error_unit"] == "fraction"
    assert r["pressure_unit"] == "bar absolute"
    assert "cce_fit_threshold" in r["not_evaluated"] and "dl_density_fit_threshold" in r["not_evaluated"]


def test_dl_selected_even_if_summary_measurements_present_and_zero_denominator_visible():
    dl = [{"pressure": 100, "rs": 10, "bo": 1.2}, {"pressure": 50, "rs": 0, "bo": None},
          {"pressure": 20, "rs": -1, "bo": "invalid"}]
    r = capture(lab_dl=dl, measured_gor=100, measured_bo=1.2,
                checks={"psat": check(0, .02), "bo": check(-.035, .02), "rs": check(.01, .03)})
    o = observations(r)
    assert o["bo"]["comparison_result"] == "fail"
    assert o["rs"]["comparison_result"] == "pass"
    assert o["rs"]["input_counts"] == dict(rows=3, positive_targets=1, zero_targets=1,
                                           missing_targets=0, invalid_targets=1)
    assert o["bo"]["input_counts"]["missing_targets"] == 1
    assert o["gor"]["reason"] == o["bo_fb"]["reason"] == "dl_path_selected"
    assert "pair_completeness" in r["not_evaluated"]
    assert r["inputs"]["dl"] == dl


@pytest.mark.parametrize("gor_config", [None, .07])
def test_no_dl_summary_tolerances_and_actual_separator_stages(gor_config):
    tol = {"psat": .005, "bo": .04, "rs": .03, "mu_o": .12}
    if gor_config is not None:
        tol["gor"] = gor_config
    stages = [{"pressure": 30., "temperature": 40.}, {"pressure": 1.01325, "temperature": 15.56}]
    threshold = tol.get("gor", tol["rs"])
    checks = {"psat": check(0, .005), "gor": check(.045, threshold), "bo_fb": check(-.04, .04)}
    r = capture(tolerances=tol, measured_gor=100, measured_bo=1.2, summary_stages=stages,
                stage_source="default", checks=checks)
    o = observations(r)
    assert o["gor"]["tolerance_config_key"] == ("rs" if gor_config is None else "gor")
    assert o["gor"]["comparison_result"] == ("fail" if gor_config is None else "pass")
    assert o["bo_fb"]["comparison_result"] == "pass"
    assert o["bo"]["comparison_result"] == "not_applicable"
    assert r["inputs"]["summary_stages"] == stages
    assert r["inputs"]["summary_stage_source"] == "default"
    assert r["configured_tolerances"] == tol


@pytest.mark.parametrize("target", [0, -1, True, "0"])
def test_invalid_target_is_not_optional_or_pass(target):
    r = capture(lab_dl=[{"pressure": 100, "rs": target, "bo": None}],
                lab_viscosity=[{"pressure": 100, "mu_o": target}], measured_gor=0)
    o = observations(r)
    assert o["rs"]["comparison_result"] == o["mu_o"]["comparison_result"] == "not_evaluated"
    assert o["rs"]["reason"] == "no_positive_relative_error_target"
    assert o["gor"]["reason"] == "dl_path_selected"
    assert observations(capture(measured_gor=target))["gor"]["comparison_result"] == "not_evaluated"


@pytest.mark.parametrize("bad,reason", [(None, "reported_check_unavailable"),
    (check(.01, .03), "reported_check_invalid_or_tolerance_mismatch"),
    (check(.01, .02, False), "reported_comparison_inconsistent"),
    ({"error": True, "tolerance": .02, "passed": True}, "reported_check_invalid_or_tolerance_mismatch")])
def test_missing_or_inconsistent_report_never_passes(bad, reason):
    r = capture(checks={} if bad is None else {"psat": bad})
    assert observations(r)["psat"]["comparison_result"] == "not_evaluated"
    assert observations(r)["psat"]["reason"] == reason


def test_missing_tolerance_does_not_use_present_day_defaults():
    o = observations(capture(tolerances={}))["psat"]
    assert o["comparison_result"] == "not_evaluated"
    assert o["reason"] == "configured_tolerance_invalid_or_missing"


def test_viscosity_report_and_noncanonical_evidence():
    r = capture(lab_viscosity=[{"pressure": 100, "mu_o": 2}],
                checks={"psat": check(0, .02), "mu_o": check(-.1, .1)})
    assert observations(r)["mu_o"]["comparison_result"] == "pass"
    assert capture(psat_lab=float("nan"))["capture_state"] == "unavailable"
    assert capture(checks={"psat": check(float("inf"), .02)})["capture_state"] == "unavailable"


def test_digest_detached_and_read_stored_detects_drift(cfg):
    dl = [{"pressure": 100, "bo": 1.2, "rs": 10}]
    checks = {"psat": check(0, .02), "bo": check(.01, .02), "rs": check(.02, .03)}
    r = capture(lab_dl=dl, checks=checks)
    assert r == capture(lab_dl=dl, checks=checks)
    assert capture(lab_dl=dl, checks=checks, regress_dl=False)["sha256"] != r["sha256"]
    assert capture(lab_dl=dl, checks=checks, tolerances={"psat": .02, "bo": .02, "rs": .03,
                                                        "mu_o": .2})["sha256"] != r["sha256"]
    dl[0]["rs"] = 20
    assert r["inputs"]["dl"][0]["rs"] == 10
    assert r["sha256"] != capture(lab_dl=dl, checks=checks)["sha256"]
    spec = {"checks": checks, "tuning_evidence": r}
    con = db.connect(cfg.database)
    try:
        vid = models.create_version(con, "fluid", "tuning", {"unit_system": "METRIC",
            "phases": "OIL,GAS", "spec_json": spec})["version_id"]
        stored = models.header(con, "fluid", vid)["spec_json"]
        assert evidence.read_stored(stored) == r
        modified = deepcopy(stored)
        modified["tuning_evidence"]["inputs"]["psat_lab"] = 200
        assert evidence.read_stored(modified)["reason"] == "invalid_or_inconsistent_capture"
        modified = deepcopy(stored)
        modified["checks"]["psat"]["error"] = .03
        assert evidence.read_stored(modified)["reason"] == "invalid_or_inconsistent_capture"
        assert evidence.read_stored({"checks": checks})["reason"] == "tune_time_capture_missing"
        assert json.dumps(r, allow_nan=False)
    finally:
        con.close()
