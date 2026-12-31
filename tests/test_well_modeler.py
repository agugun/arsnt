"""Well modeler: CSV inputs -> well model -> review -> deck with MD completions and monthly history."""
import numpy as np
import pandas as pd
import pytest

from arsnt.core.models import header
from arsnt.core.warning_review import findings
from arsnt.deck.build import build_deck
from tests import spe1_models as hm
from arsnt.servers.data_server import DataService
from arsnt.well.ingest import min_curvature, monthly_history
from arsnt.well.pipeline import build_well_model


def test_min_curvature_vertical_and_build():
    x, y, z = min_curvature([0, 1000, 2000], [0, 0, 0], [0, 0, 0])
    assert np.allclose(z, [0, 1000, 2000]) and np.allclose(x, 0)
    x, y, z = min_curvature([0, 100], [0, 90], [0, 90])  # quarter circle, east
    assert x[-1] == pytest.approx(2 * 100 / np.pi, rel=1e-6) and z[-1] == pytest.approx(2 * 100 / np.pi, rel=1e-6)


def test_monthly_history_from_daily():
    wells = {"P1": {"well_type": "PRODUCER", "preferred_phase": "OIL"}}
    days = pd.date_range("2026-01-01", "2026-02-28")
    df = pd.DataFrame({"well_name": "P1", "date": days, "oil": 100.0, "water": 10.0, "gas": 8000.0, "hours": 12.0})
    ev = monthly_history(df, wells)
    assert len(ev) == 2 and ev[0]["oil_rate"] == pytest.approx(200.0)  # 31 days x 100 over 15.5 producing days


def write_inputs(d):
    """Two wells on SPE1's grid (tests/spe1_models.py: 304.8 m cells, 2537.46-2567.94 m deep): P1 deviated from the
    north-east corner column, I1 from the south-west one, each perforated through the three layers."""
    far, dz = 2950, 540
    pd.DataFrame([{"well_name": "P1", "type": "PRODUCER", "phase": "OIL", "x": far, "y": far, "ref_depth": 2000 + dz},
                  {"well_name": "I1", "type": "INJECTOR", "phase": "WATER", "x": 50, "y": 50, "ref_depth": 2000 + dz}]
                 ).to_csv(d / "wells.csv", index=False)
    rows = []
    for w, x0 in (("P1", float(far)), ("I1", 50.0)):
        for md, inc in ((0, 0), (1900 + dz, 0), (2000 + dz, 10), (2100 + dz, 20)):
            rows.append({"well_name": w, "md": md, "inc": inc, "azi": 45, "x0": x0, "y0": x0})
    pd.DataFrame(rows).to_csv(d / "surveys.csv", index=False)
    pd.DataFrame([{"well_name": "P1", "date": "2026-01-01", "top_md": 2001 + dz, "bottom_md": 2028 + dz},
                  {"well_name": "I1", "date": "2026-01-01", "top_md": 2001 + dz, "bottom_md": 2028 + dz}]
                 ).to_csv(d / "perfs.csv", index=False)
    days = pd.date_range("2026-01-01", "2026-06-30")
    pd.concat([pd.DataFrame({"well_name": "P1", "date": days, "oil": 400.0, "water": 20.0, "gas": 32000.0, "bhp": 180.0}),
               pd.DataFrame({"well_name": "I1", "date": days, "water_inj": 450.0})]).to_csv(d / "history.csv", index=False)
    pd.DataFrame([{"well_name": "P1", "date": "2026-07-01", "control": "ORAT", "rate": 400, "bhp": 100},
                  {"well_name": "I1", "date": "2026-07-01", "control": "RATE", "rate": 450, "bhp": 350}]).to_csv(d / "controls.csv", index=False)
    return {"wells": d / "wells.csv", "surveys": d / "surveys.csv", "perforations": d / "perfs.csv",
            "history": d / "history.csv", "controls": d / "controls.csv"}


def approve(cfg, kind, vid):
    rv = DataService("reviewer", cfg)
    rid = rv.get_qc_report(kind=kind, version_id=vid)["qc_report"]["id"]
    why = {f["finding"]: "test" for f in findings(rv.con, kind, header(rv.con, kind, vid)) if f["needs_justification"]}
    assert rv.approve(kind=kind, version_id=vid, qc_report_file_id=rid, justifications=why)["ok"]


@pytest.mark.skipif(pytest.importorskip("opm.io") is None, reason="needs opm")
def test_well_model_to_deck(cfg, tmp_path):
    r = build_well_model(cfg, {k: str(v) for k, v in write_inputs(tmp_path).items()}, "FieldT_Wells")
    assert r["ok"] and r["status"] == "qc_ready", r
    approve(cfg, "well", r["version_id"])
    f = hm.build_fluid(cfg, origin="built", name="FieldT_Oil")
    g = hm.build_geo(cfg, origin="built", name="FieldT_Geo")
    approve(cfg, "fluid", f["version_id"])
    approve(cfg, "geo", g["version_id"])
    r_ = hm.build_res(cfg, g["version_id"], origin="built", name="FieldT_Res")
    approve(cfg, "res", r_["version_id"])
    d = build_deck({"name": "FieldT", "fluid": "FieldT_Oil", "geo": "FieldT_Geo", "res": "FieldT_Res", "well": "FieldT_Wells",
                    "start_date": "2026-01-01", "end_date": "2027-01-01", "report": "monthly"}, cfg)
    assert d["ok"], d["validation_log"]
    text = open(d["path"]).read()
    assert "WCONHIST" in text and "WCONINJH" in text and "WCONPROD" in text
    assert " 'P1' 10 10 1 3 'OPEN'" in text   # MD 2541-2568 on a 45 deg path from (2950, 2950) lands in column (10, 10)


def test_deck_names():
    """A deck takes 8 characters of a well's name (#209): a longer one loses its block prefix and spaces, and is cut
    and numbered when still too long or taken."""
    from arsnt.well.names import deck_names
    assert deck_names(["15/9-F-12", "15/9-F-15 D", "15/9-F-11 T2", "P1", "15/9-F-1"]) == {
        "15/9-F-12": "F-12", "15/9-F-15 D": "F-15D", "15/9-F-11 T2": "F-11T2"}
    assert deck_names(["15/9-F-12", "16/9-F-12", "F-121"]) == {"15/9-F-12": "F-12", "16/9-F-12": "F-122"}
    assert deck_names(["A VERY LONG NAME"]) == {"A VERY LONG NAME": "AVERYLO1"}


def test_long_well_names_get_deck_names(cfg, tmp_path):
    """Volve's wells, 9 to 11 characters, build into a well model with deck names; the model records the map (#209)."""
    files = write_inputs(tmp_path)
    for k, p in files.items():
        p.write_text(p.read_text().replace("P1", "15/9-F-12").replace("I1", "15/9-F-15 D"))
    r = build_well_model(cfg, {k: str(v) for k, v in files.items()}, "Long_Wells")
    assert r["ok"], r
    said = [a for a in r["assumptions"] if "deck names" in a]
    assert said and "15/9-F-12 as F-12" in said[0] and "15/9-F-15 D as F-15D" in said[0], r["assumptions"]
    from arsnt.core import db
    con = db.connect(cfg.database)
    assert {w for (w,) in con.execute("SELECT well_name FROM wells WHERE version_id = ?", (r["version_id"],))} == {
        "F-12", "F-15D"}
    import json
    spec = json.loads(con.execute("SELECT spec_json FROM well_model_versions WHERE id = ?",
                                  (r["version_id"],)).fetchone()[0])
    assert spec["deck_names"] == {"15/9-F-12": "F-12", "15/9-F-15 D": "F-15D"}


def test_the_history_match_reads_the_study_s_history_under_deck_names(cfg, monkeypatch):
    """The run's summary names wells by their deck names: the study's history is read under them (#209)."""
    from arsnt.core import db, studies
    from arsnt.hm import service
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "DN", "deck names")
    sid = con.execute("SELECT id FROM studies WHERE name = 'DN'").fetchone()[0]
    src = con.execute("INSERT INTO data_sources(study_id, dataset, path, label) VALUES (?, 'history', 'h.csv', "
                      "'h.csv')", (sid,)).lastrowid
    con.executemany("INSERT INTO data_production(study_id, source_id, well_name, date, oil, hours) VALUES "
                    "(?, ?, ?, ?, 100.0, 24)", [(sid, src, "15/9-F-12", f"2026-01-{d:02d}") for d in (1, 2, 3)])
    monkeypatch.setattr(service, "deck_names", lambda con, run_id: {"15/9-F-12": "F-12"})
    src_, obs = service.observations(con, study="DN", run_id=1)
    assert src_ == "data_production" and set(obs["well"]) == {"F-12"}
    assert set(service.observations(con, study="DN", run_id=1, wells=["15/9-F-12"])[1]["well"]) == {"F-12"}
