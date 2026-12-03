"""The oil viscosity is tuned, not only checked (#73): when NeqSim's default model misses the lab viscosity, LBC's five
coefficients are regressed to it, the model uses them everywhere (lab comparisons, PVTO) and says so; the gas keeps
the default. The lab's first DL point is compared even when it lies just above the tuned Psat."""
import dataclasses

import pytest

from arsnt.pvt import engine
from arsnt.pvt.defaults import default_spec
from arsnt.servers.pvt_server import PVTService

PRESSURES = [300.0, 250.0, 200.0, 160.0, 131.0, 110.0, 80.0, 50.0, 20.0]


@pytest.fixture(scope="module")
def truth():
    """A 'lab' oil whose viscosity is LBC with its own coefficients: about three times NeqSim's default here."""
    spec = dataclasses.replace(default_spec(), lbc_parameters=list(engine.LBC_DEFAULT))
    lab = [{"pressure": r["pressure"], "mu_o": r["mu_o"]} for r in engine.simulate_viscosity(spec, PRESSURES)]
    return spec, lab


def test_lbc_is_regressed_to_the_lab_viscosity(truth):
    spec, lab = truth
    tuned, rep = engine.tune_viscosity(default_spec(), lab)
    assert abs(rep["max_error_before"]) > 0.5 and abs(rep["max_error_after"]) < 0.01, rep
    assert rep["points"] == len(PRESSURES) and tuned.lbc_parameters == rep["lbc_parameters"]
    assert engine.FluidSpec(**tuned.to_dict()).lbc_parameters == tuned.lbc_parameters      # kept in the model's spec
    with pytest.raises(ValueError, match="at least 5"):
        engine.tune_viscosity(default_spec(), lab[:4])


def test_the_tuned_viscosity_reaches_the_oil_tables_not_the_gas(truth):
    spec, _ = truth
    lbc, default = (engine.generate_black_oil(s, 20.0, 300.0, n=6)["tables"] for s in (spec, default_spec()))
    assert all(a["mu_o"] > 2 * b["mu_o"] for a, b in zip(lbc["pvto"], default["pvto"]))   # every oil row, both branches
    assert lbc["pvdg"] == default["pvdg"]
    assert [r["bo"] for r in lbc["pvto"]] == [r["bo"] for r in default["pvto"]]          # phase behaviour untouched


def test_tune_regresses_the_viscosity_only_when_it_misses(truth):
    _, lab = truth
    pvt = PVTService()
    h = pvt.characterize(composition=default_spec().composition, plus_fraction={"name": "C7", "mol_percent": 46.0,
                         "mw_g_mol": 220.0, "sg": 0.86}, temperature_c=100.0)["fluid_handle"]
    psat = engine.saturation_pressure(default_spec())
    r = pvt.tune(h, psat, lab_viscosity=lab)
    assert r["viscosity_tuning"] and r["checks"]["mu_o"]["passed"] and r["spec"]["lbc_parameters"]
    assert "Regressed the oil viscosity model (LBC)" in r["spoken_summary"]
    own = [{"pressure": v["pressure"], "mu_o": v["mu_o"]} for v in
           engine.simulate_viscosity(engine.FluidSpec(**pvt.tune(h, psat)["spec"]), PRESSURES)]
    r = pvt.tune(h, psat, lab_viscosity=own)                       # the default model already matches: left as it is
    assert r["viscosity_tuning"] is None and r["spec"]["lbc_parameters"] is None and r["checks"]["mu_o"]["passed"]
    r = pvt.tune(h, psat, lab_viscosity=lab[:4])                   # too few points to regress: checked, not tuned
    assert r["viscosity_tuning"] is None and not r["checks"]["mu_o"]["passed"]


def test_the_first_dl_point_above_the_tuned_psat_is_compared():
    pvt = PVTService()
    h = pvt.characterize(composition=default_spec().composition, plus_fraction={"name": "C7", "mol_percent": 46.0,
                         "mw_g_mol": 220.0, "sg": 0.86}, temperature_c=100.0)["fluid_handle"]
    psat = engine.saturation_pressure(default_spec())
    dl = [{"pressure": r["pressure"], "rs": r["rs_d"], "bo": r["bo_d"], "oil_density": r["oil_density"]}
          for r in engine.simulate_dl(default_spec(), [100.0, 50.0])]
    above = {**dl[0], "pressure": psat * 1.001, "bo": dl[0]["bo"] * 1.5}   # the lab's Pb point, a hair above the model's
    r = pvt.tune(h, psat, lab_dl=[above, *dl[1:]], regress_dl=False)      # the comparison, not the regression
    assert r["checks"]["bo"]["error"] < -0.3                       # compared with the model's saturated oil, not left out


def test_the_fluid_model_says_its_viscosity_was_regressed(truth, cfg, tmp_path):
    from arsnt.fluid.excel import read_lab_report, write_template
    from arsnt.fluid.pipeline import build_fluid_model
    from arsnt.servers.data_server import DataService
    from openpyxl import load_workbook
    _, lab = truth
    path = write_template(tmp_path / "lab.xlsx", example=True)
    wb = load_workbook(path)
    wb["Viscosity"].delete_rows(2, wb["Viscosity"].max_row)
    for v in lab:
        wb["Viscosity"].append([v["pressure"], v["mu_o"]])
    wb.save(path)
    fi, gaps = read_lab_report(path)
    r = build_fluid_model(fi, "VISC_Oil", data=DataService("fluid", cfg), pvt=PVTService(), gaps=gaps,
                          inline_js=False)
    assert r["ok"] and r["checks"]["mu_o"]["passed"], r
    said = "\n".join(r["assumptions"])
    assert "oil viscosity by LBC, its five coefficients regressed to the 9 lab points" in said
    assert "gas viscosity: NeqSim's default" in said
