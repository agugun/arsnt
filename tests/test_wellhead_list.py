"""A wellhead list is a wells table (#118): well name and x, y, with type and phase needed only for the wells that are
completed (perforations, controls or history), and checked there. A well with none of them serves its trajectory and
logs only: it stays out of the well model, and a warning names it."""
import pandas as pd

from arsnt.data.load import _role, canonical
from arsnt.well.ingest import read_inputs

HEADS = pd.DataFrame({"Wellbore": ["15/9-F-1", "15/9-F-7"], "Purpose": ["EXPLORATION"] * 2,
                      "Easting": [530202.25, 524587.38], "Northing": [6737678.0, 6747127.5], "KB (m)": [24.0, 25.0]})
SURVEYS = pd.DataFrame([{"well_name": w, "md": md, "x": x, "y": y, "tvd": md - 25}
                        for w, x, y in (("15/9-F-1", 530202.25, 6737678.0), ("15/9-F-7", 524587.38, 6747127.5),
                                        ("P1", 1700, 1700)) for md in (400.0, 2000.0)])


def test_a_wellhead_list_is_read_as_a_wells_table():
    assert _role(canonical(HEADS)) == "wells"
    for other, role in (({"WELL": ["A"], "HORIZON": ["Top"], "X": [1], "Y": [2], "TVDSS": [3]}, "tops"),
                        ({"WELL": ["A"], "MD": [1], "X": [1], "Y": [2], "TVD": [3]}, "surveys")):
        assert _role(canonical(pd.DataFrame(other))) == role


def test_wells_with_nothing_completed_are_read_and_the_gaps_show():
    wells = canonical(HEADS).rename(columns={"type": "type"})
    r = read_inputs({"wells": wells, "surveys": SURVEYS[SURVEYS["well_name"] != "P1"]})
    items = {g["item"]: g for g in r["gaps"]}
    assert items["perforations"]["severity"] == "required"
    assert items["history/controls"]["severity"] == "recommended"
    assert not [g for g in r["gaps"] if g["severity"] == "required" and g["item"] in ("15/9-F-1", "15/9-F-7")]


def test_a_completed_well_needs_a_type_and_phase_the_deck_takes():
    wells = pd.concat([canonical(HEADS), pd.DataFrame([{"well_name": "P1", "type": "EXPLORATION", "x": 1700,
                                                        "y": 1700}])], ignore_index=True)
    perfs = pd.DataFrame([{"well_name": "P1", "date": "2026-01-01", "top_md": 1500, "bottom_md": 1600}])
    r = read_inputs({"wells": wells, "surveys": SURVEYS, "perforations": perfs})
    req = [g["message"] for g in r["gaps"] if g["severity"] == "required"]
    assert "P1 is completed but its type is EXPLORATION: PRODUCER or INJECTOR" in req
    assert "P1 is completed but its phase is not given: OIL, WATER, GAS, LIQ" in req
    warn = [g["message"] for g in r["gaps"] if g["item"] == "wells"]
    assert warn and "2 well(s) with no perforations, controls or history" in warn[0] and "15/9-F-1" in warn[0]
    assert [w["well_name"] for w in r["wells"]] == ["P1"]
    assert {t["well_name"] for t in r["well_trajectory"]} == {"P1"}


def test_typed_wells_as_before():
    wells = pd.DataFrame([{"well_name": "P1", "type": "producer", "phase": "oil", "x": 1700, "y": 1700}])
    perfs = pd.DataFrame([{"well_name": "P1", "date": "2026-01-01", "top_md": 1500, "bottom_md": 1600}])
    r = read_inputs({"wells": wells, "surveys": SURVEYS[SURVEYS["well_name"] == "P1"], "perforations": perfs})
    assert not [g for g in r["gaps"] if g["severity"] == "required"], r["gaps"]
    assert r["wells"][0]["well_type"] == "PRODUCER" and r["wells"][0]["preferred_phase"] == "OIL"
