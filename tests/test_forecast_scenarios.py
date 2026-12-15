"""Forecast scenarios (#149): a study's what-ifs on its base deck, run to a later end date and compared."""
import json

import pytest

from arsnt.core import db, models, studies
from arsnt.core.errors import ToolError
from arsnt.forecast import scenarios as sc


@pytest.fixture
def hello_study(cfg, hello_run):
    """A study whose run task is done with the hello run (its deck: 2026 to 2031, two wells, no history)."""
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "Hello", "hello forecasts", start_date="2026-01-01", years=5)
    sid = con.execute("SELECT id FROM studies WHERE name = 'Hello'").fetchone()[0]
    for t in ("data", "fluid", "geo", "res", "well", "deck", "run", "view"):
        con.execute("UPDATE study_tasks SET status = 'done', result_json = ? WHERE study_id = ? AND task = ?",
                    (json.dumps({"run_id": hello_run} if t == "run" else {}), sid, t))
    con.execute("UPDATE study_tasks SET status = 'ready' WHERE study_id = ? AND task IN ('match', 'forecast')", (sid,))
    return con


def write(folder, name, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


def infill(tmp_path):
    """A new producer by cells from mid-2031, and new controls for PROD1 from 2032."""
    f = tmp_path / "infill"
    write(f, "wells.csv", "Well,Type,Phase,I,J\nNEWP,PRODUCER,OIL,5,5\n")
    write(f, "perforations.csv", "Well,Date,I,J,K1,K2\nNEWP,2031-06-01,5,5,1,3\n")
    write(f, "controls.csv", "Well,Date,Control,Rate,BHP\nNEWP,2031-06-01,ORAT,300,100\n"
                             "PROD1,2032-01-01,ORAT,400,100\n")
    return f


def approve(con, vid):
    h = models.header(con, "well", vid)
    models.decide(con, "well", vid, "approved", "tester", h["qc_report_file_id"])


def test_a_base_case_runs_on_and_is_compared(cfg, hello_study):
    con = hello_study
    r = sc.create(cfg, con, "Hello", "base", end_date="2033-01-01", description="the base wells to 2033")
    assert r["ok"], r
    assert r["well"]["version_id"] == con.execute("SELECT well_version_id FROM decks WHERE id = ?",
                                                  (r["base"]["deck_id"],)).fetchone()[0]       # no new well version
    assert r["status"] == "ready" and "carried over from deck" in r["spoken_summary"]
    spec = json.loads(con.execute("SELECT spec_json FROM decks WHERE id = ?", (r["deck_id"],)).fetchone()[0])
    assert spec["end_date"] == "2033-01-01" and spec["well"] == r["well"]["version_id"]
    run = sc.run(cfg, con, "Hello", "base", timeout_s=300)
    assert run["ok"], run
    rows = sc.list_scenarios(cfg, con, "Hello")["scenarios"]
    assert [(x["name"], x["status"], x["next"]) for x in rows] == [("base", "run", "compare it")]
    last = con.execute("SELECT MAX(time_days) FROM results WHERE run_id = ?", (run["run_id"],)).fetchone()[0]
    assert last > 365 * 6.5                                                           # past the base's 2031 end
    with pytest.raises(ToolError, match="haven't been compared"):
        studies.complete_task(con, "Hello", "forecast", {})


@pytest.mark.qc
def test_the_comparison_report_completes_the_forecast_task(cfg, hello_study):
    con = hello_study
    sc.create(cfg, con, "Hello", "base", end_date="2033-01-01")
    assert sc.run(cfg, con, "Hello", "base", timeout_s=300)["ok"]
    c = sc.compare(cfg, con, "Hello")
    assert c["ok"], c
    assert [t["case"] for t in c["table"]] == ["base run", "base"]          # the base deck's run, then the scenario
    html = open(c["report"]).read()
    assert "Forecast scenarios: study Hello" in html and "Recovery factor" in html
    studies.start_task(con, "Hello", "forecast")
    st = studies.complete_task(con, "Hello", "forecast", {})
    assert {t["task"]: t["status"] for t in st["tasks"]}["forecast"] == "done"


def test_a_new_well_and_new_controls(cfg, hello_study, tmp_path):
    con = hello_study
    r = sc.create(cfg, con, "Hello", "infill", end_date="2034-01-01", data=infill(tmp_path))
    assert r["ok"], r
    assert r["status"] == "draft" and "waits for review" in r["spoken_summary"]
    vid = r["well"]["version_id"]
    t = models.get_model(con, "well", vid)["tables"]
    assert sorted(w["well_name"] for w in t["wells"]) == ["INJ1", "NEWP", "PROD1"]
    prod1 = sorted((e["event_date"], e["oil_rate"]) for e in t["well_events"] if e["well_name"] == "PROD1")
    assert prod1 == [("2026-01-01", 500.0), ("2032-01-01", 400.0)]
    assert [(c["i"], c["j"], c["k1"], c["k2"]) for c in t["well_completions"] if c["well_name"] == "NEWP"] == [(5, 5, 1, 3)]
    assert models.header(con, "well", vid)["model_name"].endswith("_infill")
    with pytest.raises(ToolError, match="approve it first"):
        sc.run(cfg, con, "Hello", "infill")
    approve(con, vid)
    run = sc.run(cfg, con, "Hello", "infill", timeout_s=300)
    assert run["ok"], run
    wopr = con.execute("SELECT MAX(value) FROM results WHERE run_id = ? AND vector = 'WOPR:NEWP'",
                       (run["run_id"],)).fetchone()[0]
    assert wopr and wopr > 0


def test_the_forecast_period_check():
    base = {"wells": [{"well_name": "P1", "well_type": "PRODUCER"}], "well_trajectory": [],
            "well_completions": [{"id": 1, "well_name": "P1", "event_date": "2000-01-01", "k1": 1}],
            "well_events": [{"id": 1, "well_name": "P1", "event_date": "2005-12-01", "mode": "HISTORY", "oil_rate": 10},
                            {"id": 2, "well_name": "P1", "event_date": "2007-01-01", "mode": "PREDICTION"}],
            "well_groups": [], "group_controls": [], "well_econ_limits": []}
    end = sc.history_end(base)
    assert end == "2005-12-01"
    same = json.loads(json.dumps(base))
    same["well_events"][1]["oil_rate"] = 50                       # after the history: free
    same["wells"].append({"well_name": "NEW", "well_type": "PRODUCER"})
    same["well_completions"].append({"well_name": "NEW", "event_date": "2006-06-01", "k1": 2})
    assert sc.forecast_diff(base, same, end) == []
    bad = json.loads(json.dumps(same))
    bad["well_events"][0]["oil_rate"] = 11                        # the history changed
    bad["well_completions"].append({"well_name": "NEW", "event_date": "2005-06-01", "k1": 3})
    bad["wells"][0]["well_type"] = "INJECTOR"
    probs = sc.forecast_diff(base, bad, end)
    assert any("definition of base well(s) P1" in p for p in probs)
    assert any("completions up to the history's end (2005-12-01): NEW 2005-06-01" in p for p in probs)
    assert any("controls or history" in p and "P1 2005-12-01" in p for p in probs)
    assert sc.forecast_diff(base, {**same, "wells": same["wells"][1:]}, end)[0].startswith("removes base well(s) P1")


def test_refusals(cfg, hello_study, tmp_path):
    con = hello_study
    with pytest.raises(ToolError, match="not after the base deck's end"):
        sc.create(cfg, con, "Hello", "short", end_date="2030-01-01")
    f = tmp_path / "again"
    write(f, "wells.csv", "Well,Type,Phase,I,J\nPROD1,PRODUCER,OIL,5,5\n")
    with pytest.raises(ToolError, match="PROD1 already in the base well model"):
        sc.create(cfg, con, "Hello", "again", end_date="2034-01-01", data=f)
    f = tmp_path / "stranger"
    write(f, "controls.csv", "Well,Date,Control,Rate\nNOPE,2032-01-01,ORAT,100\n")
    with pytest.raises(ToolError, match="NOPE"):
        sc.create(cfg, con, "Hello", "stranger", end_date="2034-01-01", data=f)
    f = tmp_path / "odd"
    write(f, "tops.csv", "Well,Surface,X,Y,TVD\nA,Top,0,0,1000\n")
    with pytest.raises(ToolError, match="not one of those: tops.csv"):
        sc.create(cfg, con, "Hello", "odd", end_date="2034-01-01", data=f)
    sc.create(cfg, con, "Hello", "base", end_date="2033-01-01")
    with pytest.raises(ToolError, match="has a scenario base already"):
        sc.create(cfg, con, "Hello", "base", end_date="2034-01-01")
    sid = con.execute("SELECT id FROM studies WHERE name = 'Hello'").fetchone()[0]
    con.execute("UPDATE study_tasks SET status = 'in_progress' WHERE study_id = ? AND task = 'match'", (sid,))
    with pytest.raises(ToolError, match="history match is in progress"):
        sc.create(cfg, con, "Hello", "later", end_date="2034-01-01")


def test_no_run_no_scenario(cfg):
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "Fresh", "nothing run yet")
    assert "forecast" in {t["task"] for t in studies.status(con, "Fresh")["tasks"]}
    with pytest.raises(ToolError, match="no finished run yet"):
        sc.create(cfg, con, "Fresh", "base", end_date="2040-01-01")


def test_through_the_run_agents_tools(cfg, hello_study):
    """The run agent starts a scenario like any run, follows it with wait, and the scenario's status follows."""
    from arsnt.servers.sim_server import SimService
    from arsnt.servers.sim_server import wrap as swrap
    sim = SimService(cfg)
    t = lambda n, **k: swrap(sim, n)(**k)  # noqa: E731
    c = t("scenario_create", study="Hello", name="base", end_date="2032-01-01")
    assert c["ok"] and c["status"] == "ready", c
    r = t("scenario_run", study="Hello", name="base")
    assert r["ok"], r
    assert t("scenario_list", study="Hello")["scenarios"][0]["next"].startswith("running")
    assert t("wait", run_id=r["run_id"], timeout_s=300)["ok"]
    assert [(x["name"], x["status"]) for x in t("scenario_list", study="Hello")["scenarios"]] == [("base", "run")]
    assert t("scenario_create", study="Hello", name="bad name", end_date="2032-01-01")["code"] == "INVALID_INPUT"


def test_the_base_is_the_confirmed_match(cfg, hello_study):
    """With a confirmed history match, scenarios start from its confirmation run's deck, not the study's run."""
    con = hello_study
    deck = con.execute("SELECT deck_id FROM runs ORDER BY id LIMIT 1").fetchone()[0]
    rid = con.execute("INSERT INTO runs(deck_id, out_dir, status) VALUES (?, '', 'stored')", (deck,)).lastrowid
    hm = con.execute("INSERT INTO hm_studies(name, study, deck_id, source, objective_json) "
                     "VALUES ('HM', 'Hello', ?, 'deck_history', '{}')", (deck,)).lastrowid
    case = con.execute("INSERT INTO hm_cases(hm_id, case_no, values_json, values_key) VALUES (?, 1, '{}', 'k')",
                       (hm,)).lastrowid
    con.execute("INSERT INTO hm_proposals(hm_id, case_id, values_json, status, reviewer, confirm_run_id) "
                "VALUES (?, ?, '{}', 'confirmed', 'tester', ?)", (hm, case, rid))
    b = sc.base_of(con, "Hello")
    assert b["run_id"] == rid and b["source"].startswith("the confirmed history match")


def test_acceptance_carries_over_from_a_decision_not_a_carry_over(cfg, hello_study):
    con = hello_study
    assert "accepted by tester" in sc.create(cfg, con, "Hello", "one", end_date="2032-01-01")["spoken_summary"]
    two = sc.create(cfg, con, "Hello", "two", end_date="2033-01-01")["spoken_summary"]
    assert "accepted by tester" in two and "carried over from deck" in two


def test_carried_over_before_auto_approve(cfg, hello_study):
    """With [study] auto_approve, a scenario's initial state is still carried over from its base deck (#269): the
    decision says where it came from, not a second automatic acceptance."""
    from dataclasses import replace

    from arsnt.deck import init_review as ir
    con = hello_study
    r = sc.create(replace(cfg, auto_approve=True), con, "Hello", "auto", end_date="2032-01-01")
    assert r["status"] == "ready" and "carried over from deck" in r["spoken_summary"], r["spoken_summary"]
    assert ir.latest(con, r["deck_id"])["reviewer"].startswith(ir.CARRIED)
    ir.require(cfg, con, r["deck_id"])          # a carried-over acceptance is the deck's own view: it runs (#341)


def test_a_scenario_after_a_verbatim_schedule(cfg, hello_study, tmp_path):
    """A deck read from a source deck may carry its schedule verbatim: the scenario's schedule follows it, from the
    base deck's end (2031-01-01), with the new well's WELSPECS."""
    con = hello_study
    deck = con.execute("SELECT deck_id FROM runs ORDER BY id LIMIT 1").fetchone()[0]
    path = con.execute("SELECT f.path FROM deck_files df JOIN files f ON f.id = df.file_id WHERE df.deck_id = ? "
                       "AND df.role = 'DATA'", (deck,)).fetchone()[0]
    text = open(path).read()
    schedule = text.split("SCHEDULE\n", 1)[1].rsplit("END", 1)[0]
    spec = json.loads(con.execute("SELECT spec_json FROM decks WHERE id = ?", (deck,)).fetchone()[0])
    spec.update(schedule_mode="verbatim", passthrough={"SCHEDULE": [{"raw_text": schedule}]})
    con.execute("UPDATE decks SET spec_json = ? WHERE id = ?", (json.dumps(spec), deck))
    early = tmp_path / "early"
    write(early, "controls.csv", "Well,Date,Control,Rate,BHP\nPROD1,2030-01-01,ORAT,400,100\n")
    with pytest.raises(ToolError, match=r"outside the forecast period \(after 2031-01-01\)"):
        sc.create(cfg, con, "Hello", "early", end_date="2034-01-01", data=early)
    r = sc.create(cfg, con, "Hello", "infill", end_date="2034-01-01", data=infill(tmp_path))
    approve(con, r["well"]["version_id"])
    b = sc.build(cfg, con, "Hello", "infill")
    assert b["ok"], b
    new = open(b["path"]).read().split("SCHEDULE\n", 1)[1]
    head, tail = new.split("-- forecast scenario: from 2031-01-01")
    assert head.strip() == schedule.strip()                               # the source's schedule as it was
    assert "'NEWP'" in tail and "'INJ1' 'FIELD'" not in tail              # WELSPECS for the new well only
    assert tail.index("2031") < tail.index("'NEWP' 5 5 1 3") and "'PROD1' 'OPEN' 'ORAT' 400" in tail
    run = sc.run(cfg, con, "Hello", "infill", timeout_s=300)
    assert run["ok"], run


def test_a_scenario_is_ready_only_while_its_deck_can_run(cfg, hello_study):
    """A scenario's status follows the run gate (#347): back to draft, with what its deck needs, once its accepted
    initial state is no longer the deck's; ready again once it is."""
    from pathlib import Path

    from arsnt.deck import init_review as ir
    con = hello_study
    r = sc.create(cfg, con, "Hello", "gated", end_date="2032-01-01")
    assert r["status"] == "ready"
    inc = Path(models.run_file(con, r["deck_id"])["path"]).with_name("EXTRA.INC")
    inc.write_text("-- read by runs\n")
    row = next(x for x in sc.list_scenarios(cfg, con, "Hello")["scenarios"] if x["name"] == "gated")
    assert row["status"] == "draft" and "files its runs read changed (EXTRA.INC)" in row["next"]
    assert f"arsnt deck init {r['deck_id']}" in row["next"]
    assert ir.what_next(cfg, con, r["deck_id"]) in row["next"]
    inc.unlink()
    row = next(x for x in sc.list_scenarios(cfg, con, "Hello")["scenarios"] if x["name"] == "gated")
    assert (row["status"], row["next"]) == ("ready", "run it")



def test_a_started_scenario_says_to_watch_and_compare_says_what_waits(cfg, hello_study):
    """#347 review: a scenario started from draft is ready (it passed the gate) and says to watch its run; compare
    names what a scenario's deck needs, and checks only the scenarios named."""
    from pathlib import Path

    from arsnt.deck import init_review as ir
    con = hello_study
    r = sc.create(cfg, con, "Hello", "gated", end_date="2032-01-01")
    sc.create(cfg, con, "Hello", "other", end_date="2033-01-01")
    inc = Path(models.run_file(con, r["deck_id"])["path"]).with_name("EXTRA.INC")
    inc.write_text("-- read by runs\n")
    listed = sc.list_scenarios(cfg, con, "Hello")
    assert "gated draft (next: deck " in listed["spoken_summary"]
    with pytest.raises(ToolError, match=r"not run yet: gated \(deck .*files its runs read changed"):
        sc.compare(cfg, con, "Hello", ["gated"])
    checked = []
    what = ir.what_next
    import arsnt.deck.init_review as irm
    irm.what_next = lambda cfg, con, d: checked.append(d) or what(cfg, con, d)
    try:
        with pytest.raises(ToolError):
            sc.compare(cfg, con, "Hello", ["gated"])
    finally:
        irm.what_next = what
    assert checked == [r["deck_id"]]                                      # not the other scenario's deck
    inc.unlink()
    rid = con.execute("INSERT INTO runs(deck_id, out_dir, status) VALUES (?, '', 'running')", (r["deck_id"],)).lastrowid
    assert sc.start(cfg, con, lambda **k: {"ok": True, "run_id": rid}, "Hello", "gated")["ok"]
    row = next(x for x in sc.list_scenarios(cfg, con, "Hello")["scenarios"] if x["name"] == "gated")
    assert (row["status"], row["next"]) == ("ready", f"running: arsnt runs watch {rid}")


def test_a_scenario_deck_is_made_with_its_studys_flow_options(cfg, hello_study):
    """#347 review: the scenario's deck is initialised with the study's Flow options, so the gate lets it run."""
    from arsnt.deck import init_review as ir
    con = hello_study
    sid = con.execute("SELECT id FROM studies WHERE name = 'Hello'").fetchone()[0]
    studies.set_flow_options(con, sid, ["--check-satfunc-consistency=false"])
    r = sc.create(cfg, con, "Hello", "opts", end_date="2032-01-01")
    assert studies.deck_flow_options(con, r["deck_id"]) == ["--check-satfunc-consistency=false"]
    assert r["status"] == "ready"
    ir.require(cfg, con, r["deck_id"])


def test_a_scenario_whose_deck_waits_is_built_as_draft(cfg, hello_study, monkeypatch):
    """Not carried over and not accepted: the scenario is built as draft, its next step the acceptance."""
    import arsnt.deck.init_review as ir
    monkeypatch.setattr(ir, "carry_over", lambda *a, **k: None)
    r = sc.create(cfg, hello_study, "Hello", "waits", end_date="2032-01-01")
    assert r["status"] == "draft"
    row = next(x for x in sc.list_scenarios(cfg, hello_study, "Hello")["scenarios"] if x["name"] == "waits")
    assert row["next"] == f"accept deck {r['deck_id']}'s initial state (arsnt review accept-init {r['deck_id']})"
