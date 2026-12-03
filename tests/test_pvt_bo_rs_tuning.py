"""Bo and Rs are tuned, not only checked (#84): when they miss after the Psat tuning, the EOS is regressed to the DL
and Psat together (the C1-plus kij, the plus fraction's molar mass, the pseudo-components' Tc and Pc, within bounds),
the model uses the regressed fluid everywhere and says so. A fluid that already matches is left as it is."""
import dataclasses

import pytest
from openpyxl import load_workbook

from arsnt.pvt import engine
from arsnt.pvt.defaults import default_spec
from arsnt.servers.pvt_server import PVTService

TRUTH = {"plus_mw_multiplier": 1.08, "pseudo_tc_multiplier": 0.96, "pseudo_pc_multiplier": 1.10}


def lab_dl(spec, psat):
    return [{"pressure": r["pressure"], "bo": r["bo_d"], "rs": r["rs_d"], "oil_density": r["oil_density"]}
            for r in engine.simulate_dl(spec, [psat * f for f in (0.8, 0.6, 0.4, 0.2)])]


def build_true_oil(tmp_path_factory):
    """The demo oil's lab report with the DL of a 'true' oil whose plus fraction and pseudo-components differ from
    the characterisation (Bo -3%, Rs -14% before the regression), built by the fluid modeler."""
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.fluid.excel import read_lab_report, write_template
    from arsnt.fluid.pipeline import build_fluid_model
    from arsnt.servers.data_server import DataService
    tmp = tmp_path_factory.mktemp("bors")
    cfg = Config(database=tmp / "opm.db", file_store=tmp / "files")
    db.init_db(cfg.database)
    for sub in ("inbox", "qc"):
        (cfg.file_store / sub).mkdir(parents=True, exist_ok=True)
    truth = dataclasses.replace(default_spec(), **TRUTH)
    psat = engine.saturation_pressure(truth)
    path = write_template(tmp / "lab.xlsx", example=True)
    wb = load_workbook(path)
    for row in wb["Info"].iter_rows(min_row=2):
        if row[0].value == "saturation_pressure_bar":
            row[1].value = round(psat, 3)
    for name in ("CCE", "DL", "Viscosity"):
        wb[name].delete_rows(2, wb[name].max_row)
    for d in lab_dl(truth, psat):
        wb["DL"].append([d["pressure"], d["rs"], d["bo"], d["oil_density"]])
    wb.save(path)
    fi, gaps = read_lab_report(path)
    r = build_fluid_model(fi, "BORS_Oil", data=DataService("fluid", cfg), pvt=PVTService(), gaps=gaps,
                          inline_js=False)
    model = DataService("fluid", cfg).get_model(kind="fluid", version_id=r["version_id"], include_tables=False)
    return r, model


def test_the_regression_matches_the_true_oil_and_the_model_says_so(tmp_path_factory):
    """One build (the regression is the expensive part): the checks, the stored spec and the assumptions."""
    r, model = build_true_oil(tmp_path_factory)
    assert r["ok"] and r["status"] == "qc_ready", r
    assert all(c["passed"] for c in r["checks"].values()), r["checks"]      # within tolerance, without a miss
    assert abs(r["checks"]["bo"]["error"]) <= 0.7 * 0.02 + 0.005 and abs(r["checks"]["rs"]["error"]) <= 0.03
    said = "\n".join(r["assumptions"])
    label = {"plus_mw_multiplier": "plus fraction molar mass x", "pseudo_tc_multiplier": "pseudo-component Tc x",
             "pseudo_pc_multiplier": "pseudo-component Pc x"}
    stored = {k: _find(model, k) for k in TRUTH}          # the spec every table was made from
    assert stored != {k: 1.0 for k in TRUTH}, stored    # regressed (any match within tolerance will do: not unique)
    for k, v in stored.items():
        lo, hi = engine.BO_RS_BOUNDS[k]
        assert lo <= v <= hi and f"{label[k]} 1.000 -> {v:.3f}" in said, (k, v)
    assert "EOS regressed to the DL (6 points) and Psat: C1-plus kij" in said
    assert "plus fraction molar mass x 1.000 -> " in said and "pseudo-component Pc x 1.000 -> " in said
    assert "at a bound" not in said


def _find(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            f = _find(v, key)
            if f is not None:
                return f
    if isinstance(obj, list):
        for v in obj:
            f = _find(v, key)
            if f is not None:
                return f
    return None


def test_a_fluid_that_matches_is_left_as_it_is():
    psat = engine.saturation_pressure(default_spec())
    pvt = PVTService()
    h = pvt.characterize(composition=default_spec().composition, plus_fraction={"name": "C7", "mol_percent": 46.0,
                         "mw_g_mol": 220.0, "sg": 0.86}, temperature_c=100.0)["fluid_handle"]
    r = pvt.tune(h, psat, lab_dl=lab_dl(default_spec(), psat))
    assert r["bo_rs_tuning"] is None and r["checks"]["bo"]["passed"] and r["checks"]["rs"]["passed"]
    assert (r["spec"]["plus_mw_multiplier"], r["spec"]["pseudo_tc_multiplier"], r["spec"]["pseudo_pc_multiplier"]) \
        == (1.0, 1.0, 1.0)


def test_the_multipliers_reach_the_pseudo_components():
    base, scaled = engine.components(default_spec()), engine.components(dataclasses.replace(default_spec(), **TRUTH))
    heavy = lambda comps: [c["mw_g_mol"] for c in comps if c["pseudo"]]  # noqa: E731
    assert sum(heavy(scaled)) > sum(heavy(base))                  # a heavier plus fraction, split again
    s = engine.build(dataclasses.replace(default_spec(), pseudo_tc_multiplier=1.05, pseudo_pc_multiplier=0.9))
    b = engine.build(default_spec())
    pc = lambda sys_: [sys_.getPhase(0).getComponent(i) for i in range(sys_.getPhase(0).getNumberOfComponents())  # noqa: E731
                       if str(sys_.getPhase(0).getComponent(i).getComponentName()).endswith("_PC")]
    for x, y in zip(pc(s), pc(b)):
        assert x.getTC() == pytest.approx(1.05 * y.getTC()) and x.getPC() == pytest.approx(0.9 * y.getPC())
    assert engine.FluidSpec(**dataclasses.replace(default_spec(), **TRUTH).to_dict()).pseudo_pc_multiplier == 1.10
