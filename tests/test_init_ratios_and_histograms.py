"""#743: Rs and Rv against depth, and how the initial saturations are distributed, per equilibration region.

The synthetic state of test_init_depth_profiles (six active cells, two regions), its values worked out by hand.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from arsnt import contract
from arsnt.deck import init_view as IV
from arsnt.deck.qc_data import read_workspace_init_qc_data
from arsnt.core import db
from tests.test_init_depth_profiles import CONTACTS, _state
from tests.test_init_qc_dataset import _seed_validated_deck, _write_init_view

RS = [50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
RV = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]


def _with(system="METRIC", static_drop=(), **arrays):
    s = _state(static_drop=static_drop)
    s["state"].update({k: np.asarray(v, dtype=float) for k, v in arrays.items()})
    s["unit_system"] = system
    return s


# ---- Rs and Rv by depth

def test_rs_is_over_cells_with_oil_and_rv_over_cells_with_free_gas():
    out = IV.depth_profiles(_with(RS=RS, RV=RV), CONTACTS)
    assert out["quantities"] == ["PRESSURE", "SWAT", "SGAS", "SOIL"]            # unchanged: Studio draws from it
    assert out["ratio_quantities"] == ["RS", "RV"] and out["ratios_not_available"] == {}
    assert out["units"] == {"pressure": "BARSA", "RS": "sm3/sm3", "RV": "sm3/sm3"}
    r1, r2 = out["regions"]
    # region 1's last cell is all water: neither ratio
    empty = {"min": None, "max": None, "pv_mean": None, "non_finite": 0, "phase_absent": 1, "phase_unknown": 0}
    assert r1["bins"][2]["RS"] == empty and r1["bins"][2]["RV"] == empty
    # region 2's first bin: two cells with oil (PORV 40, 50), only the first with gas
    b = r2["bins"][0]
    assert (b["RS"]["min"], b["RS"]["max"], b["RS"]["phase_absent"]) == (80.0, 90.0, 0)
    assert b["RS"]["pv_mean"] == pytest.approx((40 * 80 + 50 * 90) / 90)
    assert (b["RV"]["min"], b["RV"]["max"], b["RV"]["pv_mean"], b["RV"]["phase_absent"]) == (0.4, 0.4, 0.4, 1)


def test_field_units_and_an_unknown_system():
    assert IV.depth_profiles(_with("FIELD", RS=RS, RV=RV), [])["units"]["RS"] == "Mscf/stb"
    assert IV.depth_profiles(_with("FIELD", RS=RS, RV=RV), [])["units"]["RV"] == "stb/Mscf"
    assert IV.depth_profiles(_with(None, RS=RS), [])["units"]["RS"] is None


def test_a_ratio_flow_didn_t_write_says_so():
    out = IV.depth_profiles(_with(RS=RS), CONTACTS)
    assert out["ratio_quantities"] == ["RS"] and "no RV" in out["ratios_not_available"]["RV"]
    assert "RV" not in out["regions"][0]["bins"][0] and "RV" not in out["units"]


def test_a_ratio_needs_its_phase_s_saturation():
    s = _with(RS=RS, RV=RV)
    del s["state"]["SGAS"]
    out = IV.depth_profiles(s, CONTACTS)
    assert out["ratio_quantities"] == ["RS"] and "free gas" in out["ratios_not_available"]["RV"]


def test_a_phase_within_the_tolerance_is_absent_and_unknown_is_counted_apart():
    s = _with(RS=RS, RV=RV, SGAS=[1e-7, 1e-5, 0.0, np.nan, 0.0, 0.0])
    r1, r2 = IV.depth_profiles(s, CONTACTS)["regions"]
    assert r1["bins"][0]["RV"]["phase_absent"] == 1                            # 1e-7: rounding
    assert r1["bins"][1]["RV"]["phase_absent"] == 0 and r1["bins"][1]["RV"]["pv_mean"] == 0.2    # 1e-5: gas
    assert (r2["bins"][0]["RV"]["phase_unknown"], r2["bins"][0]["RV"]["phase_absent"]) == (1, 1)


# ---- saturation histograms

def _closes(region):
    for h in region["saturations"].values():
        apart = [h[k] for k in ("below_0", "above_1", "non_finite")]
        assert sum(h["cells"]) + sum(a["cells"] for a in apart) == region["cells"]
        assert sum(h["pore_volume"]) + sum(a["pore_volume"] for a in apart) == pytest.approx(region["pore_volume"])


def _filled(h):
    return {i: (c, p) for i, (c, p) in enumerate(zip(h["cells"], h["pore_volume"])) if c}


def test_histograms_by_cells_and_pore_volume():
    out = IV.saturation_distributions(_with(SWAT=[0.22, 0.42, 1.0, 0.12, 0.32, 1.0]))
    assert out["status"] == "available" and out["judged"] is False and out["pore_volume"] == "PORV"
    assert out["quantities"] == ["SWAT", "SGAS", "SOIL"] and out["saturation_tolerance"] == 1e-6
    assert len(out["edges"]) == 21 and (out["edges"][0], out["edges"][-1]) == (0.0, 1.0)
    r1, r2 = out["regions"]
    assert (r1["eqlnum"], r1["cells"], r1["pore_volume"]) == (1, 3, 60.0)
    assert _filled(r1["saturations"]["SWAT"]) == {4: (1, 10.0), 8: (1, 20.0), 19: (1, 30.0)}     # 1 in the last bin
    assert _filled(r2["saturations"]["SWAT"]) == {2: (1, 40.0), 6: (1, 50.0), 19: (1, 60.0)}
    # SOIL: 0.38 and 0.68 in region 2, 0 in the water cell
    assert _filled(r2["saturations"]["SOIL"]) == {0: (1, 60.0), 7: (1, 40.0), 13: (1, 50.0)}
    for r in out["regions"]:
        _closes(r)


def test_rounding_is_in_the_end_bins_and_anything_further_is_counted_apart():
    s = _with(static_drop=("EQLNUM",), SWAT=[-1e-7, 1 + 1e-7, -1e-5, 1 + 1e-5, np.nan, 0.52], SGAS=[0.0] * 6)
    (r,) = IV.saturation_distributions(s)["regions"]
    h = r["saturations"]["SWAT"]
    assert _filled(h) == {0: (1, 10.0), 10: (1, 60.0), 19: (1, 20.0)}
    assert h["below_0"] == {"cells": 1, "pore_volume": 30.0} and h["above_1"] == {"cells": 1, "pore_volume": 40.0}
    assert h["non_finite"] == {"cells": 1, "pore_volume": 50.0}
    _closes(r)


def test_single_precision_oil_is_zero_not_negative():
    sw = np.float32([0.7, 0.9, 0.85, 0.6, 0.45, 0.33]).astype(float)
    s = _with(SWAT=sw, SGAS=np.float32([0.3, 0.1, 0.15, 0.4, 0.55, 0.67]).astype(float))
    for r in IV.saturation_distributions(s)["regions"]:
        assert _filled(r["saturations"]["SOIL"]).keys() == {0} and r["saturations"]["SOIL"]["below_0"]["cells"] == 0


def test_a_phase_not_written_says_so_and_none_is_not_available():
    s = _with()
    del s["state"]["SGAS"]
    out = IV.saturation_distributions(s)
    assert out["quantities"] == ["SWAT", "SOIL"] and "no SGAS" in out["not_available"]["SGAS"]
    del s["state"]["SWAT"]
    assert IV.saturation_distributions(s)["status"] == "not_available"


# ---- the dataset

def _dataset(cfg, **blocks):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
    _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id)
    view = cfg.file_store / "init_views" / f"SYNTH_DECK_deck{deck_id}" / "init_view.json"
    view.write_text(json.dumps({**json.loads(view.read_text()), **blocks}))
    return read_workspace_init_qc_data(cfg, deck_id)


def test_the_dataset_passes_both_through(cfg):
    s = _with(RS=RS, RV=RV)
    prof = json.loads(json.dumps(IV.depth_profiles(s, CONTACTS)))
    dist = json.loads(json.dumps(IV.saturation_distributions(s)))
    ds = _dataset(cfg, depth_profiles=prof, saturation_distributions=dist)
    assert ds["depth_profiles"] == prof and ds["saturation_distributions"] == dist
    assert "saturation_distributions" not in ds["init_view"]
    assert "saturation_distributions_not_extracted" not in ds["scope_gaps"]


def test_a_view_made_before_743_says_so_and_keeps_its_profiles(cfg):
    old = json.loads(json.dumps(IV.depth_profiles(_with(), CONTACTS)))
    for k in ("ratio_quantities", "ratios_not_available", "saturation_tolerance"):
        old.pop(k)
    ds = _dataset(cfg, depth_profiles=old)
    assert ds["depth_profiles"]["regions"] == old["regions"] and ds["depth_profiles"]["ratio_quantities"] == []
    assert "make it again" in ds["depth_profiles"]["ratios_not_available"]["RS"]
    assert "#743" in ds["saturation_distributions"]["reason"]
    assert "saturation_distributions_not_extracted" in ds["scope_gaps"]


def test_the_contract_declares_it():
    assert "saturation_distributions" in contract.COMMANDS["deck qc-data"]["json"]


# ---- real OPM Flow (CI)

def test_spe1_s_rs_and_histograms(tmp_path):
    """SPE1 (FIELD) initialised by OPM Flow: RSVD gives 1.270 Mscf/stb at every depth."""
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    IV._run(Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA", tmp_path / "init", flow, 600)
    s = IV.initial_state(tmp_path / "init")
    prof = IV.depth_profiles(s, [])
    assert "RS" in prof["ratio_quantities"] and prof["units"]["RS"] == "Mscf/stb"
    (r,) = prof["regions"]
    means = [b["RS"]["pv_mean"] for b in r["bins"] if b["RS"]["pv_mean"] is not None]
    assert means and means == pytest.approx([1.27] * len(means), rel=1e-4)
    dist = IV.saturation_distributions(s)
    assert dist["quantities"] == ["SWAT", "SGAS", "SOIL"] and dist["pore_volume"] == "RPORV"
    for row in dist["regions"]:
        _closes(row)
        assert all(h[k]["cells"] == 0 for h in row["saturations"].values()
                   for k in ("below_0", "above_1", "non_finite"))
