"""#751: phase densities, saturation pressures and the hydrostatic profile against depth.

A synthetic initial state of two EQLNUM regions with constant phase densities, so the pressure at every depth is known
by hand; then what can't be computed and why, an older view, and SPE1 and SPE9 on real OPM Flow.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from arsnt.deck import init_view as IV
from tests.test_init_depth_profiles import _dataset

G = IV.GRAVITY["METRIC"]
OIL, GAS, WAT = 700.0, 200.0, 1000.0
DATUM, START, GOC, OWC, PCOW, PCOG = 1050.0, 100.0, 1020.0, 1080.0, 0.5, 0.25
# region 1: two gas, two oil and two water cells; region 2: two water cells only
DEPTH = [1000.0, 1010.0, 1040.0, 1060.0, 1090.0, 1110.0, 1100.0, 1120.0]
SGAS = [0.8, 0.8, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
SWAT = [0.2, 0.2, 0.2, 0.2, 1.0, 1.0, 1.0, 1.0]
EQLNUM = [1, 1, 1, 1, 1, 1, 2, 2]


def _hand(z):
    """The pressure at a depth of region 1."""
    if z < GOC:
        return START - OIL * G * (DATUM - GOC) + PCOG - GAS * G * (GOC - z)
    if z > OWC:
        return START + OIL * G * (OWC - DATUM) - PCOW + WAT * G * (z - OWC)
    return START + OIL * G * (z - DATUM)


def _state(system="METRIC", drop=()):
    n = len(DEPTH)
    st = {"PRESSURE": [_hand(z) + 0.01 for z in DEPTH], "SWAT": SWAT, "SGAS": SGAS, "RS": [100.0] * n,
          "OIL_DEN": [OIL] * n, "GAS_DEN": [GAS] * n, "WAT_DEN": [WAT] * n, "PBUB": [90.0] * n, "PDEW": [0.0] * n}
    return {"state": {k: np.asarray(v, dtype=float) for k, v in st.items() if k not in drop},
            "static": {k: np.asarray(v, dtype=float) for k, v in
                       {"PORV": [10.0] * n, "DEPTH": DEPTH, "DZ": [1.0] * n, "EQLNUM": EQLNUM}.items()},
            "units": {"FPR": "BARSA"}, "unit_system": system}


def _contacts(**change):
    c = {"eqlnum": 1, "datum_depth": DATUM, "datum_pressure": START, "owc_depth": OWC, "goc_depth": GOC,
         "pcow_at_owc": PCOW, "pcog_at_goc": PCOG}
    return [{**c, **change}]


def _region(contacts, state=None, which=0):
    return IV.depth_profiles(state or _state(), contacts)["regions"][which]


# ---- the profile

@pytest.mark.parametrize("datum", [DATUM, GOC, OWC, 1005.0, 1100.0])
def test_the_profile_is_the_hand_calculation_whichever_column_the_datum_is_in(datum):
    r = _region(_contacts(datum_depth=datum, datum_pressure=_hand(datum)))
    assert r["hydrostatic"]["status"] == "available"
    assert [(c["phase"], c["top"], c["bottom"]) for c in r["hydrostatic"]["columns"]] == [
        ("gas", 1000.0, GOC), ("oil", GOC, OWC), ("water", OWC, 1110.0)]
    for b, z in zip(r["bins"], DEPTH, strict=False):
        assert b["HYDROSTATIC"]["pv_mean"] == pytest.approx(_hand(z), abs=1e-9)
        assert b["PRESSURE_DIFFERENCE"]["max"] == pytest.approx(0.01, abs=1e-9)


def test_density_that_changes_with_depth_is_integrated_between_the_cells():
    s = _state()
    s["state"]["OIL_DEN"][2:4] = [700.0, 740.0]               # at 1040 and 1060; the datum between them at 1050
    r = _region(_contacts(), s)
    at = {b["top"]: b["HYDROSTATIC"]["pv_mean"] for b in r["bins"]}
    assert at[1060.0] - START == pytest.approx(730.0 * G * 10)  # 720 at the datum, 740 at the cell
    assert START - at[1040.0] == pytest.approx(710.0 * G * 10)


def test_a_cell_without_the_phase_is_a_node_too():
    """Its pressure is integrated to its own depth, not interpolated between the cells that give the density."""
    s = _state()
    s["state"]["OIL_DEN"][2:4] = [700.0, 740.0]
    s["static"]["DEPTH"][4] = 1050.0                          # a cell of water only, within the oil column
    r = _region(_contacts(datum_depth=1040.0), s)
    b = next(b for b in r["bins"] if b["top"] == 1050.0)
    assert b["HYDROSTATIC"]["pv_mean"] - START == pytest.approx(710.0 * G * 10)


def test_a_column_beyond_its_cells_says_the_density_is_extrapolated():
    gas, oil, water = _region(_contacts())["hydrostatic"]["columns"]
    assert oil["extrapolated"] is True and (oil["density_top"], oil["density_bottom"]) == (1040.0, 1060.0)
    assert oil["density_cells"] == 2
    assert water["extrapolated"] is False                     # the connate water above the contact has its density


def test_no_contact_stored_bounds_no_column():
    r = _region(_contacts(goc_depth=None, owc_depth=None))
    assert [c["phase"] for c in r["hydrostatic"]["columns"]] == ["oil"]


def test_field_units():
    s = _state("FIELD")
    r = _region(_contacts(goc_depth=None, owc_depth=None), s)
    b = next(b for b in r["bins"] if b["top"] == 1060.0)
    assert b["HYDROSTATIC"]["pv_mean"] == pytest.approx(START + OIL / 144 * 10)
    assert IV.depth_profiles(s, [])["units"]["density"] == "lb/ft3"


# ---- what can't be computed, and why

@pytest.mark.parametrize("contacts, state, why", [
    ([], None, "stores no contacts"),
    (_contacts(datum_pressure=None), None, "no datum depth or pressure"),
    (_contacts(goc_depth=1085.0), None, "is below the OWC"),
    (_contacts(), _state(system=None), "unit system"),
    (_contacts(), _state(drop=("OIL_DEN",)), "no density for the oil column from 1020 to 1080: Flow wrote no OIL_DEN"),
])
def test_a_profile_that_can_t_be_computed_says_why(contacts, state, why):
    r = _region(contacts, state)
    assert r["hydrostatic"]["status"] == "not_available" and why in r["hydrostatic"]["reason"]
    assert r["bins"] and all("HYDROSTATIC" not in b and "PRESSURE_DIFFERENCE" not in b for b in r["bins"])


def test_a_column_to_cross_without_a_cell_of_its_phase_has_no_profile():
    """Norne's region 4: every cell is below the OWC and the datum above it, so no cell gives the oil's density."""
    r = _region(_contacts(eqlnum=2), which=1)
    assert "from 1050 to 1080: no cell of the region has oil" in r["hydrostatic"]["reason"]


# ---- densities and saturation pressures

def test_each_is_over_the_cells_that_have_the_phase():
    out = IV.depth_profiles(_state(), _contacts())
    assert out["density_quantities"] == ["OIL_DEN", "GAS_DEN", "WAT_DEN"] and out["units"]["density"] == "kg/m3"
    assert out["saturation_pressures"] == ["PBUB"]            # no RV, so what PDEW holds is no dew point
    assert "no RV" in out["saturation_pressures_not_available"]["PDEW"]
    gas = out["regions"][0]["bins"][0]
    assert gas["GAS_DEN"]["pv_mean"] == GAS and gas["OIL_DEN"]["min"] is None and gas["OIL_DEN"]["phase_absent"] == 1
    assert gas["PBUB"]["min"] is None
    oil = out["regions"][0]["bins"][2]
    assert oil["OIL_DEN"]["pv_mean"] == OIL and oil["PBUB"]["max"] == 90.0 and oil["GAS_DEN"]["phase_absent"] == 1


def test_a_slice_of_them_has_its_unit():
    from arsnt.sim.state import unit
    assert unit("OIL_DEN", "FIELD")["unit"] == "lb/ft3" and unit("WAT_DEN", "METRIC")["unit"] == "kg/m3"
    assert unit("PBUB", "FIELD")["unit"] == "psia"


# ---- the dataset

def test_scope_gaps_follow_the_regions(cfg):
    some = json.loads(json.dumps(IV.depth_profiles(_state(), _contacts())))
    ds = _dataset(cfg, some)
    assert ds["depth_profiles"] == some
    assert "hydrostatic_profile_partial" in ds["scope_gaps"]
    assert "hydrostatic_profile_not_computed" not in ds["scope_gaps"]


def test_a_view_made_before_says_to_make_it_again(cfg):
    old = json.loads(json.dumps(IV.depth_profiles(_state(), _contacts())))
    for k in ("density_quantities", "densities_not_available", "saturation_pressures",
              "saturation_pressures_not_available"):
        del old[k]
    for r in old["regions"]:
        del r["hydrostatic"]
    ds = _dataset(cfg, old)
    p = ds["depth_profiles"]
    assert p["density_quantities"] == [] and "#751" in p["densities_not_available"]["OIL_DEN"]
    assert all("make it again" in r["hydrostatic"]["reason"] for r in p["regions"])
    assert "hydrostatic_profile_not_computed" in ds["scope_gaps"]


# ---- real OPM Flow (CI)

@pytest.mark.parametrize("deck, contact", [
    ("spe1/SPE1CASE1.DATA", (8400.0, 4800.0, 8450.0, 8300.0)), ("spe9/SPE9.DATA", (9035.0, 3600.0, 9950.0, 8800.0))])
def test_flow_s_pressure_follows_the_profile(tmp_path, deck, contact):
    """The oil column within 0.002 psi (the restart is single precision). SPE9's water column is lower by its
    capillary pressure: 2.75 psi where the water saturation is at its table's end."""
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    IV._run(Path(__file__).parent / "data" / deck, tmp_path / "init", flow, 600)
    c = dict(zip(("datum_depth", "datum_pressure", "owc_depth", "goc_depth"), contact, strict=True), eqlnum=1)
    out = IV.depth_profiles(IV.initial_state(tmp_path / "init"), [c])
    assert out["density_quantities"] == ["OIL_DEN", "GAS_DEN", "WAT_DEN"] and out["saturation_pressures"] == ["PBUB"]
    (r,) = out["regions"]
    assert r["hydrostatic"]["status"] == "available"
    oil = [b["PRESSURE_DIFFERENCE"] for b in r["bins"] if b["bottom"] <= c["owc_depth"]]
    assert oil and max(max(abs(d["min"]), abs(d["max"])) for d in oil) < 0.002
    if deck.startswith("spe9"):
        assert r["bins"][-1]["PRESSURE_DIFFERENCE"]["pv_mean"] == pytest.approx(-2.75, abs=0.002)
