"""The study report (#150): one HTML and Word document from the database, every number traced to its record."""
import json
import re

import pytest
from docx import Document

from arsnt.core import db, studies
from arsnt.core.errors import ToolError
from arsnt.forecast import scenarios as sc
from arsnt.reports import study_report as R
from arsnt.servers.data_server import DataService, wrap


@pytest.fixture
def hello_study(cfg, hello_run):
    """A study whose run task is done with the hello run."""
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "Hello", "Hello box: five years of two wells", start_date="2026-01-01",
                       years=5)
    sid = con.execute("SELECT id FROM studies WHERE name = 'Hello'").fetchone()[0]
    for t in ("data", "fluid", "geo", "res", "well", "deck", "run"):
        con.execute("UPDATE study_tasks SET status = 'done', result_json = ? WHERE study_id = ? AND task = ?",
                    (json.dumps({"run_id": hello_run} if t == "run" else {}), sid, t))
    con.execute("UPDATE study_tasks SET status = 'ready' WHERE study_id = ? AND task IN ('view', 'match', 'forecast')",
                (sid,))
    return con


def text_of(path) -> str:
    t = open(path).read()
    t = re.sub(r"<style.*?</style>", "", t, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t))


def test_the_report_from_the_terminal(cfg, hello_study, hello_run):
    con = hello_study
    r = R.write(cfg, con, "Hello", actor="eng")
    assert r["ok"] and r["numbers"] > 10, r
    t = text_of(r["html"])
    for s in ("1 Objective", "Hello box: five years of two wells", "3 Data", "4 Models", "5 Review decisions",
              "6 Deck and runs", "7 History match", "8 Forecast scenarios", "10 Open issues and assumptions"):
        assert s in t, s
    assert t.count("[To be written by the engineer:") == 2          # summary and discussion: placeholders
    assert "left for the engineer" in r["spoken_summary"]
    d = Document(r["docx"])
    paras = [p.text for p in d.paragraphs]
    assert "4 Models" in paras and sum("[To be written by the engineer" in p for p in paras) == 2
    assert len(d.tables) >= 5
    ev = con.execute("SELECT detail FROM study_events WHERE event = 'report'").fetchone()
    assert json.loads(ev[0])["numbers"] == r["numbers"]


def test_every_number_traces_to_its_record(cfg, hello_study, hello_run):
    """Each number in trace.json reads back from the database as it is shown, and the HTML shows it with its
    source; a record changed afterwards no longer matches (the check isn't a tautology)."""
    con = hello_study
    sc.create(cfg, con, "Hello", "base", end_date="2033-01-01", description="the base wells to 2033")
    assert sc.run(cfg, con, "Hello", "base", timeout_s=300)["ok"]
    r = R.write(cfg, con, "Hello")
    trace = json.load(open(r["trace"]))
    assert len(trace) == r["numbers"]
    for x in trace:
        assert R.read_source(con, x["src"]) == pytest.approx(x["value"]), x
    page = open(r["html"]).read()
    for x in trace[:: max(1, len(trace) // 15)]:                    # a sample: shown, with its source as tooltip
        assert f"(#{x['n']})'>{x['shown']}<" in page.replace("&#x27;", "'"), x
    tables = {x["src"].get("table") for x in trace}
    assert {"results", "init_reviews", "fluid_model_versions", "studies"} <= tables, tables
    fopt = [x for x in trace if x["src"].get("table") == "results" and x["src"]["where"]["vector"] == "FOPT"]
    assert {x["src"]["where"]["run_id"] for x in fopt} >= {hello_run}
    w = fopt[0]["src"]["where"]
    con.execute("UPDATE results SET value = value + 1 WHERE run_id = ? AND vector = ? AND time_days = ?",
                (w["run_id"], w["vector"], w["time_days"]))
    assert R.read_source(con, fopt[0]["src"]) != pytest.approx(fopt[0]["value"])


def test_the_scenarios_and_the_decisions_are_in_it(cfg, hello_study):
    con = hello_study
    sc.create(cfg, con, "Hello", "base", end_date="2033-01-01", description="the base wells to 2033")
    sc.run(cfg, con, "Hello", "base", timeout_s=300)
    t = text_of(R.write(cfg, con, "Hello")["html"])
    assert "the base wells to 2033" in t and "2033-01-01" in t
    assert "carried over from deck" in t                              # the scenario deck's initial state
    assert "were not made by a person" in t


def test_the_agent_writes_the_narrative(cfg, hello_study):
    con = hello_study
    view = lambda tool, **k: wrap(DataService("view", cfg), tool)(**k)   # noqa: E731
    n = view("study_report_narrative", name="Hello", section="summary",
             text="Two wells produce for five years.\n\nThe oil rate falls as the pressure drops.")
    assert n["ok"], n
    r = view("study_report", name="Hello")
    assert r["ok"] and r["narrative"] == ["summary"], r
    t = text_of(r["html"])
    assert "Written by Claude (the results viewer agent)" in t and "not from the database" in t
    assert "The oil rate falls as the pressure drops." in t
    assert t.count("[To be written by the engineer:") == 1           # the discussion is left
    paras = [p.text for p in Document(r["docx"]).paragraphs]
    assert "Two wells produce for five years." in paras
    view("study_report_narrative", name="Hello", section="summary", text="")            # cleared
    assert view("study_report", name="Hello")["narrative"] == []
    bad = view("study_report_narrative", name="Hello", section="conclusions", text="x")
    assert bad["ok"] is False and "summary" in bad["message"]


def test_only_the_results_viewer_has_the_tools():
    from arsnt.servers.data_server import TOOLS
    have = {p for p, t in TOOLS.items() if "study_report" in t}
    assert have == {"view"}


def test_an_unknown_study_is_refused(cfg):
    con = db.connect(cfg.database)
    with pytest.raises(ToolError):
        R.write(cfg, con, "Nope")


def test_the_history_match_section(cfg, hello_study, hello_run):
    """A confirmed match: its cases, misfits, the person's decision and the confirming run, each number traced; the
    models are those of the confirmed match's deck."""
    con = hello_study
    deck = con.execute("SELECT deck_id FROM runs WHERE id = ?", (hello_run,)).fetchone()[0]
    con.execute("INSERT INTO hm_studies(id, name, study, deck_id, base_run_id, source, objective_json, status) "
                "VALUES (1, 'HELLO_HM', 'Hello', ?, ?, 'deck_history', '{}', 'confirmed')", (deck, hello_run))
    con.execute("INSERT INTO hm_cases(id, hm_id, case_no, values_json, values_key, status, misfit) VALUES "
                "(1, 1, 0, '{}', 'base', 'done', 12.5), (2, 1, 1, '{\"PERMX_L1\": 0.5}', 'k1', 'done', 3.25)")
    con.execute("INSERT INTO hm_proposals(id, hm_id, case_id, values_json, status, reviewer, comment, decided_at, "
                "confirm_run_id, confirm_json) VALUES (1, 1, 2, '{\"PERMX_L1\": 0.5}', 'confirmed', 'eng', "
                "'layer 1 is tighter than the logs say', '2026-12-06 10:00:00', ?, ?)",
                (hello_run, json.dumps({"run_id": hello_run, "compared": 120, "max_rel_diff": 2e-9})))
    r = R.write(cfg, con, "Hello")
    t = text_of(r["html"])
    assert "HELLO_HM (revision 1), confirmed" in t and "the deck of the confirmed history match (proposal 1)" in t
    assert "layer 1 is tighter than the logs say" in t and "history match proposal 1" in t
    trace = json.load(open(r["trace"]))
    hm = [x for x in trace if x["src"].get("table") in ("hm_cases", "hm_proposals") or "hm_cases" in
          x["src"].get("sql", "")]
    assert sorted(x["value"] for x in hm) == sorted([2, 12.5, 3.25, 0.5, hello_run, 120, 2e-9])
    for x in hm:
        assert R.read_source(con, x["src"]) == pytest.approx(x["value"])
