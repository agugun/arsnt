"""Pure-stdlib unit tests for M4.13 operational controls and history alignment diagnostics (#612 / #442)."""
from __future__ import annotations

import pytest

from arsnt.validators.sim_m4_diagnostics import (
    evaluate_history_alignment,
    evaluate_operational_controls,
)


def test_operational_controls_met_shortfall_bhp_limit_and_not_tested():
    events = [
        {"well_name": "P1", "event_date": "2025-01-01", "control": "ORAT", "oil_rate": 100.0, "bhp": 150.0},
        {"well_name": "P2", "event_date": "2025-01-01", "control": "ORAT", "oil_rate": 200.0, "bhp": 120.0},
        {"well_name": "P3", "event_date": "2025-01-01", "control": "ORAT", "oil_rate": 150.0, "bhp": 100.0},
        {"well_name": "P4", "event_date": "2025-01-01", "control": "ORAT", "oil_rate": 100.0, "bhp": 100.0},
    ]
    series = {
        "WOPR:P1": {"time_days": [0.0, 30.0], "values": [0.0, 99.0]},
        "WBHP:P1": {"time_days": [0.0, 30.0], "values": [220.0, 210.0]},
        "WOPR:P2": {"time_days": [0.0, 30.0], "values": [0.0, 140.0]},
        "WBHP:P2": {"time_days": [0.0, 30.0], "values": [180.0, 120.5]},
        "WOPR:P3": {"time_days": [0.0, 30.0], "values": [0.0, 100.0]},
        "WBHP:P3": {"time_days": [0.0, 30.0], "values": [200.0, 195.0]},
        # P4 missing WOPR:P4 -> not_tested
    }

    res = evaluate_operational_controls(events, series)
    assert res["status"] == "partial"
    assert res["counts"] == {"met": 1, "shortfall_info": 1, "bhp_limit_reached": 1, "not_tested": 1}
    by_well = {w["well_name"]: w for w in res["wells"]}
    assert by_well["P1"]["status"] == "met"
    assert by_well["P2"]["status"] == "bhp_limit_reached"
    assert by_well["P3"]["status"] == "shortfall_info"
    assert "not an error" in by_well["P3"]["detail"]
    assert by_well["P4"]["status"] == "not_tested"


def test_operational_controls_empty_returns_not_available():
    res = evaluate_operational_controls([], {})
    assert res["status"] == "not_available"
    assert res["wells"] == []


def test_history_alignment_exact_timestamps_metrics_and_roles():
    series = {
        "WOPRH:P1": {"time_days": [10.0, 20.0, 30.0, 40.0], "values": [100.0, 100.0, 100.0, 100.0]},
        "WOPR:P1": {"time_days": [10.0, 20.0, 30.0], "values": [102.0, 98.0, 100.0]},
        "WBHPH:P1": {"time_days": [10.0, 20.0], "values": [200.0, 190.0]},
        "WBHP:P1": {"time_days": [10.0, 20.0], "values": [205.0, 195.0]},
    }
    res = evaluate_history_alignment(series)
    assert res["status"] == "available"
    assert res["counts"] == {"pairs": 2, "independent_observations": 1, "imposed_controls": 1}

    by_obs = {p["observed_vector"]: p for p in res["pairs"]}
    wopr = by_obs["WOPRH:P1"]
    assert wopr["role"] == "imposed_control_or_rate"
    assert wopr["n_points"] == 3
    assert wopr["coverage_pct"] == pytest.approx(75.0)
    assert wopr["bias"] == pytest.approx(0.0)
    assert wopr["mae"] == pytest.approx(4.0 / 3.0)

    wbhp = by_obs["WBHPH:P1"]
    assert wbhp["role"] == "independent_observation"
    assert wbhp["n_points"] == 2
    assert wbhp["coverage_pct"] == pytest.approx(100.0)
    assert wbhp["bias"] == pytest.approx(5.0)
    assert wbhp["rmse"] == pytest.approx(5.0)
    assert wbhp["mae"] == pytest.approx(5.0)


def test_history_alignment_no_pairs_returns_not_available():
    res = evaluate_history_alignment({"FOPR": {"time_days": [0.0, 30.0], "values": [0.0, 500.0]}})
    assert res["status"] == "not_available"
    assert res["pairs"] == []
