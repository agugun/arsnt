"""A study chooses its wells (#232): exports holding other platforms' wells load unedited, the well tables keep only
the study's wells, and what was left out is said file by file."""
import json
import pandas as pd
import pytest

from arsnt.core import db, studies
from arsnt.data import store
from arsnt.data.load import load

pytest.importorskip("lasio")
from tests.study_data import write_raw  # noqa: E402


@pytest.fixture
def con(cfg):
    return db.connect(cfg.database)


def study(cfg, con, name):
    studies.init_study(con, cfg.studies_dir, name, "base case", start_date="2026-01-01", end_date="2028-01-01")
    inbox = cfg.studies_dir / name / "inbox"
    write_raw(inbox)
    # an export holding another platform's well: its perforations and history, and no wellhead in the wells table
    pd.DataFrame([{"Well": "A-15", "Date": "2026-01-01", "MD_TOP": 2000, "MD_BOTTOM": 2040}]).to_csv(
        inbox / "all perforations.csv", index=False)
    pd.DataFrame([{"Well": w, "Date": "2026-02-01", "Oil": v} for w, v in (("P1", 900.0), ("A-15", 400.0),
                                                                          ("B-6", 300.0))]).to_csv(
        inbox / "field history.csv", index=False)
    return studies._study(con, name)["id"]


def issues(m, words):
    return [i for i in m["issues"] if words in i["message"]]


def test_the_selection():
    assert studies.well_selection({}) is None
    keep = studies.well_selection({"wells": {"only": ["15/9-F-*", "P1"], "leave_out": ["15/9-f-4"]}})
    assert keep("15/9-F-12") and keep("p1") and not keep("15/9-F-4") and not keep("15/9-A-15")
    keep = studies.well_selection({"wells": {"leave_out": ["A-*"]}})
    assert keep("P1") and not keep("A-15")
    assert studies._patterns(["P1, I1", "P1", " "]) == ["P1", "I1"]


def test_set_and_clear(cfg, con):
    sid = study(cfg, con, "SEL")
    spec = studies.set_wells(con, sid, "P1,I1", None, "me", "test")
    assert spec["wells"] == {"only": ["P1", "I1"]}
    on_disk = json.loads((cfg.studies_dir / "SEL" / "study.json").read_text())
    assert on_disk["wells"] == {"only": ["P1", "I1"]}
    assert studies.describe_wells(spec) == "only P1, I1"
    ev = con.execute("SELECT detail FROM study_events WHERE study_id = ? AND event = 'wells'", (sid,)).fetchone()
    assert ev is not None
    spec = studies.set_wells(con, sid, None, None, "me", "test")
    assert "wells" not in spec and "wells" not in json.loads((cfg.studies_dir / "SEL" / "study.json").read_text())
    assert studies.describe_wells(spec) == "every well in the data"


def test_other_wells_are_left_out_and_said(cfg, con):
    sid = study(cfg, con, "PLATFORM")
    m = load(con, "PLATFORM")
    assert any("A-15" in i["message"] and i["severity"] == "required"
               for i in issues(m, "wells not in the wells table"))

    studies.set_wells(con, sid, ["P1", "I1"], None)
    m = load(con, "PLATFORM")
    assert not issues(m, "wells not in the wells table")
    (perf,) = issues(m, "all perforations.csv: 1 row(s) of 1 well(s) not among the study's wells left out: A-15")
    (hist,) = issues(m, "field history.csv: 2 row(s) of 2 well(s) not among the study's wells left out")
    assert "A-15, B-6" in hist["message"] and perf["severity"] == "warning"
    assert set(store.well_inputs(con, "PLATFORM")["history"]["well_name"]) == {"P1"}
    assert set(pd.read_sql_query("SELECT well_name FROM data_perforations WHERE study_id = ?", con,
                                 params=[sid])["well_name"]) == {"P1", "I1"}
    # tops of other wells still shape the surfaces: the selection is for the well tables only
    assert len(store.tops(con, "PLATFORM")) > 0


def test_leave_out_a_well_of_the_wells_table(cfg, con):
    sid = study(cfg, con, "LEAVE")
    studies.set_wells(con, sid, None, ["I1", "A-15", "B-6"])
    load(con, "LEAVE")
    for table in ("data_wells", "data_surveys", "data_perforations", "data_controls", "data_production"):
        names = {r[0] for r in con.execute(f"SELECT DISTINCT well_name FROM {table} WHERE study_id = ?", (sid,))}
        assert names <= {"P1"}, table


def test_a_selection_matching_no_well(cfg, con):
    sid = study(cfg, con, "NONE")
    studies.set_wells(con, sid, ["15/9-F-*"], None)
    (i,) = issues(load(con, "NONE"), "match no well in the wells tables")
    assert i["severity"] == "required" and "only 15/9-F-*" in i["message"] and "arsnt study wells" in i["message"]


def test_cli(cfg, con, monkeypatch, capsys):
    from arsnt import cli
    study(cfg, con, "CLI")
    monkeypatch.setattr(cli.cfgmod, "load", lambda *a, **k: cfg)

    def run(*a):
        cli.main(["study", "wells", "CLI", *a])
        return capsys.readouterr().out
    assert "every well in the data" in run()
    out = run("--only", "P1", "--only", "I1", "--leave-out", "I1")
    assert "only P1, I1; leaving out I1" in out and "arsnt data load CLI" in out
    assert "every well in the data" in run("--all")
