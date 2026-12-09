"""Formation tops as the Norwegian Offshore Directorate's FactPages publish them (#109): the well column is 'Well identifier' and Z is TVDSS as an elevation
(negative). They load as tops with tvd = -Z, and a warning says so; a Z with both signs is a required gap; a TVDSS
column that is negative (an onshore top above sea level) is taken as given."""
import shutil

import pandas as pd
import pytest

from arsnt.core import db
from tests.study_start import start_study


def _load(cfg, tmp_path, name, edit):
    pytest.importorskip("lasio")
    from arsnt.servers.data_server import DataService, wrap
    from tests.study_data import write_raw
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = start_study(cfg, name=name, requirement="FactPages tops")["study"]["folder"]
    raw = tmp_path / name
    write_raw(raw)
    picks = pd.read_csv(raw / "picks.csv")
    (raw / "picks.csv").unlink()
    edit(picks).to_excel(raw / "NPD_Lithostratigraphy.xlsx", index=False)
    shutil.copytree(raw, f"{folder}/inbox", dirs_exist_ok=True)
    call("data", "start_task", name=name)
    m = call("data", "load_study_data", name=name)
    sid = db.connect(cfg.database).execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]
    rows = db.connect(cfg.database).execute("SELECT well_name, surface, tvd FROM data_tops WHERE study_id = ? "
                                            "ORDER BY well_name, surface", (sid,)).fetchall()
    return picks, m, [tuple(r) for r in rows]


def factpages(p: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({"Well identifier": p["WELL"], "Surface": p["HORIZON"], "X": p["EASTING"],
                         "Y": p["NORTHING"], "Z": -p["TVDSS"], "MD": p["TVDSS"] + 25, "Interpreter": "NPD"})


def test_factpages_tops_load_with_tvd_from_the_elevation(cfg, tmp_path):
    picks, m, rows = _load(cfg, tmp_path, "FactPagesTops", factpages)
    want = sorted((r.WELL, r.HORIZON, float(r.TVDSS)) for r in picks.itertuples())
    assert rows == want
    assert any("Z is negative throughout" in i["message"] and i["severity"] == "warning" for i in m["issues"])
    assert not [i for i in m["issues"] if i["item"] == "tops" and i["severity"] == "required"], m["issues"]


def test_a_z_with_both_signs_is_a_required_gap(cfg, tmp_path):
    def mixed(p):
        s = factpages(p)
        s.loc[0, "Z"] = -s.loc[0, "Z"]
        return s
    _, m, rows = _load(cfg, tmp_path, "MixedZ", mixed)
    assert rows == []
    assert any("Z has both signs" in i["message"] for i in m["issues"] if i["severity"] == "required"), m["issues"]
    assert not m["ready"]["geo"]


def test_a_negative_tvdss_is_taken_as_given(cfg, tmp_path):
    def onshore(p):
        return p.assign(TVDSS=p["TVDSS"] - 2100)        # every top above sea level: tvd stays negative
    picks, m, rows = _load(cfg, tmp_path, "Onshore", onshore)
    assert rows and all(r[2] < 0 for r in rows)
    assert not any("elevation" in i["message"] for i in m["issues"])
