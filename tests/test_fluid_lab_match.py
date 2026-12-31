"""Captured experiment pairing, basis, coverage and reproducible descriptive statistics."""
import hashlib
import json
import math
import sys
from dataclasses import asdict

import pytest

from arsnt.notebooks import qc_lib, runner
from arsnt.validators.fluid_lab_match import RULES, evaluate_lab_matches
from arsnt.validators.fluid_numeric import StoredValue


def payload():
    return {
        "schema": 1, "version_id": 7, "sample": "synthetic",
        "lab": {
            "cce": [{"pressure": 100.0002, "relative_volume": 1.0},
                    {"pressure": 200, "relative_volume": 2.0}],
            "dl": [{"pressure": 100, "bo": 1.2, "rs": 50, "oil_density": 800},
                   {"pressure": 10, "bo": 1.0, "rs": 0, "oil_density": 900}],
            "viscosity": [{"pressure": 100, "mu_o": 2.0}, {"pressure": 200, "mu_o": 4.0}],
        },
        "model": {
            "cce": [{"pressure": 200, "relative_volume": 1.8},
                    {"pressure": 100, "relative_volume": 1.2}],
            "dl_lab_steps": [{"pressure": 100, "bo_d": 1.3, "rs_d": 55, "oil_density": 810},
                             {"pressure": 10, "bo_d": 1.1, "rs_d": 5, "oil_density": 890}],
            "dl": [{"pressure": 100, "bo_d": 8.0, "rs_d": 900, "oil_density": 100}],
            "viscosity": [{"pressure": 100, "mu_o": 2.5}, {"pressure": 200, "mu_o": 3.5}],
        },
    }


def encode(p):
    return json.dumps(p).encode()


def eval_payload(p):
    return evaluate_lab_matches(7, encode(p))


def series(result, name, column):
    return next(s for s in result.series if (s.rule.lab_series, s.rule.lab_column) == (name, column))


def test_precise_source_digest_rounded_pair_and_metrics():
    p = payload()
    raw = encode(p)
    r = evaluate_lab_matches(7, raw)
    assert r.payload_sha256 == hashlib.sha256(raw).hexdigest()
    assert evaluate_lab_matches(7, raw + b"\n").payload_sha256 != r.payload_sha256
    assert (r.version_id, r.payload_schema, r.sample, r.unit_system, r.pressure_unit) == (
        7, 1, StoredValue("text", "synthetic"), "METRIC", "bar absolute")
    cce = series(r, "cce", "relative_volume")
    assert cce.state == "complete" and cce.rule.unit == "V/Vsat"
    assert len(cce.pairs) == 2
    a, b = cce.pairs
    assert a.lab.pointer == "/lab/cce/0" and a.model_candidates[0].pointer == "/model/cce/1"
    assert a.lab.pressure_bar == 100.0002 and a.model_candidates[0].pressure_bar == 100
    assert a.rounded_pressure_bar == 100
    assert a.residual == pytest.approx(0.2) and a.residual_pct == pytest.approx(20)
    assert b.residual == pytest.approx(-0.2) and b.residual_pct == pytest.approx(-10)
    s = cce.statistics
    assert (s.lab_count, s.matched_count, s.excluded_count, s.relative_count, s.relative_excluded_count) == (2, 2, 0, 2, 0)
    assert s.aare_pct == pytest.approx(15)
    assert s.rmse == pytest.approx(0.2)
    assert s.max_absolute_error == pytest.approx(0.2)
    assert s.mean_signed_error == pytest.approx(0)
    assert json.dumps(asdict(r), allow_nan=False) == json.dumps(asdict(evaluate_lab_matches(7, raw)), allow_nan=False)


def test_dl_uses_only_lab_step_simulation_zero_rs_absolute_only():
    r = eval_payload(payload())
    bo = series(r, "dl", "bo")
    rs = series(r, "dl", "rs")
    rho = series(r, "dl", "oil_density")
    mu = series(r, "viscosity", "mu_o")
    assert (bo.rule.unit, rs.rule.unit, rho.rule.unit, mu.rule.unit) == ("rm3/sm3", "sm3/sm3", "kg/m3", "cP")
    assert bo.pairs[0].model_candidates[0].pointer == "/model/dl_lab_steps/0"
    assert bo.pairs[0].residual == pytest.approx(0.1)
    assert rs.pairs[1].residual == 5 and rs.pairs[1].residual_pct is None
    assert rs.pairs[1].relative_reason == "zero_lab_denominator"
    assert rs.statistics.matched_count == 2 and rs.statistics.relative_count == 1
    assert rs.statistics.relative_excluded_count == 1 and rs.statistics.aare_pct == pytest.approx(10)
    assert rs.statistics.rmse == pytest.approx(5)
    assert rho.statistics.mean_signed_error == 0
    assert mu.statistics.mean_signed_error == 0
    assert all(rule.version == 1 for rule in RULES)


@pytest.mark.parametrize("missing", [None, []])
def test_dense_dl_is_never_fallback(missing):
    p = payload()
    p["model"]["dl_lab_steps"] = missing
    r = eval_payload(p)
    for name in ("bo", "rs", "oil_density"):
        s = series(r, "dl", name)
        assert s.state == "model_unavailable" and s.model_count == 0
        assert all(pair.reason == "model_series_unavailable" for pair in s.pairs)
        assert s.statistics.lab_count == 2 and s.statistics.matched_count == 0
        assert s.statistics.rmse is None and s.statistics.aare_pct is None
    # Legacy notebook still has its documented dense fallback. No legacy gate change.
    assert qc_lib.dl_model_rows(p) == p["model"]["dl"]


def test_unmatched_no_interpolation_or_saturated_fallback():
    p = payload()
    p["lab"]["dl"].append({"pressure": 150, "bo": 1.5, "rs": 60, "oil_density": 790})
    p["lab"]["cce"].append({"pressure": 100.0006, "relative_volume": 1.3})
    r = eval_payload(p)
    for name, col in (("dl", "bo"), ("cce", "relative_volume")):
        s = series(r, name, col)
        assert s.state == "partial"
        assert s.pairs[-1].reason == "no_rounded_pressure_match" and s.pairs[-1].residual is None
        assert s.statistics.excluded_count == 1


def test_duplicate_lab_or_model_buckets_are_explicit_not_overwritten():
    p = payload()
    p["lab"]["cce"].append({"pressure": 100.0004, "relative_volume": 1.5})
    p["model"]["cce"].append({"pressure": 200.0001, "relative_volume": 3})
    s = series(eval_payload(p), "cce", "relative_volume")
    assert s.state == "no_matches"
    assert [x.reason for x in s.pairs] == [
        "duplicate_rounded_lab_pressure", "duplicate_rounded_model_pressure", "duplicate_rounded_lab_pressure"]
    assert [m.pointer for m in s.pairs[1].model_candidates] == ["/model/cce/0", "/model/cce/2"]
    assert s.statistics.matched_count == 0 and s.statistics.excluded_count == 3


@pytest.mark.parametrize("bad,why", [
    (None, "missing"), ("bad", "nonnumeric"), (True, "nonnumeric"),
    (float("inf"), "nonfinite"), (float("nan"), "nonfinite"), (0, "bound_violation"), (-1, "bound_violation"),
])
def test_invalid_property_does_not_hide_other_dl_properties(bad, why):
    p = payload()
    p["lab"]["dl"][0]["bo"] = bad
    r = eval_payload(p)
    s = series(r, "dl", "bo")
    a = s.pairs[0]
    assert a.state == "invalid" and a.reason == "invalid_lab_value"
    assert a.lab.value_issue == why and a.lab.numeric_value is None
    assert s.state == "partial"
    assert s.statistics.matched_count == 1
    assert series(r, "dl", "oil_density").state == "complete"
    json.dumps(asdict(r), allow_nan=False)


def test_missing_model_value_invalid_lab_pressure_and_unlocatable_model_row():
    p = payload()
    p["model"]["dl_lab_steps"][0]["bo_d"] = None
    p["lab"]["dl"][1]["pressure"] = None
    r = eval_payload(p)
    s = series(r, "dl", "bo")
    assert s.pairs[0].reason == "invalid_model_value"
    assert s.pairs[0].model_candidates[0].value == StoredValue("null", "NULL")
    assert s.pairs[1].reason == "invalid_lab_pressure" and s.pairs[1].lab.pressure_issue == "missing"
    p["model"]["cce"].append({"pressure": "bad", "relative_volume": 3})
    r = eval_payload(p)
    s = series(r, "cce", "relative_volume")
    assert all(pair.reason == "invalid_model_pressure_population" for pair in s.pairs)
    assert s.invalid_model_pressures[0].pointer == "/model/cce/2"
    assert s.invalid_model_pressures[0].pressure_issue == "nonnumeric"


def test_extreme_finite_residuals_and_nonfinite_relative_metrics():
    p = payload()
    largest = sys.float_info.max
    p["lab"]["dl"][0]["rs"] = 1e-300
    p["model"]["dl_lab_steps"][0]["rs_d"] = largest
    p["model"]["dl_lab_steps"][1]["rs_d"] = largest
    r = eval_payload(p)
    s = series(r, "dl", "rs")
    assert s.statistics.rmse == largest and s.statistics.mean_signed_error == largest
    assert s.statistics.max_absolute_error == largest and s.statistics.aare_pct is None
    assert s.statistics.matched_count == 2 and s.statistics.relative_excluded_count == 2
    assert s.pairs[0].relative_reason == "nonfinite_relative_residual"
    assert s.pairs[1].relative_reason == "zero_lab_denominator"
    json.dumps(asdict(r), allow_nan=False)


def test_no_lab_rows_or_payload_has_no_fictitious_metrics():
    empty = evaluate_lab_matches(7, None)
    assert empty.source_state == "payload_unavailable" and empty.payload_sha256 is None
    assert all(s.state == "payload_unavailable" and not s.pairs and s.statistics.rmse is None for s in empty.series)
    p = payload()
    p["lab"] = {}
    r = eval_payload(p)
    assert all(s.state == "no_lab_rows" and s.statistics.lab_count == 0 and s.statistics.aare_pct is None for s in r.series)


@pytest.mark.parametrize("change", [
    {"schema": 2}, {"schema": True}, {"version_id": 8}, {"version_id": 7.0},
    {"lab": []}, {"model": "bad"}, {"lab": {"cce": [1]}},
    {"lab": {"cce": [{"pressure": []}]}}, {"lab": {"cce": [{"pressure": 10, "relative_volume": {}}]}},
    {"unit_system": "FIELD"}, {"pressure_reference": "gauge"}, {"sample": {"invalid": "sample"}},
])
def test_wrong_revision_schema_or_malformed_payload_rejected(change):
    p = {**payload(), **change}
    with pytest.raises((ValueError, TypeError)):
        eval_payload(p)


def test_original_bytes_required_and_duplicate_json_keys_refused():
    with pytest.raises(TypeError):
        evaluate_lab_matches(7, payload())
    with pytest.raises(ValueError, match="positive integer"):
        evaluate_lab_matches(True, None)
    with pytest.raises(ValueError, match="duplicate JSON"):
        evaluate_lab_matches(7, b'{"schema":1,"schema":1,"version_id":7,"lab":{},"model":{}}')


def test_actual_payload_writer_and_notebook_valid_pair_parity(tmp_path):
    p = payload()
    # Use the actual schema-1 artifact writer; the values are synthetic.
    path = runner.write_payload(tmp_path, dict(p, db_path="/not/needed/for/this/projection"))
    r = evaluate_lab_matches(7, path.read_bytes())
    cce = series(r, "cce", "relative_volume")
    frame = qc_lib.match_frame(p["lab"]["cce"], p["model"]["cce"], "relative_volume", "relative_volume")
    assert [x.residual_pct for x in cce.pairs] == pytest.approx(frame["error_pct"].tolist())
    assert r.payload_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()

def test_numeric_sample_identifier_preserved_without_guessing_type():
    p = payload()
    p["sample"] = 123
    assert eval_payload(p).sample == StoredValue("integer", "123")


def _checks(lab, model):
    from collections import defaultdict
    data = {"checks": {}, "lab": defaultdict(list, cce=lab), "model": defaultdict(list, cce=model)}
    return {f["check"]: f for f in qc_lib.match_checks(data)}["CCE relative volume"]


def test_the_report_compares_only_a_single_model_value_and_says_what_it_leaves_out():
    """#826: a second model value at nearly the same pressure replaced the first, -0.8% becoming +22%."""
    lab = [{"pressure": p, "v": v} for p, v in ((100.0, 1.23), (200.0, 1.0), (300.0, 0.0), (400.0, 0.9), (500.0, 0.8),
                                                (500.0, 0.81), (600.0, None))]
    model = [{"pressure": p, "v": v} for p, v in ((100.0, 1.22), (100.0001, 1.5), (300.0, 1.0), (400.0, 0.9),
                                                  (400.0002, 0.9), (500.0, 0.8))]
    df = qc_lib.match_frame(lab, model, "v", "v")
    assert df["pressure"].tolist() == [400.0] and df["error_pct"].tolist() == [0.0]       # the same value twice is one
    assert df.attrs["left_out"] == {"several model values at the pressure": 1, "no model value at the pressure": 1,
                                    "the lab value is zero": 1, "the lab repeats the pressure": 2}
    assert qc_lib.left_out(df).startswith("5 of 6 lab points not compared (")
    clean = qc_lib.match_frame(lab[:1], model[:1], "v", "v")
    assert clean["error_pct"].tolist() == pytest.approx([-0.8130081]) and qc_lib.left_out(clean) == ""


def test_the_lab_comparison_findings_keep_their_limit_and_name_what_was_left_out():
    row = lambda p, v: {"pressure": p, "relative_volume": v}  # noqa: E731
    f = _checks([row(100.0, 1.0)], [row(100.0, 1.03)])
    assert (f["status"], f["detail"]) == ("warn", "max error 3.00% (informational limit 2%)")
    f = _checks([row(100.0, 1.0), row(200.0, 1.0)], [row(100.0, 1.01)])
    assert f["status"] == "pass" and f["detail"].endswith("; 1 of 2 lab points not compared (no model value at the "
                                                          "pressure: 1)")
    f = _checks([row(100.0, 1.0)], [row(100.0, 1.0), row(100.0001, 1.5)])
    assert f["status"] == "n/a" and "1 of 1 lab points not compared" in f["detail"]
