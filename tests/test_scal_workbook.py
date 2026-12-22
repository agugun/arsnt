"""SCAL workbook: template, reader checks, the data manager's inbox load, and the res model built from it."""
import shutil

import pytest
from openpyxl import load_workbook

from arsnt.res.pipeline import scal_tables
from arsnt.res.scal_excel import read_scal, write_template
from tests.study_start import start_study


def test_template_example_reads_back(tmp_path):
    p = write_template(tmp_path / "scal.xlsx", example=True)
    types, unit, gaps = read_scal(p)
    assert unit == "METRIC"
    assert not [g for g in gaps if g["severity"] == "required"], gaps
    assert [t["satnum"] for t in types] == [1, 2]
    assert types[0]["swc"] == 0.15 and types[0]["source"] == "analogue field" and "swof" not in types[0]
    assert len(types[1]["swof"]) == 5 and types[1]["sgof"][-1]["krog"] == 0
    swof, sgof, notes = scal_tables(types)
    assert {r["satnum"] for r in swof} == {1, 2} and "measured tables (SCAL report 2024, plug 12)" in notes[1]


def test_empty_template_says_what_is_missing(tmp_path):
    types, unit, gaps = read_scal(write_template(tmp_path / "scal.xlsx"))
    assert types == [] and {g["item"] for g in gaps if g["severity"] == "required"} == {"unit_system", "RockTypes"}


def _edit(path, sheet, row, values):
    wb = load_workbook(path)
    for col, v in enumerate(values, start=1):
        wb[sheet].cell(row=row, column=col, value=v)
    wb.save(path)


def test_reader_rejects_what_would_break_the_tables(tmp_path):
    p = write_template(tmp_path / "scal.xlsx", example=True)
    _edit(p, "SWOF", 3, [2, 0.10, 0.02, 0.45, 1.0])        # Sw decreasing (0.15 -> 0.10)
    _edit(p, "RockTypes", 4, [4, "Tight", "corey", None, 0.5, 0.6])   # SATNUM gap (no 3), Swc + Sorw >= 1
    _edit(p, "RockTypes", 5, [5, "X", "lookup"])
    _, _, gaps = read_scal(p)
    req = " | ".join(g["message"] for g in gaps if g["severity"] == "required")
    assert "Sw must increase" in req and "Swc + Sorw must be below 1" in req
    assert "Method 'lookup'" in req and "SATNUM must run 1.." in req
    assert any("SATNUM 4: no source given" in g["message"] for g in gaps if g["severity"] == "recommended")


def test_tables_without_sgof_rows(tmp_path):
    p = write_template(tmp_path / "scal.xlsx", example=True)
    wb = load_workbook(p)
    wb["SGOF"].delete_rows(2, 10)
    wb.save(p)
    _, _, gaps = read_scal(p)
    assert any("has no rows in SGOF" in g["message"] for g in gaps if g["severity"] == "required")


def test_study_loads_the_workbook_and_res_uses_it(cfg, tmp_path):
    pytest.importorskip("lasio")
    from dataclasses import replace

    from arsnt.cli import _study_build
    from arsnt.core import db
    from arsnt.data import store
    from arsnt.servers.data_server import DataService, wrap
    from tests.study_data import write_raw

    cfg = replace(cfg, auto_approve=True)
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    con = db.connect(cfg.database)
    folder = start_study(cfg, name="FieldK", requirement="SCAL from a workbook")["study"]["folder"]
    write_raw(tmp_path / "raw")
    shutil.copytree(tmp_path / "raw", f"{folder}/inbox", dirs_exist_ok=True)
    p = write_template(f"{folder}/inbox/scal_report.xlsx", example=True)
    wb = load_workbook(p)          # one rock type only: the study's grid has one SATNUM region
    wb["RockTypes"].delete_rows(3)
    wb.properties.keywords = wb.properties.subject = None      # used as the study's data here (#252)
    wb.save(p)

    call("data", "start_task", name="FieldK")
    m = call("data", "load_study_data", name="FieldK")
    assert m["datasets"]["scal"]["rows"] == 1, m["datasets"]
    assert not [i for i in m["issues"] if i["modeler"] == "res" and i["severity"] == "required"], m["issues"]
    assert any("workbook is used" in i["message"] for i in m["issues"]) or "scal" not in (
        store.geo_spec(con, "FieldK") or {})
    assert store.res_spec(con, "FieldK")["scal"][0]["swc"] == 0.15
    lab = store.res_spec(con, "FieldK")["scal_lab"]            # the lab sheets, in the workbook's units (#495)
    assert lab["unit_system"] == "METRIC" and [s["series_id"] for s in lab["series"]] == ["P7-WO-D", "P7-GO-D"]
    assert call("res", "study_data_rows", name="FieldK", dataset="scal")["rows"][0]["unit_system"] == "METRIC"
    # the contacts read back as stored, with the geo spec named as their source (#98)
    from tests.test_geo_modeler import SPEC
    want = {k: SPEC["contacts"].get(k) for k in ("datum_depth", "datum_pressure", "owc_depth", "goc_depth")}
    back = call("res", "study_data_rows", name="FieldK", dataset="contacts")["rows"]
    assert [{k: r[k] for k in want} for r in back] == [want] and back[0]["source"] == "grid.json", back
    ds = call("res", "study_data", name="FieldK")["datasets"]["contacts"]
    assert ds["rows"] == 1 and ds["sources"] == ["grid.json"] and {k: ds[k] for k in want} == want, ds
    assert con.execute("SELECT category FROM data_files WHERE original = 'scal_report.xlsx'").fetchone()[0] == "scal"
    call("data", "complete_task", name="FieldK", result={})

    for kind in ("geo", "res"):
        call(kind, "start_task", name="FieldK")
        r = _study_build(cfg, con, kind, "FieldK")
        assert r["ok"], r
        call(kind, "complete_task", name="FieldK", result={"version_id": r["version_id"]})
    swc = con.execute("SELECT MIN(sw) FROM swof WHERE version_id = ?", (r["version_id"],)).fetchone()[0]
    assert swc == pytest.approx(0.15)
    stored = con.execute("SELECT series_id, source_sheet, source_row FROM rock_lab_series WHERE version_id = ? "
                         "ORDER BY source_row", (r["version_id"],)).fetchall()
    assert [tuple(x) for x in stored] == [("P7-WO-D", "LabSeries", 2), ("P7-GO-D", "LabSeries", 3)]
    assert con.execute("SELECT COUNT(*) FROM rock_lab_points WHERE version_id = ?",
                       (r["version_id"],)).fetchone()[0] == 7


def test_a_blank_pc_is_a_gap_and_an_assumption_an_explicit_0_is_not(tmp_path):
    """#99: the example's SWOF gives Pcow, its SGOF gives Pcog 0 explicitly; blanking them is said, twice."""
    p = write_template(tmp_path / "scal.xlsx", example=True)
    types, _, gaps = read_scal(p)
    assert not [g for g in gaps if "Pc" in g["message"]], gaps
    assert not [n for n in scal_tables(types)[2] if "Pc" in n]

    wb = load_workbook(p)
    for row in range(2, 7):
        wb["SGOF"].cell(row=row, column=5).value = None       # Pcog blank on every row
    wb["SWOF"].cell(row=3, column=5).value = None             # Pcow blank on one row
    wb.save(p)
    types, _, gaps = read_scal(p)
    pc = {g["item"]: (g["severity"], g["message"]) for g in gaps if "Pc" in g["message"]}
    assert pc == {"SGOF SATNUM 2": ("recommended", "SGOF for SATNUM 2: Pcog not given; 0, no capillary transition"),
                  "SWOF SATNUM 2": ("recommended", "SWOF for SATNUM 2: Pcow blank on 1 of 5 rows; 0 there")}
    swof, sgof, notes = scal_tables(types)
    assert [r["pcog"] for r in sgof if r["satnum"] == 2] == [0.0] * 5 and [r["pcow"] for r in swof if r["satnum"] == 2][1] == 0.0
    assert [n for n in notes if "Pc" in n] == ["SATNUM 2: Pcow not given on 1 of 5 rows; 0 used, no capillary transition",
                                               "SATNUM 2: Pcog not given; 0 used, no capillary transition"]


@pytest.mark.parametrize("sheet, row, col, value, want", [
    ("SGOF", 6, 3, 0.01, "SGOF for SATNUM 2: the last krog is 0.01 at Sg 0.7: the test stopped before residual oil. "
                         "Add the end point, krog 0 at Sg = 1 - Swc - Sorg"),
    ("SWOF", 6, 3, 0.02, "SWOF for SATNUM 2: the last krow is 0.02 at Sw 0.75: the test stopped before residual oil. "
                         "Add the end point, krow 0 at Sw = 1 - Sorw"),
    ("SWOF", 2, 2, 0.01, "SWOF for SATNUM 2: the first krw is 0.01, must be 0"),
    ("SGOF", 2, 1, 0.02, "SGOF for SATNUM 2: the first Sg is 0.02; the table must start at Sg 0"),
    ("SGOF", 4, 2, 0.5, "SGOF for SATNUM 2: krg must not fall as Sg rises"),
    ("SWOF", 4, 3, 0.5, "SWOF for SATNUM 2: krow must not rise as Sw rises"),
])
def test_what_the_res_validator_refuses_is_a_required_gap(tmp_path, sheet, row, col, value, want):
    """#100: these were recommended (or not checked), so the data manager said res was ready and the build failed."""
    p = write_template(tmp_path / "scal.xlsx", example=True)
    wb = load_workbook(p)
    wb[sheet].cell(row=row, column=col + 1).value = value
    wb.save(p)
    _, _, gaps = read_scal(p)
    req = [g["message"] for g in gaps if g["severity"] == "required"]
    assert any(m.startswith(want) for m in req), req


def test_a_gas_oil_table_completed_with_its_end_point_builds(cfg, tmp_path):
    """A lab that stopped at kro 0.008 (#58): required gap; with the end point added, no required gap
    and the res validator accepts the tables."""
    from arsnt.core import models
    from arsnt.core.db import connect
    from arsnt.validators.res import validate
    p = write_template(tmp_path / "scal.xlsx", example=True)
    wb = load_workbook(p)
    wb["RockTypes"].delete_rows(2)                                  # SATNUM 2 only, as SATNUM 1
    wb["RockTypes"].cell(row=2, column=1).value = 1
    for name in ("SWOF", "SGOF"):
        for r in range(2, wb[name].max_row + 1):
            wb[name].cell(row=r, column=1).value = 1
    wb["SGOF"].cell(row=6, column=4).value = 0.008                  # the last krog, at Sg 0.70
    wb.save(p)
    assert any("krog 0 at Sg = 1 - Swc - Sorg" in g["message"] for g in read_scal(p)[2] if g["severity"] == "required")
    wb = load_workbook(p)
    wb["SGOF"].append([1, 0.75, 0.8, 0.0, 0.0])                     # the end point: Swc 0.15, Sorg 0.10
    wb.save(p)
    types, _, gaps = read_scal(p)
    assert not [g for g in gaps if g["severity"] == "required"], gaps
    swof, sgof, _ = scal_tables(types)
    con = connect(cfg.database)
    geo = models.create_version(con, "geo", "BOX", dict(unit_system="METRIC", grid_type="cartesian", nx=2, ny=2,
                                                        nz=2, dx=100, dy=100, dz=10, tops=2600))["version_id"]
    models.write_tables(con, "geo", geo, "geo_properties", [
        dict(keyword=k, const_value=v) for k, v in (("PORO", 0.3), ("PERMX", 1000), ("PERMY", 1000), ("PERMZ", 100))])
    vid = models.create_version(con, "res", "BOX_RES", dict(unit_system="METRIC", geo_version_id=geo))["version_id"]
    for table, rows in (("swof", swof), ("sgof", sgof), ("rock", [dict(p_ref=268.56, cr=4.5e-5)]),
                        ("contacts", [dict(datum_depth=2582, datum_pressure=268.56, owc_depth=2692)])):
        models.write_tables(con, "res", vid, table, rows)
    errors = [f for f in validate(con, vid) if f["severity"] == "error"]
    assert not errors, errors
