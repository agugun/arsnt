"""#609: pressure and saturations against depth, per equilibration region.

A synthetic initial state of six active cells (one inactive) in two EQLNUM regions with known depths, thicknesses and
pore volumes; bins worked out by hand. Then the dataset passes the block through and `scope_gaps` names the
hydrostatic profile this state has no densities for (tests/test_init_hydrostatic.py has them).
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from arsnt import contract
from arsnt.core import db
from arsnt.deck import init_view as IV
from arsnt.deck.qc_data import read_workspace_init_qc_data
from tests.test_init_qc_dataset import _seed_validated_deck, _write_init_view

# the INIT's arrays over all seven cells (cell 3 inactive), the restart's over the six active ones
PORV = [10.0, 20.0, 0.0, 30.0, 40.0, 50.0, 60.0]
DEPTH = [1000.0, 1004.0, 1006.0, 1012.0, 2000.0, 2001.0, 2030.0]
DZ = [4.0, 4.0, 4.0, 6.0, 10.0, 10.0, 10.0]
EQLNUM = [1, 1, 1, 1, 2, 2, 2]
ACTIVE_STATE = {
    "PRESSURE": [100.0, 101.0, 103.0, 200.0, 201.0, 210.0],
    "SWAT": [0.2, 0.4, 1.0, 0.1, 0.3, 1.0],
    "SGAS": [0.1, 0.0, 0.0, 0.5, 0.0, 0.0],
}
CONTACTS = [{"eqlnum": 1, "datum_depth": 1000.0, "datum_pressure": 100.0, "owc_depth": 1010.0, "goc_depth": None}]


def _state(*, rporv=None, drop=(), static_drop=()):
    st = {k: np.asarray(v, dtype=float) for k, v in ACTIVE_STATE.items() if k not in drop}
    if rporv is not None:
        st["RPORV"] = np.asarray(rporv, dtype=float)
    sta = {k: np.asarray(v, dtype=float) for k, v in
           {"PORV": PORV, "DEPTH": DEPTH, "DZ": DZ, "EQLNUM": EQLNUM}.items() if k not in static_drop}
    return {"state": st, "static": sta, "units": {"FPR": "BARSA"}}


def test_each_region_is_binned_by_its_median_thickness():
    out = IV.depth_profiles(_state(), CONTACTS)
    assert out["status"] == "available" and out["pore_volume"] == "PORV" and out["judged"] is False
    assert out["quantities"] == ["PRESSURE", "SWAT", "SGAS", "SOIL"] and out["units"]["pressure"] == "BARSA"
    assert [r["hydrostatic"]["status"] for r in out["regions"]] == ["not_available"] * 2
    r1, r2 = out["regions"]
    # region 1: active cells at 1000, 1004, 1012 (DZ 4, 4, 6, median 4); bins from 1000: [1000,1004) [1004,1008)
    # [1012,1016); the empty [1008,1012) is left out
    assert r1["eqlnum"] == 1 and r1["cells"] == 3 and r1["bin_thickness"] == 4.0
    assert [(b["top"], b["bottom"], b["cells"]) for b in r1["bins"]] == [
        (1000.0, 1004.0, 1), (1004.0, 1008.0, 1), (1012.0, 1016.0, 1)]
    assert r1["contacts"] == {"datum_depth": 1000.0, "datum_pressure": 100.0, "owc_depth": 1010.0, "goc_depth": None}
    # region 2: 2000, 2001, 2030, median DZ 10: [2000,2010) holds two, [2030,2040) one
    assert r2["bin_thickness"] == 10.0 and [b["cells"] for b in r2["bins"]] == [2, 1]
    assert r2["contacts"] is None and "no contacts" in r2["contacts_reason"]
    b = r2["bins"][0]
    assert b["pore_volume"] == 90.0                                   # PORV 40 + 50
    assert b["PRESSURE"]["min"] == 200.0 and b["PRESSURE"]["max"] == 201.0
    assert b["PRESSURE"]["pv_mean"] == pytest.approx((40 * 200 + 50 * 201) / 90)
    assert b["SWAT"]["pv_mean"] == pytest.approx((40 * 0.1 + 50 * 0.3) / 90)
    assert b["SOIL"]["pv_mean"] == pytest.approx((40 * 0.4 + 50 * 0.7) / 90)    # 1 - SWAT - SGAS
    assert b["SOIL"]["non_finite"] == 0


def test_rporv_is_the_pore_volume_when_flow_writes_it():
    out = IV.depth_profiles(_state(rporv=[11, 21, 31, 41, 51, 61]), CONTACTS)
    assert out["pore_volume"] == "RPORV"
    b = out["regions"][1]["bins"][0]
    assert b["pore_volume"] == 92.0 and b["PRESSURE"]["pv_mean"] == pytest.approx((41 * 200 + 51 * 201) / 92)


def test_no_eqlnum_is_one_region_and_no_sgas_counts_zero():
    out = IV.depth_profiles(_state(drop=("SGAS",), static_drop=("EQLNUM",)), [])
    assert [r["eqlnum"] for r in out["regions"]] == [1] and out["quantities"] == ["PRESSURE", "SWAT", "SOIL"]
    r = out["regions"][0]
    assert r["cells"] == 6 and r["bin_thickness"] == 8.0                 # median of 4, 4, 6, 10, 10, 10 = 8
    first = r["bins"][0]
    assert first["SOIL"]["max"] == pytest.approx(0.8)


def test_without_dz_a_region_says_so():
    out = IV.depth_profiles(_state(static_drop=("DZ",)), CONTACTS)
    assert all(r["status"] == "not_available" and "DZ" in r["reason"] and r["bins"] == [] for r in out["regions"])


def test_without_depth_nothing_is_profiled():
    out = IV.depth_profiles(_state(static_drop=("DEPTH",)), CONTACTS)
    assert out["status"] == "not_available"


def test_a_value_that_isn_t_finite_is_counted_not_averaged():
    s = _state()
    s["state"]["PRESSURE"][0] = np.nan
    b = IV.depth_profiles(s, CONTACTS)["regions"][0]["bins"][0]
    assert b["PRESSURE"] == {"min": None, "max": None, "pv_mean": None, "non_finite": 1}


# ---- the dataset

def _dataset(cfg, block):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
    _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id)
    view = cfg.file_store / "init_views" / f"SYNTH_DECK_deck{deck_id}" / "init_view.json"
    data = json.loads(view.read_text())
    if block is not None:
        data["depth_profiles"] = block
    view.write_text(json.dumps(data, indent=1))
    return read_workspace_init_qc_data(cfg, deck_id)


def test_the_dataset_passes_the_profiles_through(cfg):
    block = json.loads(json.dumps(IV.depth_profiles(_state(), CONTACTS)))
    ds = _dataset(cfg, block)
    assert ds["depth_profiles"] == block and "depth_profiles" not in ds["init_view"]
    assert "pressure_saturation_depth_profiles_not_extracted" not in ds["scope_gaps"]
    assert "hydrostatic_profile_not_computed" in ds["scope_gaps"]


def test_a_view_made_before_609_says_so(cfg):
    ds = _dataset(cfg, None)
    assert ds["depth_profiles"]["status"] == "not_available" and "#609" in ds["depth_profiles"]["reason"]
    assert "pressure_saturation_depth_profiles_not_extracted" in ds["scope_gaps"]


def test_the_contract_declares_it():
    assert "depth_profiles" in contract.COMMANDS["deck qc-data"]["json"]


# ---- real OPM Flow (CI)

def test_spe1_s_profile(tmp_path):
    """SPE1 initialised by OPM Flow: one region, binned by its median DZ, pressure rising with depth in the bins."""
    import shutil
    from pathlib import Path
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    deck = Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA"
    IV._run(deck, tmp_path / "init", flow, 600)
    s = IV.initial_state(tmp_path / "init")
    out = IV.depth_profiles(s, [                                        # SPE1's own EQUIL record
        {"eqlnum": 1, "datum_depth": 8400.0, "datum_pressure": 4800.0, "owc_depth": 8450.0,
                                 "goc_depth": 8300.0}])
    assert out["status"] == "available" and out["pore_volume"] == "RPORV"
    (r,) = out["regions"]
    assert r["status"] == "available" and r["bin_thickness"] > 0 and r["contacts"]["datum_depth"] == 8400.0
    assert sum(b["cells"] for b in r["bins"]) == r["cells"] == s["state"]["PRESSURE"].size
    means = [b["PRESSURE"]["pv_mean"] for b in r["bins"]]
    assert means == sorted(means)                                       # deeper bins, higher pressure
