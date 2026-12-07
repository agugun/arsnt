"""A fluid tuned to a summary PVT, Psat, GOR and Bo with no DL table (#231): the light ends recombined with the oil
to the measured GOR, then the EOS regressed if one still misses; a GOR out of reach is said, not stretched."""
import pytest
from openpyxl import load_workbook

from arsnt.fluid.excel import read_lab_report, write_template
from arsnt.fluid.pipeline import build_fluid_model
from arsnt.notebooks import qc_lib
from arsnt.servers.data_server import DataService
from arsnt.servers.pvt_server import PVTService

# Volve's development-plan values (#156), on the template's demo oil composition
VOLVE = {"reservoir_temperature_c": 110, "saturation_pressure_bar": 273.8, "measured_gor_sm3_sm3": 159.1,
         "measured_bo_fb": 1.5}


@pytest.fixture(scope="module")
def pvt():
    return PVTService()


def workbook(path, **info):
    write_template(path, example=True)        # composition and separator; no DL, CCE or viscosity
    wb = load_workbook(path)
    for row in wb["Info"].iter_rows(min_row=2):
        if row[0].value in info:
            row[1].value = info[row[0].value]
    wb.save(path)
    return read_lab_report(path)


def test_volve_summary_pvt_on_the_demo_oil(tmp_path, cfg, pvt):
    fi, gaps = workbook(tmp_path / "volve.xlsx", **VOLVE)
    assert not fi["dl"]
    r = build_fluid_model(fi, "VOLVE_Oil", data=DataService("fluid", cfg), pvt=pvt, gaps=gaps, inline_js=False)
    assert r["ok"] and r["status"] == "qc_ready", r
    c = r["checks"]
    assert {"psat", "gor", "bo_fb"} <= set(c) and all(x["passed"] for x in c.values()), c
    assert abs(r["metrics"]["gor_model"] - 159.1) / 159.1 <= c["gor"]["tolerance"]
    a = "\n".join(r["assumptions"])
    assert "no DL: the EOS tuned to the measured Psat and separator GOR and Bo at Pb" in a
    assert "composition recombined to the measured GOR: the light ends (N2 to C6) x" in a
    # the analogue needs a high kij to reach Volve's Psat even recombined: said
    assert "C1-C7+ interaction coefficient" in a and "may not fit this fluid" in a


def test_gor_out_of_reach_is_said(tmp_path, cfg, pvt):
    fi, gaps = workbook(tmp_path / "far.xlsx", **{**VOLVE, "measured_gor_sm3_sm3": 600.0, "measured_bo_fb": None})
    r = build_fluid_model(fi, "FAR_Oil", data=DataService("fluid", cfg), pvt=pvt, gaps=gaps, inline_js=False,
                          options={"eos_regression": False})
    assert not r["ok"] and r["status"] == "needs_decision" and not r["checks"]["gor"]["passed"]
    assert "Not recombined: cannot reach GOR 600" in r["spoken_summary"]


def test_no_recombination_keeps_the_composition(tmp_path, cfg, pvt):
    fi, gaps = workbook(tmp_path / "keep.xlsx", **VOLVE)
    r = build_fluid_model(fi, "KEEP_Oil", data=DataService("fluid", cfg), pvt=pvt, gaps=gaps, inline_js=False,
                          options={"recombination": False, "eos_regression": False})
    assert not r["ok"] and r["status"] == "needs_decision"
    assert r["checks"]["gor"]["error"] < -0.3              # the analogue as it is: GOR about 81 against 159


def test_qc_findings_name_the_tuning_targets_and_the_kij():
    data = {"checks": {"psat": {"error": 0.001, "tolerance": 0.02, "passed": True},
                       "gor": {"error": 0.01, "tolerance": 0.03, "passed": True},
                       "bo_fb": {"error": 0.018, "tolerance": 0.02, "passed": True}},
            "lab": {"measured": {"measured_gor_sm3_sm3": 159.1, "measured_bo_fb": 1.5}},
            "model": {"separator": {"gor_sm3_sm3": 160.7, "bo_at_pb": 1.527}}, "spec": {"kij_c1_plus": 0.12}}
    checks = [f["check"] for f in qc_lib.match_checks(data)]
    assert "Separator GOR (tuning target) within tolerance" in checks
    assert "Separator Bo at Pb (tuning target) within tolerance" in checks
    assert "Separator GOR" not in checks and "Separator Bo at Pb" not in checks   # not twice
    (k,) = qc_lib.kij_check(data)
    assert k["status"] == "warn" and "+0.120" in k["detail"]
    assert qc_lib.kij_check({"spec": {"kij_c1_plus": 0.01}})[0]["status"] == "pass"
