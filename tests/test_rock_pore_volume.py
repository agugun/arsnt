"""Rock dataset ROCK pore-volume formula (#481): OPM Flow's second-order form and the stored coefficients per ROCK
record, no sampled curve, and the record selector recorded as not determined."""
import json
import math

import pytest

from arsnt.contract import COMMANDS
from arsnt.validators import rock_pore_volume as pv
from arsnt.validators.rock_qc_dataset import read_rock_qc_dataset
from tests.test_rock_endpoints import con, insert, swof, version  # noqa: F401  (con is a fixture)


def dataset(con, vid):
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    return ds


def test_records_carry_the_stored_coefficients_units_and_rows(con):
    vid = version(con)
    swof(con, vid)
    insert(con, vid, "rock", region=1, p_ref=200.0, cr=1e-4)
    insert(con, vid, "rock", region=2, p_ref=250.0, cr=0.0)
    out = dataset(con, vid)["rock_pore_volume"]
    one, two = out["records"]
    assert one == {"region": {"kind": "integer", "value": "1"},
                   "source_row": {"table": "rock", "key": [{"column": "version_id", "kind": "integer", "value": str(vid)},
                                                           {"column": "region", "kind": "integer", "value": "1"}]},
                   "p_ref": {"kind": "real", "value": "200.0", "number": 200.0},
                   "cr": {"kind": "real", "value": "0.0001", "number": 1e-4},
                   "units": {"p_ref": "bar", "cr": "1/bar"}, "state": "applied", "reason": "cr_positive"}
    assert (two["state"], two["reason"], two["cr"]["number"]) == ("not_applied", "cr_not_positive", 0.0)
    assert "curve" not in json.dumps(out) and "samples" not in out      # coefficients only: no pressure range


def test_field_units(con):
    vid = version(con, unit="FIELD")
    insert(con, vid, "rock", region=1, p_ref=14.7, cr=3e-6)
    [r] = dataset(con, vid)["rock_pore_volume"]["records"]
    assert r["units"] == {"p_ref": "psia", "cr": "1/psi"} and r["state"] == "applied"


def test_invalid_coefficients_are_not_evaluated(con):
    vid = version(con)
    con.execute("PRAGMA ignore_check_constraints = ON")
    insert(con, vid, "rock", region=1, p_ref="abc", cr=-1e-4)
    insert(con, vid, "rock", region=2, p_ref=0.0, cr=1e-4)
    one, two = dataset(con, vid)["rock_pore_volume"]["records"]
    assert (one["state"], one["reason"]) == ("not_evaluated", "invalid_input")
    assert one["invalid_cells"] == [{"column": "p_ref", "failure": "nonnumeric"},
                                    {"column": "cr", "failure": "bound_violation"}]
    assert one["p_ref"] == {"kind": "text", "value": "abc", "number": None}
    assert two["invalid_cells"] == [{"column": "p_ref", "failure": "bound_violation"}]


def test_the_formula_and_its_sources_are_opm_s(con):
    vid = version(con)
    insert(con, vid, "rock", region=1, p_ref=200.0, cr=1e-4)
    out = dataset(con, vid)["rock_pore_volume"]
    f = out["formula"]
    assert (f["multiplier"], f["x"], f["applies_when"], f["not_exponential"]) == \
        ("1 + x + x^2/2", "cr * (p - p_ref)", "cr > 0", True)
    assert f["source"] == {"repository": "OPM/opm-simulators@851b1548276562d57aa56d574fe3ea5a584c7d3e",
                           "file": "opm/models/blackoil/blackoilintensivequantities.hh",
                           "function": "updatePorosityImpl"}
    assert f["reference_pressure_source"]["function"] == "rockReferencePressure"
    s = out["record_selection"]
    assert (s["default_selector"], s["res_version_basis"], s["stored_selector"], s["stored_region_key"]) == \
        ("PVTNUM", "stored_selector", "PVTNUM", "rock.region")              # the stored selector since #487
    assert s["source"]["repository"] == "OPM/opm-common@c5d350e7fa29e4515d72707c2092bb05928d5542"
    out["formula"]["multiplier"] = "changed"                 # each dataset has its own copy
    assert dataset(con, vid)["rock_pore_volume"]["formula"]["multiplier"] == "1 + x + x^2/2"


@pytest.mark.parametrize("p, p_ref, cr, expected", [
    (300.0, 200.0, 1e-4, 1.01005),          # x = 0.01: 1 + 0.01 + 0.00005
    (100.0, 200.0, 1e-4, 0.99005),          # x = -0.01
    (300.0, 200.0, 0.0, 1.0),               # no term when cr is not > 0
    (200.0, 200.0, 5e-5, 1.0),              # at the reference pressure
])
def test_the_multiplier_by_hand(p, p_ref, cr, expected):
    assert pv.pore_volume_multiplier(p, p_ref, cr) == pytest.approx(expected, rel=1e-15, abs=1e-15)


def test_the_multiplier_is_not_exponential():
    assert pv.pore_volume_multiplier(300.0, 200.0, 1e-4) != pytest.approx(math.exp(0.01), rel=1e-9)


def test_new_key_gaps_and_unchanged_evidence(con):
    vid = version(con)
    swof(con, vid)
    insert(con, vid, "rock", region=1, p_ref=200.0, cr=1e-4)
    ds = dataset(con, vid)
    assert list(ds) == COMMANDS["res qc-data"]["json"]
    assert {"deck_rockopts_rockcomp_not_read", "deck_rockopts_may_override_stored_selector"} <= set(ds["scope_gaps"])
    ev = ds["rocknum_rock_evidence"]
    assert ev["rule"] is None and ev["note"] == ("no existing rule ties ROCK rows to ROCKNUM values; shown side by "
                                                 "side only")
    assert not any(o["rule_id"].startswith("rock.pore_volume") for o in ds["outcomes"])   # evidence only


def test_no_rock_rows(con):
    vid = version(con)
    swof(con, vid)
    assert dataset(con, vid)["rock_pore_volume"]["records"] == []
