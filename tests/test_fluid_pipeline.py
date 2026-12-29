"""Fluid modeler end to end: Excel -> tuned EOS -> tables -> draft -> QC report -> qc_ready."""
import json
import random
from dataclasses import replace
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arsnt.core import db, studies
from arsnt.fluid.excel import read_lab_report, write_template
from arsnt.fluid.pipeline import build_fluid_model
from arsnt.pvt.defaults import default_spec
from arsnt.pvt.engine import FluidSpec, saturation_pressure, simulate_dl, simulate_viscosity
from arsnt.reports import study_report
from arsnt.servers.data_server import DataService
from arsnt.servers.pvt_server import PVTService


@pytest.fixture(scope="module")
def pvt():
    return PVTService()


@pytest.fixture(scope="module")
def truth():
    """A 'true' fluid slightly different from the default, to give the tuner work."""
    spec = FluidSpec(**{**default_spec().to_dict(), "kij_c1_plus": 0.02})
    return spec, saturation_pressure(spec)


def lab_workbook(path, truth, bo_scale=1.0):
    spec, psat = truth
    write_template(path, example=True)
    wb = load_workbook(path)
    for row in wb["Info"].iter_rows(min_row=2):
        if row[0].value == "saturation_pressure_bar":
            row[1].value = round(psat, 2)
    rnd = random.Random(7)
    for r in simulate_dl(spec, [120, 90, 60, 30]):
        if r["pressure"] > 2:
            wb["DL"].append([r["pressure"], r["rs_d"] * (1 + rnd.uniform(-0.01, 0.01)), r["bo_d"] * bo_scale, r["oil_density"]])
    for r in simulate_viscosity(spec, [250, 150, 80]):
        wb["Viscosity"].append([r["pressure"], r["mu_o"]])
    wb.save(path)
    return path


def test_template_roundtrip(tmp_path):
    fi, gaps = read_lab_report(write_template(tmp_path / "t.xlsx", example=True))
    assert not [g for g in gaps if g["severity"] == "required"]
    assert abs(sum(fi["composition"].values()) + fi["plus_fraction"]["mol_percent"] - 100) < 1e-6
    assert len(fi["separator_stages"]) == 2


def test_empty_template_lists_required_gaps(tmp_path):
    fi, gaps = read_lab_report(write_template(tmp_path / "t.xlsx"))
    req = {g["item"] for g in gaps if g["severity"] == "required"}
    assert {"reservoir_temperature_c", "saturation_pressure_bar", "composition", "separator"} <= req


@pytest.mark.qc                      # reads the QC report (#88)
def test_build_to_qc_ready(tmp_path, cfg, pvt, truth):
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx", truth))
    r = build_fluid_model(fi, "FieldA_Oil", data=DataService("fluid", cfg), pvt=pvt, gaps=gaps, inline_js=False)
    assert r["ok"] and r["status"] == "qc_ready", r
    assert r["structured_qc"]["status"] == "captured", r["structured_qc"]
    assert r["structured_qc"]["engineering_acceptance"] == "not_evaluated"
    assert abs(r["metrics"]["psat_error_pct"]) < 0.5
    assert all(c["passed"] for c in r["checks"].values())
    from arsnt.pvt.tuning_evidence import read_stored
    from arsnt.core import models
    from contextlib import closing
    with closing(db.connect(cfg.database)) as source_con:
        stored = models.header(source_con, "fluid", r["version_id"])["spec_json"]
    observed = read_stored(stored)
    assert observed == r["tuning_evidence"]
    assert observed["reported_checks"] == r["checks"]
    assert observed["inputs"]["dl"] == fi["dl"]
    assert observed["engineering_acceptance"] == "not_evaluated"
    assert observed["schema"] == "arsnt.fluid_tuning_observation.v2"
    pair_checks = {c["check"]: c for c in observed["pair_coverage"]["checks"]}
    for key in ("bo", "rs", "mu_o"):
        assert pair_checks[key]["actual_pair_count"] > 0
        assert pair_checks[key]["legacy_aggregate"] == "consistent"
    assert json.loads((Path(r["qc_report"]).parent / "payload.json").read_bytes())["tuning_evidence"] == observed
    html = open(r["qc_report"]).read()
    assert "FieldA_Oil version 1" in html and "within tolerance" in html
    # Captured experiment evidence is available independently of rendered HTML.
    # The source is the actual pipeline payload, not a regenerated EOS or PVTO.
    from arsnt.validators.fluid_lab_match import evaluate_lab_matches
    evidence = evaluate_lab_matches(r["version_id"], (Path(r["qc_report"]).parent / "payload.json").read_bytes())
    assert evidence.source_state == "captured_payload" and evidence.version_id == r["version_id"]
    dl_bo = next(s for s in evidence.series if s.rule.lab_series == "dl" and s.rule.lab_column == "bo")
    viscosity = next(s for s in evidence.series if s.rule.lab_series == "viscosity")
    assert dl_bo.statistics.lab_count == len(fi["dl"]) and dl_bo.statistics.matched_count > 0
    assert viscosity.statistics.lab_count == len(fi["viscosity"]) and viscosity.statistics.matched_count > 0
    assert all(pair.model_candidates[0].pointer.startswith("/model/dl_lab_steps/")
               for pair in dl_bo.pairs if pair.state == "matched")
    pend = DataService("reviewer", cfg).list_pending_reviews()
    assert pend["pending"][0]["model_name"] == "FieldA_Oil"

    # Trace the actual notebook-backed version, before a deck exists.
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "Lab", "Fluid QC")
    con.execute("UPDATE study_tasks SET result_json = ? WHERE task = 'fluid'",
                (json.dumps({"version_id": r["version_id"]}),))
    doc = study_report.build(cfg, con, "Lab")
    page = study_report.to_html(doc)
    assert "Fluid model metrics (notebook QC)" in page and "Imported PVT" not in page
    metric = next(x for x in doc.nums if x.src.get("path") == ["metrics", "psat_error_pct"])
    assert metric.src["table"] == "fluid_model_versions" and metric.src["where"] == {"id": r["version_id"]}
    assert study_report.read_source(con, metric.src) == metric.value == round(r["metrics"]["psat_error_pct"], 4)


def test_html_build_captures_structured_qc_without_notebook(tmp_path, cfg, pvt, truth):
    from arsnt.fluid.review_registry import load_registered

    cfg = replace(cfg, qc_report="html")
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx", truth))
    svc = DataService("fluid", cfg)
    try:
        result = build_fluid_model(fi, "AutoQC", data=svc, pvt=pvt, gaps=gaps, inline_js=False)
        assert result["ok"] and result["status"] == "qc_ready", result
        detail = result["structured_qc"]
        assert detail["status"] == "captured", detail
        record, review = load_registered(cfg, result["version_id"], detail["review_id"])
        assert record.file_id == detail["file_id"]
        assert len(review.inventory.scopes) == 6
        assert review.inventory.engineering_acceptance == "not_evaluated"
        from arsnt.pvt.tuning_evidence import read_stored
        from arsnt.core import models
        assert read_stored(models.header(svc.con, "fluid", result["version_id"])["spec_json"]) == result["tuning_evidence"]
    finally:
        svc.con.close()


def test_tolerance_miss_stops_for_decision(tmp_path, cfg, pvt, truth):
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx", truth, bo_scale=1.08))
    data = DataService("fluid", cfg)
    no_regression = {"eos_regression": False}          # the decision path, not the EOS regression (#84)
    r = build_fluid_model(fi, "FieldA_Oil", data=data, pvt=pvt, gaps=gaps, inline_js=False, options=no_regression)
    assert not r["ok"] and r["status"] == "needs_decision" and not r["checks"]["bo"]["passed"]
    assert data.list_models(kind="fluid")["models"] == []  # nothing written
    assert next(o for o in r["tuning_evidence"]["observations"] if o["check"] == "bo")["comparison_result"] == "fail"
    assert r["tuning_evidence"]["engineering_acceptance"] == "not_evaluated"
    r = build_fluid_model(fi, "FieldA_Oil", data=data, pvt=pvt, gaps=gaps, inline_js=False, accept_tolerance_miss=True,
                          options=no_regression)
    assert r["ok"] and any("tolerance miss accepted" in a for a in r["assumptions"])
    assert next(o for o in r["tuning_evidence"]["observations"] if o["check"] == "bo")["comparison_result"] == "fail"
    assert r["tuning_evidence"]["engineering_acceptance"] == "not_evaluated"
    from arsnt.pvt.tuning_evidence import read_stored
    from arsnt.core import models
    captured = read_stored(models.header(data.con, "fluid", r["version_id"])["spec_json"])
    assert captured == r["tuning_evidence"]
    assert json.loads((Path(r["qc_report"]).parent / "payload.json").read_bytes())["tuning_evidence"] == captured


@pytest.mark.parametrize("explicit", [False, True])
def test_actual_summary_tune_captures_config_and_stage_source(cfg, truth, explicit):
    from arsnt.pvt import engine
    from arsnt.pvt.defaults import DEFAULT_STAGES

    spec, psat = truth
    cfg.tolerances = {"psat": .015, "bo": .025, "rs": .035, "mu_o": .12, "gor": .055}
    service = PVTService(cfg)
    stages = [engine.Stage(25., 38.), engine.Stage(1.01325, 15.56)] if explicit else DEFAULT_STAGES
    model = engine.separator_test(spec, stages)
    supplied = [{"pressure": s.pressure, "temperature": s.temperature} for s in stages]
    result = service.tune(service._store(spec), psat, measured_gor=model["gor_sm3_sm3"],
                          measured_bo=model["bo_at_pb"], stages=supplied if explicit else None,
                          regress_dl=False, recombine=False)
    record = result["tuning_evidence"]
    assert record["capture_state"] == "recorded"
    assert record["configured_tolerances"] == cfg.tolerances
    assert record["inputs"]["summary_stages"] == supplied
    assert record["inputs"]["summary_stage_source"] == ("explicit" if explicit else "default")
    assert record["reported_checks"] == result["checks"]
    by_key = {o["check"]: o for o in record["observations"]}
    assert by_key["gor"]["configured_tolerance"] == .055
    assert by_key["bo_fb"]["configured_tolerance"] == .025
    assert by_key["gor"]["comparison_result"] == ("pass" if result["checks"]["gor"]["passed"] else "fail")
    assert by_key["bo"]["reason"] == "dl_not_supplied"
    pair_checks = {c["check"]: c for c in record["pair_coverage"]["checks"]}
    assert pair_checks["gor"]["state"] == "complete_positive_targets"
    assert pair_checks["bo_fb"]["state"] == "complete_positive_targets"
    assert pair_checks["bo"]["state"] == "not_applicable"
    assert record["engineering_acceptance"] == "not_evaluated"


def test_tune_retains_final_comparator_operands_without_extra_engine_calls(monkeypatch):
    """Synthetic engine values, actual PVTService and engine.compare_dl logic."""
    from arsnt.pvt import engine

    calls = {"dl": 0, "mu": 0, "regress": 0, "viscosity_regress": 0}
    spec = default_spec()
    tuned = replace(spec, kij_c1_plus=0.01)
    regressed = replace(tuned, kij_c1_plus=0.02)
    final = replace(regressed, lbc_parameters=[1., 2., 3., 4., 5.])
    report = {"before": 0., "after": .01, "psat_before": 110.,
              "psat_after": 100., "psat_error_before": .1, "psat_error_after": 0.}
    monkeypatch.setattr(engine, "tune_psat", lambda spec, psat: (tuned, report))
    monkeypatch.setattr(engine, "saturation_pressure", lambda spec: 100.)

    def dl_model(spec, pressures):
        calls["dl"] += 1
        # A missing lab pressure stays missing; above-Psat lab point uses
        # saturation fallback. Initial miss is replaced with final checks.
        return [{"pressure": 100., "bo_d": 1.5 if spec == tuned else 1.,
                 "rs_d": 10., "oil_density": 800.}]

    def regress(spec, *args, **kwargs):
        calls["regress"] += 1
        return regressed, {"max_error_before": {"bo": .5, "rs": 0.},
                           "max_error_after": {"bo": 0., "rs": 0.}}

    def mu_model(spec, pressures):
        calls["mu"] += 1
        return [{"pressure": p, "mu_o": 1. if spec != final else 2.}
                for p in pressures]

    def regress_mu(spec, lab):
        calls["viscosity_regress"] += 1
        return final, {"points": 5, "max_error_before": -.5, "max_error_after": 0.}

    monkeypatch.setattr(engine, "simulate_dl", dl_model)
    monkeypatch.setattr(engine, "regress_bo_rs", regress)
    monkeypatch.setattr(engine, "simulate_viscosity", mu_model)
    monkeypatch.setattr(engine, "tune_viscosity", regress_mu)
    dl = [{"pressure": 101., "bo": 1., "rs": 10.},
          {"pressure": 50., "bo": 1., "rs": 10.}]
    viscosity = [{"pressure": p, "mu_o": 2.} for p in [100., 90., 80., 70., 60.]]
    pvt = PVTService()
    result = pvt.tune(pvt._store(spec), 100., lab_dl=dl, lab_viscosity=viscosity)
    assert calls == {"dl": 2, "mu": 2, "regress": 1, "viscosity_regress": 1}
    assert result["within_tolerance"]
    assert {key: value["error"] for key, value in result["checks"].items()} == {
        "psat": 0., "bo": 0., "rs": 0., "mu_o": 0.,
    }
    record = result["tuning_evidence"]
    checks = {c["check"]: c for c in record["pair_coverage"]["checks"]}
    assert checks["bo"]["state"] == "partial_positive_targets"
    assert checks["bo"]["basis_counts"]["at_saturation_fallback"] == 1
    assert checks["bo"]["legacy_aggregate"] == "consistent"
    assert checks["mu_o"]["state"] == "complete_positive_targets"
    assert record["comparison_capture"]["series"]["bo"][0]["model_value"] == 1.
    assert record["comparison_capture"]["series"]["mu_o"][0]["model_value"] == 2.
