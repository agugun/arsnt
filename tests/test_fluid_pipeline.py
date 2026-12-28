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
    finally:
        svc.con.close()


def test_tolerance_miss_stops_for_decision(tmp_path, cfg, pvt, truth):
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx", truth, bo_scale=1.08))
    data = DataService("fluid", cfg)
    no_regression = {"eos_regression": False}          # the decision path, not the EOS regression (#84)
    r = build_fluid_model(fi, "FieldA_Oil", data=data, pvt=pvt, gaps=gaps, inline_js=False, options=no_regression)
    assert not r["ok"] and r["status"] == "needs_decision" and not r["checks"]["bo"]["passed"]
    assert data.list_models(kind="fluid")["models"] == []  # nothing written
    r = build_fluid_model(fi, "FieldA_Oil", data=data, pvt=pvt, gaps=gaps, inline_js=False, accept_tolerance_miss=True,
                          options=no_regression)
    assert r["ok"] and any("tolerance miss accepted" in a for a in r["assumptions"])
