"""What a first study on real data needs (#156), found by loading a Volve subset from scratch: the study's period
(history before its start, and after its end), wells given in two tables, surveys and picks in different depth
references, a Petrel well path's two depth columns, and rebuilding a model whose task is done."""
import json

import pandas as pd
import pytest

from arsnt.core import db, studies
from arsnt.core.errors import ToolError
from arsnt.data import store
from arsnt.data.load import canonical, load

pytest.importorskip("lasio")
from tests.study_data import write_raw  # noqa: E402


@pytest.fixture
def con(cfg):
    return db.connect(cfg.database)


def study(cfg, con, name, **kw):
    studies.init_study(con, cfg.studies_dir, name, "base case", start_date="2026-01-01", end_date="2028-01-01")
    inbox = cfg.studies_dir / name / "inbox"
    write_raw(inbox, **kw)
    return inbox


def issues(m, words):
    return [i for i in m["issues"] if words in i["message"]]


def test_history_before_the_start_and_after_the_end(cfg, con):
    inbox = study(cfg, con, "PERIOD")
    pd.DataFrame([{"Well": "P1", "Date": "2025-11-01", "Oil": None},              # an empty day: not history
                  {"Well": "P1", "Date": "2026-02-01", "Oil": 900.0},
                  {"Well": "P1", "Date": "2028-03-01", "Oil": 800.0}]).to_csv(inbox / "history.csv", index=False)
    m = load(con, "PERIOD")
    assert not issues(m, "before the study's start")
    inputs, said = store.study_window(store.well_inputs(con, "PERIOD"), "2026-01-01", "2028-01-01")
    assert list(inputs["history"]["date"].astype(str).str[:7]) == ["2026-02"]
    assert any("before the study's start (2026-01-01) with no volumes" in s for s in said)
    assert any("from the study's end (2028-01-01) on left out" in s for s in said)
    pd.DataFrame([{"Well": "P1", "Date": "2025-12-01", "Oil": 500.0}]).to_csv(inbox / "early.csv", index=False)
    m = load(con, "PERIOD")
    (i,) = issues(m, "before the study's start")
    assert i["severity"] == "required" and "arsnt study period PERIOD --start 2025-12-01" in i["message"]
    studies.set_period(con, studies._study(con, "PERIOD")["id"], "2025-12-01", None)
    assert not issues(load(con, "PERIOD"), "before the study's start")


def test_a_well_in_two_tables_is_combined(cfg, con):
    inbox = study(cfg, con, "TWICE")
    # a wellhead list read after the workbook: its KB is added, the workbook's type kept
    pd.DataFrame([{"Well": "I1", "X": 300.0, "Y": 300.0, "KB": 30.0}]).to_csv(inbox / "zz heads.csv", index=False)
    m = load(con, "TWICE")
    assert issues(m, "in more than one wells table, combined")
    w = store.wells(con, "TWICE").set_index("well_name")
    assert w.loc["I1", "kb"] == 30.0 and w.loc["I1", "x"] == 300 and w.loc["I1", "type"] == "INJECTOR"


def test_surveys_tied_to_the_picks(cfg, con):
    inbox = study(cfg, con, "TIE")
    # P1's picks with their MD, 12 m deeper than its (vertical) survey puts that MD: another depth reference
    pd.DataFrame([{"Well": "P1", "Surface": s, "X": 1700.0, "Y": 1700.0, "TVDSS": z + 12.0, "MD": z}
                  for s, z in (("TopRes", 2017.0), ("BaseRes", 2067.0))]).to_csv(inbox / "p1 picks.csv", index=False)
    m = load(con, "TIE")
    (i,) = issues(m, "whose survey is more than 5 m from its own picks")
    assert "P1 +12.0 m" in i["message"] and "tie_surveys_to_tops" in i["message"]
    g = json.loads((inbox / "grid.json").read_text())
    (inbox / "grid.json").write_text(json.dumps({**g, "tie_surveys_to_tops": True}))
    m = load(con, "TIE")
    assert not issues(m, "whose survey is more than") and issues(m, "P1 +12.0 m (2 picks)")
    sv = store.surveys(con, "TIE")
    assert list(sv[sv["well_name"] == "P1"]["tvd"]) == [12.0, 2212.0]


def test_petrel_well_path_has_two_depth_columns():
    d = canonical(pd.DataFrame({"Well": ["A"], "MD": [1.0], "X": [1.0], "Y": [1.0], "Z": [-5.0], "TVD": [30.0]}))
    assert list(d.columns) == ["well_name", "md", "x", "y", "tvd", "tvd_not_used"]
    assert d.attrs["twice"] == ["TVD is not used: Z is read as tvd"]


def test_no_prefix_said_once_per_file(cfg, con):
    inbox = study(cfg, con, "NOPFX")
    t = pd.read_csv(inbox / "picks.csv")
    t["WELL"] = "NO 15/9-" + t["WELL"]
    t.to_csv(inbox / "picks.csv", index=False)
    said = issues(load(con, "NOPFX"), "NO prefix")
    assert len(said) == 1 and "4 well name(s) read without the NO prefix" in said[0]["message"]


def test_reopen_a_done_task(cfg, con):
    studies.init_study(con, cfg.studies_dir, "REOPEN", "base case")
    sid = studies._study(con, "REOPEN")["id"]
    for t in ("data", "fluid", "geo", "res", "well", "deck"):
        studies._set(con, sid, t, "done")
    with pytest.raises(ToolError, match="not done"):
        studies.reopen_task(con, "REOPEN", "run")
    st = studies.reopen_task(con, "REOPEN", "geo")
    assert st["waiting_again"][0] == "well" and set(st["waiting_again"]) == {"well", "res", "deck"}
    status = {t["task"]: t["status"] for t in st["tasks"]}
    assert status["geo"] == "ready" and status["well"] == "ready" and status["fluid"] == "done"
    assert status["res"] == "waiting" and status["deck"] == "waiting"
