"""Inclination/azimuth surveys start at the wellhead and are given in TVDSS (#119): minimum curvature measures TVD from
the MD datum (the rig floor), and the wells table's KB brings it to sea level. No start point is a required gap; no KB a
warning that the MD datum is taken as sea level."""
import math

import numpy as np
import pandas as pd

from arsnt.data.load import canonical
from arsnt.well.ingest import read_inputs, surveys

KB = 25.0
HEAD = (526926.06, 6758503.5)


def slanted(name="15/9-F-8", inc=30.0, azi=60.0):
    """A straight 30-degree slant from the first station (vertical above it): minimum curvature is exact on it."""
    md = np.arange(400.0, 2001.0, 25.0)
    return pd.DataFrame({"well_name": name, "md": md, "inc": inc, "azi": azi}), md


def truth(md, inc=30.0, azi=60.0):
    along = md - md[0]
    tvd_rkb = md[0] + along * math.cos(math.radians(inc))
    h = along * math.sin(math.radians(inc))
    return HEAD[0] + h * math.sin(math.radians(azi)), HEAD[1] + h * math.cos(math.radians(azi)), tvd_rkb - KB


def test_with_its_wellhead_and_kb_the_survey_is_in_tvdss():
    df, md = slanted()
    gaps = []
    t = pd.DataFrame(surveys(df, {"15/9-F-8": (*HEAD, KB)}, gaps))
    x, y, z = truth(md)
    assert np.abs(t["x"] - x).max() < 1e-6 and np.abs(t["y"] - y).max() < 1e-6 and np.abs(t["tvd"] - z).max() < 1e-6
    assert t["tvd"].iloc[0] == 400.0 - KB and not gaps


def test_no_start_point_is_a_required_gap_and_no_kb_a_warning():
    df, _ = slanted()
    gaps = []
    surveys(df, {"15/9-F-8": (None, None, None)}, gaps)
    by = {g["severity"]: g["message"] for g in gaps}
    assert "needs its start point" in by["required"] and "no KB in the wells table" in by["warning"]
    gaps = []
    t = pd.DataFrame(surveys(df.assign(x0=HEAD[0], y0=HEAD[1]), {}, gaps))    # x0, y0 in the survey: no gap for that
    assert [g["severity"] for g in gaps] == ["warning"] and t["x"].iloc[0] == HEAD[0]


def test_a_wellhead_list_with_kb_places_the_survey():
    heads = canonical(pd.DataFrame({"Wellbore": ["15/9-F-8"], "Purpose": ["EXPLORATION"], "Easting": [HEAD[0]],
                                    "Northing": [HEAD[1]], "KB (m)": [KB]}))
    assert "kb" in heads.columns
    df, md = slanted()
    r = read_inputs({"wells": heads, "surveys": df})
    t = pd.DataFrame(r["well_trajectory"])
    assert np.abs(t["tvd"] - truth(md)[2]).max() < 1e-6
    assert not [g for g in r["gaps"] if g["item"] == "15/9-F-8"], r["gaps"]
