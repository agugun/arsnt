"""OpenWorks well exports, as Equinor gives Volve's: well picks as tops (#189) and perforations (#190)."""
import re

import pytest

from arsnt.core import db, studies
from arsnt.data import openworks
from arsnt.data.load import load

PICKS = """# Qlf column
# ER: Eroded
# FP: Faulted pick
# NR: Not reached


Well NO 15/9-F-12
  Well name                Surface name                             Obs#  Qlf MD       TVD      TVDSS    TWT      Dip    Azi    Easting   Northing  Intrp
  ------------------------ ---------------------------------------- ----- --- -------- -------- -------- -------- ------ ------ --------- --------- -----
  NO 15/9-F-12             Draupne Fm. Top                          1     ER  3102.00  2859.16  -2804.26 2508.95                435010.0  6478279.9 STAT 
  NO 15/9-F-12             Hugin Fm. VOLVE Top                      1         3126.00  2873.29  -2818.39 2516.80                435029.3  6478277.7 STAT 
  NO 15/9-F-12             Hugin Fm. VOLVE Base                     1     FP  3280.34  2964.53  -2909.63 2572.40                435151.6  6478255.6 STAT 

Well NO 15/9-F-14
  Well name                Surface name                             Obs#  Qlf MD       TVD      TVDSS    TWT      Dip    Azi    Easting   Northing  Intrp
  ------------------------ ---------------------------------------- ----- --- -------- -------- -------- -------- ------ ------ --------- --------- -----
  NO 15/9-F-14             Hugin Fm. VOLVE Top                      1         3255.00  3006.18  -2951.28                        434877.8  6478422.5 STAT 
  NO 15/9-F-14             Hugin Fm. VOLVE Top                      2         3400.00  3010.00  -2955.10                        434977.8  6478422.5 STAT 
  NO 15/9-F-14             Hugin Fm. VOLVE Base                     1     NR  3500.00  3100.00  -3045.10                        435077.8  6478422.5 STAT 
"""

PERFS = """Row      Well name                 Top formation                  Perf obs#      Compl obs#     Top MD         Base MD        Top TVD        Base TVD       Top TVDSS      Base TVDSS     Top easting      Top northing     Perf type    Perf date      Current status   Current status date      Remark
1        NO 15/9-F-12              Hugin Fm. VOLVE                1                             3130.68        3147.08        2876.04        2885.71        -2821.14       -2830.81       435033.03        6478277.29       GUN
2        NO 15/9-F-1 B             Hugin Fm. VOLVE                1                             3600.00        3620.00        3000.00        3010.00        -2945.00       -2955.00       435033.03        6478277.29       GUN          2013-10-01     OPEN
3        NO 15/9-F-1 B             Hugin Fm. VOLVE                2                             3640.00        3650.00        3020.00        3025.00        -2965.00       -2970.00       435033.03        6478277.29       GUN          2013-10-02     SQUEEZED         2014-01-01
4        NO 15/9-F-4               Hugin Fm. VOLVE                2                             3422.00                       3087.34
"""


def test_picks_are_tops(tmp_path):
    p = tmp_path / "Well_picks.dat"
    p.write_text(PICKS)
    assert openworks.is_picks(p) and not openworks.is_perforations(p)
    t = openworks.read_picks(p)
    assert t[["well_name", "surface"]].values.tolist() == [["NO 15/9-F-12", "Hugin Fm. VOLVE Top"],
                                                          ["NO 15/9-F-12", "Hugin Fm. VOLVE Base"],
                                                          ["NO 15/9-F-14", "Hugin Fm. VOLVE Top"]]
    assert t["tvd"].tolist() == [2818.39, 2909.63, 2951.28] and t["x"].iloc[0] == 435029.3   # TVDSS, positive down
    notes = t.attrs["notes"]
    assert any("Draupne Fm. Top: eroded (ER)" in n for n in notes) and any("not reached (NR)" in n for n in notes)
    assert any("crossed again (Obs# 2)" in n for n in notes) and len(notes) == 3


def test_perforations(tmp_path):
    p = tmp_path / "Well_perforations.dat"
    p.write_text(PERFS)
    assert openworks.is_perforations(p) and not openworks.is_picks(p)
    f = openworks.read_perforations(p)
    assert f["top_md"].tolist() == [3130.68, 3600.0, 3640.0] and f["bottom_md"].tolist() == [3147.08, 3620.0, 3650.0]
    assert f["date"].isna().tolist() == [True, False, False] and f["state"].tolist() == ["OPEN", "OPEN", "SHUT"]
    assert f.attrs["notes"] == ["NO 15/9-F-1 B 3640.00-3650.00 m MD: status SQUEEZED, read as SHUT",
                                "NO 15/9-F-4: no top or base MD (3422.00 to -), left out"]


def test_loaded_as_tops_and_perforations_dated_by_the_history(cfg, tmp_path):
    import pandas as pd
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "OW", "OpenWorks exports")
    inbox = cfg.studies_dir / "OW" / "inbox"
    plain = lambda t: re.sub(r"NO (15/9-\S+(?: B)?)", lambda m: m.group(1) + "   ", t)  # noqa: E731  (widths kept)
    (inbox / "Well_picks.dat").write_text(plain(PICKS))
    (inbox / "Well_perforations.dat").write_text(plain(PERFS))
    pd.DataFrame({"Well": ["15/9-F-12"] * 3, "Date": ["2008-01-01", "2008-02-01", "2008-03-01"],
                  "Oil": [0.0, 100.0, 200.0]}).to_csv(inbox / "history.csv", index=False)
    m = load(con, "OW")
    got = {(w, s): t for w, s, t in con.execute("SELECT well_name, surface, tvd FROM data_tops")}
    assert got == {("15/9-F-12", "Hugin Fm. VOLVE Top"): 2818.39, ("15/9-F-12", "Hugin Fm. VOLVE Base"): 2909.63,
                   ("15/9-F-14", "Hugin Fm. VOLVE Top"): 2951.28}, got
    perfs = con.execute("SELECT well_name, date, top_md, state FROM data_perforations ORDER BY top_md").fetchall()
    assert [tuple(r) for r in perfs] == [("15/9-F-12", "2008-02-01", 3130.68, "OPEN"),
                                        ("15/9-F-1 B", "2013-10-01", 3600.0, "OPEN"),
                                        ("15/9-F-1 B", "2013-10-02", 3640.0, "SHUT")]
    msgs = [i["message"] for i in m["issues"]]
    assert any("15/9-F-12: 1 perforation(s) with no date, open from its first production or injection, 2008-02-01"
               in x for x in msgs), msgs
    assert any("3 row(s) left out or changed" in x for x in msgs) and "Well_picks.dat" not in m["unrecognised"]
    assert not [i for i in m["issues"] if i["severity"] == "required" and "with no date" in i["message"]]


@pytest.mark.parametrize("name", ["Well_picks_Volve_v1.dat", "Well_perforations_Volve.dat"])
def test_volve_files_when_there(name):
    import os
    from pathlib import Path
    root = Path(os.environ.get("VOLVE_RAW", "/nonexistent")) / "Geophysical_Interpretations" / "Wells" / name
    if not root.exists():
        pytest.skip("Volve's raw data isn't here (VOLVE_RAW)")
    df = openworks.read_picks(root) if "picks" in name else openworks.read_perforations(root)
    assert len(df) == (320 if "picks" in name else 47)
