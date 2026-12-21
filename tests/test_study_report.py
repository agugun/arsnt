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
def spe1_study(cfg, spe1_run):
    """The SPE1 study, its run task done with its deck's run."""
    con = db.connect(cfg.database)
    sid = con.execute("SELECT id FROM studies WHERE name = 'SPE1'").fetchone()[0]
    for t in ("data", "fluid", "geo", "res", "well", "deck", "run"):
        con.execute("UPDATE study_tasks SET status = 'done', result_json = ? WHERE study_id = ? AND task = ?",
                    (json.dumps({"run_id": spe1_run} if t == "run" else {}), sid, t))
    con.execute("UPDATE study_tasks SET status = 'ready' WHERE study_id = ? AND task IN ('view', 'match', 'forecast')",
                (sid,))
    return con


def text_of(path) -> str:
    t = open(path).read()
    t = re.sub(r"<style.*?</style>", "", t, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t))


def test_the_report_from_the_terminal(cfg, spe1_study, spe1_run):
    con = spe1_study
    r = R.write(cfg, con, "SPE1", actor="eng")
    assert r["ok"] and r["numbers"] >= 9, r       # SPE1's run totals (#362), its initial state, its data sources
    t = text_of(r["html"])
    for s in ("1 Objective", "Learn ARSNT on sample data: SPE1 from its deck", "3 Data", "4 Models", "5 Review decisions",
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


def test_every_number_traces_to_its_record(cfg, spe1_study, spe1_run):
    """Each number in trace.json reads back from the database as it is shown, and the HTML shows it with its
    source; a record changed afterwards no longer matches (the check isn't a tautology)."""
    con = spe1_study
    sc.create(cfg, con, "SPE1", "base", end_date="2027-01-01", description="the base wells to 2027")
    assert sc.run(cfg, con, "SPE1", "base", timeout_s=300)["ok"]
    r = R.write(cfg, con, "SPE1")
    trace = json.load(open(r["trace"]))
    assert len(trace) == r["numbers"]
    for x in trace:
        assert R.read_source(con, x["src"]) == pytest.approx(x["value"]), x
    page = open(r["html"]).read()
    for x in trace[:: max(1, len(trace) // 15)]:                    # a sample: shown, with its source as tooltip
        assert f"(#{x['n']})'>{x['shown']}<" in page.replace("&#x27;", "'"), x
    tables = {x["src"].get("table") for x in trace}
    assert {"results", "init_reviews", "data_sources"} <= tables, tables
    # SPE1 is deck-derived even when notebooks are enabled.
    from tests import template
    if template.REAL_QC:
        assert "fluid_model_versions" in tables, tables
    fopt = [x for x in trace if x["src"].get("table") == "results" and x["src"]["where"]["vector"] == "FOPT"]
    assert {x["src"]["where"]["run_id"] for x in fopt} >= {spe1_run}
    w = fopt[0]["src"]["where"]
    con.execute("UPDATE results SET value = value * 1.01 WHERE run_id = ? AND vector = ? AND time_days = ?",
                (w["run_id"], w["vector"], w["time_days"]))
    assert R.read_source(con, fopt[0]["src"]) != pytest.approx(fopt[0]["value"])


def test_imported_pvt_counts_trace_to_the_run_deck(cfg, spe1_study, spe1_run):
    con = spe1_study
    vid = con.execute("SELECT d.fluid_version_id FROM runs r JOIN decks d ON d.id = r.deck_id WHERE r.id = ?",
                      (spe1_run,)).fetchone()[0]
    r = R.write(cfg, con, "SPE1")
    page = open(r["html"]).read()
    assert "Imported PVT tables" in page and "not measured properties" in page
    assert "Fluid model metrics (notebook QC)" not in page
    counts = {"pvto": 11, "pvdg": 10, "pvtw": 1, "density": 1, "rsvd": 2}
    entries = [x for x in json.load(open(r["trace"])) if x["src"].get("table") == "fluid_model_versions"]
    assert len(entries) == len(counts)
    for x in entries:
        src = x["src"]
        key = src["path"][-1]
        assert src == {"table": "fluid_model_versions", "where": {"id": vid},
                       "column": "qc_json", "path": ["metrics", "tables", key]}
        assert x["value"] == R.read_source(con, src) == counts[key]
        assert R.where(src) in page and key.upper() in page
    tables = [t for t in Document(r["docx"]).tables if t.cell(0, 0).text == "Deck keyword"]
    assert len(tables) == 1
    assert {row.cells[0].text.lower(): int(row.cells[1].text) for row in tables[0].rows[1:]} == counts


def test_imported_pvt_evidence_changes_or_goes_missing(cfg, spe1_study):
    con = spe1_study
    # Copy to a draft so the accepted revision stays immutable.
    vid = con.execute("INSERT INTO fluid_model_versions(fluid_model_id, unit_system, phases, source_deck_file_id, qc_json) "
                      "SELECT fluid_model_id, unit_system, phases, source_deck_file_id, qc_json FROM fluid_model_versions "
                      "WHERE status = 'approved'").lastrowid
    studies.init_study(con, cfg.studies_dir, "Draft", "Check PVT evidence")
    con.execute("UPDATE study_tasks SET result_json = ? WHERE task = 'fluid' AND study_id = "
                "(SELECT id FROM studies WHERE name = 'Draft')", (json.dumps({"version_id": vid}),))

    def fluid_nums():
        doc = R.build(cfg, con, "Draft")
        return [x for x in doc.nums if x.src.get("table") == "fluid_model_versions"]

    pvto = next(x for x in fluid_nums() if x.src["path"][-1] == "pvto")
    assert pvto.src["where"] == {"id": vid}
    con.execute("UPDATE fluid_model_versions SET qc_json = json_set(qc_json, '$.metrics.tables.pvto', 10) "
                "WHERE id = ?", (vid,))
    assert R.read_source(con, pvto.src) == 10 != pvto.value

    # Invalid entries are unavailable. An actual recorded zero is distinct from missing evidence.
    bad = {"pvto": False, "pvtw": -1, "pvdg": None, "density": 0}
    con.execute("UPDATE fluid_model_versions SET qc_json = json_set(qc_json, '$.metrics.tables', json(?)) "
                "WHERE id = ?", (json.dumps(bad), vid))
    assert [(x.src["path"][-1], x.value) for x in fluid_nums()] == [("density", 0)]
    assert R.to_html(R.build(cfg, con, "Draft")).count("unavailable") == 3

    con.execute("UPDATE fluid_model_versions SET qc_json = json_set(qc_json, '$.metrics.tables', 42) "
                "WHERE id = ?", (vid,))
    assert not fluid_nums()
    con.execute("UPDATE fluid_model_versions SET qc_json = NULL WHERE id = ?", (vid,))
    assert R.read_source(con, pvto.src) is None
    assert not fluid_nums()
    assert "row counts unavailable" in R.to_html(R.build(cfg, con, "Draft"))


def test_the_scenarios_and_the_decisions_are_in_it(cfg, spe1_study):
    con = spe1_study
    sc.create(cfg, con, "SPE1", "base", end_date="2027-01-01", description="the base wells to 2027")
    sc.run(cfg, con, "SPE1", "base", timeout_s=300)
    t = text_of(R.write(cfg, con, "SPE1")["html"])
    assert "the base wells to 2027" in t and "2027-01-01" in t
    assert "carried over from deck" in t                              # the scenario deck's initial state
    assert "were not made by a person" in t


def test_the_agent_writes_the_narrative(cfg, spe1_study):
    con = spe1_study
    view = lambda tool, **k: wrap(DataService("view", cfg), tool)(**k)   # noqa: E731
    n = view("study_report_narrative", name="SPE1", section="summary",
             text="Two wells produce for five years.\n\nThe oil rate falls as the pressure drops.")
    assert n["ok"], n
    r = view("study_report", name="SPE1")
    assert r["ok"] and r["narrative"] == ["summary"], r
    t = text_of(r["html"])
    assert "Written by Claude (the results viewer agent)" in t and "not from the database" in t
    assert "The oil rate falls as the pressure drops." in t
    assert t.count("[To be written by the engineer:") == 1           # the discussion is left
    paras = [p.text for p in Document(r["docx"]).paragraphs]
    assert "Two wells produce for five years." in paras
    view("study_report_narrative", name="SPE1", section="summary", text="")            # cleared
    assert view("study_report", name="SPE1")["narrative"] == []
    bad = view("study_report_narrative", name="SPE1", section="conclusions", text="x")
    assert bad["ok"] is False and "summary" in bad["message"]


def test_only_the_results_viewer_has_the_tools():
    from arsnt.servers.data_server import TOOLS
    have = {p for p, t in TOOLS.items() if "study_report" in t}
    assert have == {"view"}


def test_an_unknown_study_is_refused(cfg):
    con = db.connect(cfg.database)
    with pytest.raises(ToolError):
        R.write(cfg, con, "Nope")


def test_the_history_match_section(cfg, spe1_study, spe1_run):
    """A confirmed match: its cases, misfits, the person's decision and the confirming run, each number traced; the
    models are those of the confirmed match's deck."""
    con = spe1_study
    deck = con.execute("SELECT deck_id FROM runs WHERE id = ?", (spe1_run,)).fetchone()[0]
    con.execute("INSERT INTO hm_studies(id, name, study, deck_id, base_run_id, source, objective_json, status) "
                "VALUES (1, 'SPE1_HM', 'SPE1', ?, ?, 'deck_history', '{}', 'confirmed')", (deck, spe1_run))
    con.execute("INSERT INTO hm_cases(id, hm_id, case_no, values_json, values_key, status, misfit) VALUES "
                "(1, 1, 0, '{}', 'base', 'done', 12.5), (2, 1, 1, '{\"PERMX_L1\": 0.5}', 'k1', 'done', 3.25)")
    con.execute("INSERT INTO hm_proposals(id, hm_id, case_id, values_json, status, reviewer, comment, decided_at, "
                "confirm_run_id, confirm_json) VALUES (1, 1, 2, '{\"PERMX_L1\": 0.5}', 'confirmed', 'eng', "
                "'layer 1 is tighter than the logs say', '2026-12-06 10:00:00', ?, ?)",
                (spe1_run, json.dumps({"run_id": spe1_run, "compared": 120, "max_rel_diff": 2e-9})))
    r = R.write(cfg, con, "SPE1")
    t = text_of(r["html"])
    assert "SPE1_HM (revision 1), confirmed" in t and "the deck of the confirmed history match (proposal 1)" in t
    assert "layer 1 is tighter than the logs say" in t and "history match proposal 1" in t
    trace = json.load(open(r["trace"]))
    hm = [x for x in trace if x["src"].get("table") in ("hm_cases", "hm_proposals") or "hm_cases" in
          x["src"].get("sql", "")]
    assert sorted(x["value"] for x in hm) == sorted([2, 12.5, 3.25, 0.5, spe1_run, 120, 2e-9])
    for x in hm:
        assert R.read_source(con, x["src"]) == pytest.approx(x["value"])
