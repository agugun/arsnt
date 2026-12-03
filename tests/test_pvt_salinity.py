"""A lab report without the water salinity (#72): blank stays blank, nothing invented in the database, and the
fresh water PVTW is a gap the user sees, not a silent 0."""
from openpyxl import load_workbook

from arsnt.core import db, studies
from arsnt.data import store
from arsnt.data.load import load
from arsnt.fluid.excel import read_lab_report, write_template
from tests.test_pvt_scn import lab_workbook


def salinity_gaps(gaps):
    return [g for g in gaps if g["item"] == "salinity_ppm"]


def with_salinity(path, value):
    wb = load_workbook(path)
    for row in wb["Info"].iter_rows(min_row=2):
        if row[0].value == "salinity_ppm":
            row[1].value = value
    wb.save(path)
    return path


def test_a_blank_salinity_is_a_gap_and_stays_blank(tmp_path):
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx"))
    assert fi["salinity_ppm"] is None
    assert [(g["severity"], g["message"]) for g in salinity_gaps(gaps)] == [
        ("recommended", "salinity not given; PVTW at 0 ppm (fresh water)")]


def test_a_given_salinity_and_an_explicit_zero_are_not_gaps(tmp_path):
    for value in (35000, 0):
        fi, gaps = read_lab_report(with_salinity(lab_workbook(tmp_path / f"lab{value}.xlsx"), value))
        assert fi["salinity_ppm"] == value and not salinity_gaps(gaps)
    fi, gaps = read_lab_report(write_template(tmp_path / "ex.xlsx", example=True))
    assert fi["salinity_ppm"] == 30000 and not salinity_gaps(gaps)


def test_the_data_manager_stores_no_salinity_and_warns(cfg):
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "P1", "no salinity in the report")
    lab_workbook(cfg.studies_dir / "P1" / "inbox" / "PVT P1.xlsx")
    load(con, "P1")
    assert con.execute("SELECT salinity_ppm FROM data_pvt_samples").fetchone()[0] is None    # not 0
    assert any(i["item"] == "salinity_ppm" and i["severity"] == "warning" for i in store.issues(con, "P1", "fluid"))
    fi, gaps = store.fluid_input(con, "P1")
    assert fi["salinity_ppm"] is None and salinity_gaps(gaps)
