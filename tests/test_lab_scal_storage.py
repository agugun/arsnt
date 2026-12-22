"""Lab SCAL storage (#495): the SCAL workbook's optional LabSeries / LabPoints sheets, their structural checks, the
rows stored with a res version in its unit system, and the model tables left exactly as they were."""
import json
from contextlib import closing

import pytest
from openpyxl import load_workbook

from arsnt.core import db
from arsnt.core.errors import ToolError
from arsnt.deck.units import PSI
from arsnt.res.lab_scal import from_spec, read_lab
from arsnt.res.scal_excel import read_scal, write_template

FT = 0.3048


def _read(p):
    types, unit, gaps = read_scal(p)
    lab, lab_gaps = read_lab(p, unit, {t["satnum"] for t in types})
    return types, lab, gaps, lab_gaps


def _cell(p, sheet, row, col, value):
    wb = load_workbook(p)
    wb[sheet].cell(row=row, column=col).value = value      # cell(value=None) would leave the cell as it was
    wb.save(p)


def _required(gaps):
    return " | ".join(g["message"] for g in gaps if g["severity"] == "required")


# ------------------------------------------------------------------ workbook
def test_the_example_reads_back_with_source_rows(tmp_path):
    types, lab, gaps, lab_gaps = _read(write_template(tmp_path / "s.xlsx", example=True))
    assert not _required(gaps + lab_gaps), gaps + lab_gaps
    assert lab["unit_system"] == "METRIC"
    assert [(s["series_id"], s["satnum"], s["system"], s["branch"], s["basis"], s["conditions"], s["source_row"])
            for s in lab["series"]] == [("P7-WO-D", 1, "water-oil", "drainage", "raw", "laboratory", 2),
                                        ("P7-GO-D", 1, "gas-oil", "drainage", "raw", "laboratory", 3)]
    assert [(p["series_id"], p["s"], p["source_row"]) for p in lab["points"]][:2] == [("P7-WO-D", 0.2, 2),
                                                                                      ("P7-WO-D", 0.35, 3)]
    assert len(lab["points"]) == 7 and lab["points"][-1]["pc"] is None


def test_a_workbook_without_lab_data_is_unchanged(tmp_path):
    """The empty template's lab sheets, or a workbook from before #495 with no lab sheets: no lab data, and
    read_scal reads exactly what it read before."""
    p = write_template(tmp_path / "s.xlsx", example=True)
    before = read_scal(p)
    wb = load_workbook(p)
    for s in ("LabSeries", "LabPoints"):
        del wb[s]
    wb.save(tmp_path / "old.xlsx")
    assert read_scal(tmp_path / "old.xlsx") == before
    assert read_lab(tmp_path / "old.xlsx", "METRIC", {1, 2}) == (None, [])
    assert read_lab(write_template(tmp_path / "empty.xlsx"), None, set()) == (None, [])


def test_one_lab_sheet_without_the_other_is_required(tmp_path):
    p = write_template(tmp_path / "s.xlsx", example=True)
    wb = load_workbook(p)
    del wb["LabPoints"]
    wb.save(p)
    lab, gaps = read_lab(p, "METRIC", {1, 2})
    assert lab is None and "LabSeries without LabPoints" in _required(gaps)


@pytest.mark.parametrize("sheet, row, col, value, want", [
    ("LabSeries", 2, 1, "P7-GO-D", "given twice"),
    ("LabSeries", 2, 3, 3, "SATNUM 3 is not among the rock types"),
    ("LabSeries", 2, 3, 1.5, "must be an integer >= 1"),
    ("LabSeries", 2, 7, "oil-water", "system 'oil-water' must be one of"),
    ("LabSeries", 2, 8, "secondary drainage", "branch 'secondary drainage' must be one of"),
    ("LabSeries", 2, 9, "smoothed", "basis 'smoothed' must be one of"),
    ("LabSeries", 2, 12, "ambient", "conditions 'ambient' must be one of"),
    ("LabSeries", 2, 12, None, "Conditions (laboratory or reservoir) is required"),
    ("LabSeries", 2, 2, None, "Sample ID is required"),
    ("LabSeries", 2, 6, "deep", "depth 'deep' is not a number"),
    ("LabPoints", 3, 1, "P99", "series 'P99' is not in LabSeries"),
    ("LabPoints", 3, 2, 1.2, "S 1.2 must be within 0-1"),
    ("LabPoints", 3, 2, -0.1, "S -0.1 must be within 0-1"),
    ("LabPoints", 3, 2, None, "S is required"),
    ("LabPoints", 3, 3, "n/a", "kr 'n/a' is not a number"),
])
def test_each_structural_gap_is_required(tmp_path, sheet, row, col, value, want):
    p = write_template(tmp_path / "s.xlsx", example=True)
    _cell(p, sheet, row, col, value)
    assert want in _required(_read(p)[3])


def test_a_point_with_no_kr_and_no_pc_is_required(tmp_path):
    p = write_template(tmp_path / "s.xlsx", example=True)
    for col in (3, 4, 5):
        _cell(p, "LabPoints", 3, col, None)
    assert "LabPoints row 3: the point has no kr and no Pc" in _required(_read(p)[3])


def test_missing_descriptions_are_recommended_not_required(tmp_path):
    p = write_template(tmp_path / "s.xlsx", example=True)
    for col in (5, 6, 11, 13, 14, 15):            # well, depth, test method, fluid pair, temperature, pressure
        _cell(p, "LabSeries", 2, col, None)
    wb = load_workbook(p)
    wb["LabPoints"].delete_rows(6, 3)               # P7-GO-D's points
    wb.save(p)
    gaps = _read(p)[3]
    assert not _required(gaps), gaps
    rec = " | ".join(g["message"] for g in gaps if g["severity"] == "recommended")
    assert "series 'P7-WO-D' has no Well, Depth, Test method, Fluid pair, Temperature, Pressure" in rec
    assert "series 'P7-GO-D' has no points" in rec


def test_no_engineering_threshold_is_applied(tmp_path):
    """kr above 1, a rising kr, a negative Pc: evidence as measured; only the saturation domain is structural."""
    p = write_template(tmp_path / "s.xlsx", example=True)
    _cell(p, "LabPoints", 3, 3, 1.4)
    _cell(p, "LabPoints", 4, 4, 0.9)
    _cell(p, "LabPoints", 4, 5, -0.3)
    assert not _required(_read(p)[3])


# ------------------------------------------------------------------ units and rows
def _lab(unit="METRIC"):
    series = {"series_id": "A", "sample_id": "S1", "satnum": 1, "system": "water-oil", "branch": "imbibition",
              "basis": "corrected", "conditions": "reservoir", "depth": 1000.0, "temperature": 212.0,
              "pressure": 3000.0, "fluid_pair": "oil-brine"}
    return {"unit_system": unit, "series": [series, dict(series, series_id="B", system="gas-oil")],
            "points": [{"series_id": "A", "s": 0.3, "kr": 0.1, "kr_oil": 0.5, "pc": 10.0},
                       {"series_id": "B", "s": 0.2, "kr": 0.2, "kr_oil": 0.3, "pc": None},
                       {"series_id": "A", "s": 0.5, "kr": 0.2, "kr_oil": None, "pc": None}]}


def test_rows_in_the_version_unit_system_with_the_source_recorded():
    s, p, gaps = from_spec(_lab("FIELD"), {1}, "METRIC")
    assert not _required(gaps)
    a = s[0]
    assert a["source_unit_system"] == "FIELD" and a["source_sheet"] == "spec" and a["source_row"] is None
    assert a["depth"] == pytest.approx(1000 * FT) and a["temperature"] == pytest.approx(100.0)
    assert a["pressure"] == pytest.approx(3000 * PSI)
    assert [(r["series_id"], r["seq"]) for r in p] == [("A", 1), ("B", 1), ("A", 2)]
    assert p[0]["pc"] == pytest.approx(10 * PSI) and (p[0]["krw"], p[0]["krow"], p[0]["krg"]) == (0.1, 0.5, None)
    assert (p[1]["krg"], p[1]["krog"], p[1]["krw"], p[1]["pc"]) == (0.2, 0.3, None, None)
    same, _, _ = from_spec(_lab("METRIC"), {1}, "METRIC")
    assert (same[0]["depth"], same[0]["temperature"], same[0]["source_unit_system"]) == (1000.0, 212.0, "METRIC")
    to_field, pts, _ = from_spec(_lab("METRIC"), {1}, "FIELD")
    assert to_field[0]["temperature"] == pytest.approx(212 * 1.8 + 32) and pts[0]["pc"] == pytest.approx(10 / PSI)


def test_a_spec_without_scal_lab_has_no_rows_and_a_bad_one_refuses():
    assert from_spec(None, {1}, "METRIC") == ([], [], [])
    assert "scal_lab must be an object" in _required(from_spec([], {1}, "METRIC")[2])
    s, p, gaps = from_spec(_lab(None), {1}, "METRIC")
    assert (s, p) == ([], []) and "unit_system" in _required(gaps)


# ------------------------------------------------------------------ the res build
def _lab_spec():
    return {"unit_system": "FIELD", "series": _lab()["series"], "points": _lab()["points"]}


def test_the_build_stores_the_rows_and_leaves_the_model_tables_alone(cfg):
    from tests import spe1_models as m
    geo = m.build_geo(cfg)["version_id"]
    plain = m.build_res_model_with(cfg, geo, "LAB_NONE")
    lab = m.build_res_model_with(cfg, geo, "LAB_SOME", scal_lab=_lab_spec())
    with closing(db.connect(cfg.database)) as c:
        def tables(v, t, cols):
            return [tuple(r) for r in c.execute(f"SELECT {cols} FROM {t} WHERE version_id = ? ORDER BY rowid", (v,))]
        for t, cols in (("swof", "satnum, sw, krw, krow, pcow"), ("sgof", "satnum, sg, krg, krog, pcog"),
                        ("rock", "region, p_ref, cr")):
            assert tables(plain, t, cols) == tables(lab, t, cols)
        assert tables(plain, "rock_lab_series", "series_id") == []
        series = [dict(r) for r in c.execute("SELECT * FROM rock_lab_series WHERE version_id = ? ORDER BY series_id",
                                             (lab,))]
        assert [(s["series_id"], s["system"], s["source_unit_system"]) for s in series] == [
            ("A", "water-oil", "FIELD"), ("B", "gas-oil", "FIELD")]
        assert series[0]["pressure"] == pytest.approx(3000 * PSI)     # SPE1M is METRIC
        pts = c.execute("SELECT series_id, seq, saturation, krw, krg, pc FROM rock_lab_points WHERE version_id = ? "
                        "ORDER BY series_id, seq", (lab,)).fetchall()
        assert [tuple(r)[:5] for r in pts] == [("A", 1, 0.3, 0.1, None), ("A", 2, 0.5, 0.2, None),
                                               ("B", 1, 0.2, None, 0.2)]
        assert pts[0]["pc"] == pytest.approx(10 * PSI)
        assert json.loads(c.execute("SELECT spec_json FROM res_model_versions WHERE id = ?", (lab,)).fetchone()[0]
                          )["res_spec"]["scal_lab"] == _lab_spec()
        # frozen with the version (submitted for review by build_res_model_with)
        with pytest.raises(Exception, match="frozen"):
            c.execute("UPDATE rock_lab_points SET krw = 0.9 WHERE version_id = ?", (lab,))


def test_the_build_refuses_a_lab_series_whose_satnum_is_not_a_rock_type(cfg):
    from arsnt.res.pipeline import build_res_model
    from tests import spe1_models as m
    geo = m.build_geo(cfg)["version_id"]
    bad = _lab_spec()
    bad["series"] = [dict(bad["series"][0], satnum=2), bad["series"][1]]
    spec = {"contacts": {"datum_depth": m.DATUM_DEPTH, "datum_pressure": m.DATUM_P, "owc_depth": m.OWC},
            "scal_lab": bad}
    with pytest.raises(ToolError, match="SATNUM 2 is not among the rock types"):
        build_res_model(cfg, name="LAB_BAD", geo_version_id=geo, spec=spec)


def test_res_build_scal_cli_carries_the_lab_sheets(cfg, tmp_path, monkeypatch):
    """res build --scal: the workbook's lab sheets go with its rock types, replacing any scal_lab in the spec."""
    from arsnt import cli
    from arsnt.res import pipeline
    seen = {}

    def fake(cfg_, spec, **k):
        seen.update(spec)
        return {"ok": True}
    monkeypatch.setattr(pipeline, "build_res_model", fake)
    monkeypatch.setattr(cli.cfgmod, "load", lambda _: cfg)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"contacts": {}, "scal_lab": {"stale": True}}))
    wb = write_template(tmp_path / "s.xlsx", example=True)
    args = type("A", (), dict(config=None, from_proposal=None, spec=str(spec), name="N", geo_version=1,
                              scal=str(wb), description=None))
    with pytest.raises(SystemExit) as e:
        cli.cmd_res_build(args)
    assert e.value.code == 0
    assert seen["scal_lab"] == read_lab(wb, "METRIC", {1, 2})[0]
    load = load_workbook(wb)
    for s in ("LabSeries", "LabPoints"):
        del load[s]
    load.save(wb)
    seen.clear()
    with pytest.raises(SystemExit):
        cli.cmd_res_build(args)
    assert "scal_lab" not in seen


# ------------------------------------------------------------------ migration
def test_the_migration_adds_the_tables_to_an_earlier_database(tmp_path):
    path = tmp_path / "old.db"
    db.init_db(path)
    with closing(db.connect(path)) as con:
        from arsnt.core import models
        geo = models.create_version(con, "geo", "G", dict(unit_system="METRIC", grid_type="cartesian", nx=1, ny=1,
                                                          nz=1, dx=1, dy=1, dz=1, tops=1000))["version_id"]
        vid = models.create_version(con, "res", "R", dict(unit_system="METRIC", geo_version_id=geo))["version_id"]
        for t in ("rock_lab_points", "rock_lab_series"):          # a database from before #495
            for op in ("insert", "update", "delete"):
                con.execute(f"DROP TRIGGER lock_{t}_{op}")
            con.execute(f"DROP TABLE {t}")
        con.execute("ALTER TABLE data_scal DROP COLUMN lab_json")
        assert db.pending(con) == ["res_lab_scal"]
        assert db.migrate(con) == ["res_lab_scal"]
        assert con.execute("SELECT COUNT(*) FROM rock_lab_series WHERE version_id = ?", (vid,)).fetchone()[0] == 0
        assert "lab_json" in [r[1] for r in con.execute("PRAGMA table_info(data_scal)")]
        with pytest.raises(Exception, match="CHECK"):
            con.execute("INSERT INTO rock_lab_series(version_id, series_id, sample_id, satnum, system, branch, "
                        "basis, conditions, source_unit_system, source_sheet) VALUES (?, 'A', 'S', 1, 'oil', "
                        "'drainage', 'raw', 'laboratory', 'METRIC', 'spec')", (vid,))
