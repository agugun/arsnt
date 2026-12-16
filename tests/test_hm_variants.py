"""History matching, phase 2: parameters, variant decks, the job runner and sensitivities (the synthetic truth)."""
import json

import numpy as np
import pytest

from arsnt.core.errors import ToolError
from arsnt.hm import jobs
from arsnt.hm import params as pm

# the synthetic truth, on the deck from SPE1's numbers (tests/spe1_models.py: gas injected into layer 1, produced
# from layer 3): PERMX x 0.5 in layer 1 and krg_max 0.5, the gas slowed twice over
TRUTH = {"kx_L1": 0.5, "krg": 0.5}


def _p(name, kind, low, high, **target):
    return {"name": name, "kind": kind, "target": target, "low": low, "high": high}


GATE = [_p("kx_L1", "permx_mult", 0.4, 2.5, layers="1"), _p("kz", "permz_mult", 0.1, 10),
        _p("krg", "krg_max", 0.3, 1.0, satnum=1), _p("nog", "corey_nog", 1.5, 4, satnum=1),
        _p("nw", "corey_nw", 1.5, 4, satnum=1)]
LAYERS = [_p(f"kx_L{k}", "permx_mult", 0.4, 2.5, layers=str(k)) for k in (1, 2, 3)] + \
         [_p("nw", "corey_nw", 1.5, 4, satnum=1)]


# ---------------------------------------------------------------- no Flow
def test_arrays_round_trip_and_values_key(tmp_path):
    a = np.array([1.5, 2.0, 2.0, 2.0, 1e-3])
    pm.write_array(tmp_path / "X.INC", "PERMX", a)
    assert np.allclose(pm.read_array(tmp_path / "X.INC", 5), a)
    (tmp_path / "R.INC").write_text("PERMX\n-- comment\n 2*1.5 3*7 /\n")
    assert list(pm.read_array(tmp_path / "R.INC", 5)) == [1.5, 1.5, 7, 7, 7]
    with pytest.raises(ToolError):
        pm.read_array(tmp_path / "R.INC", 6)
    assert pm.values_key({"b": 1.0, "a": 0.30000000001}) == pm.values_key({"a": 0.3, "b": 1})


# ---------------------------------------------------------------- on the deck from SPE1's numbers
def test_setup_checks(cfg, spe1m_deck):
    from arsnt.core import db
    con = db.connect(cfg.database)
    m = pm.deck_models(con, spe1m_deck)
    bad = [([_p("k", "permx_mult", 0.5, 2, zone="Upper")], "unknown zone"),
           ([_p("k", "permx_mult", 2, 0.5)], "below high"),
           ([dict(_p("k", "permx_mult", 0, 2), scale="log")], "log scale"),
           ([_p("k", "corey_nw", 1.5, 4, satnum=2)], "no Corey"),
           ([_p("k", "multflt", 0, 1, fault="F1")], "unknown fault"),
           ([_p("k", "contact_depth", 2090, 2110)], "later phase"),
           ([_p("k", "corey_nw", 0.1, 4, satnum=1)], "within"),
           ([_p("k", "aquifer_pi_mult", 0.1, 10, aquifer=1)], "unknown aquifer"),
           ([_p("k", "sorw", 0.1, 0.8, satnum=1)], "within")]
    for ps, msg in bad:
        with pytest.raises(ToolError) as e:
            pm.check(ps, m)
        assert msg in e.value.message, (ps, e.value.message)
    ok = pm.check(GATE, m)
    assert [p["start"] for p in ok] == [1.0, 1.0, 0.8, 2.0, 2.0]          # model values for 'value' kinds
    assert [p["scale"] for p in ok] == ["log", "log", "lin", "lin", "lin"]
    t = pm.targets(con, spe1m_deck)
    assert t["grid"] == [10, 10, 3] and [x["mean_permx"] for x in t["layers"]] == [500.0, 50.0, 200.0]
    assert t["satnums"][0]["corey"]["nw"] == 2.0 and not t["satnums"][0]["tabulated"]


def test_variant_applies_the_modelers_change(cfg, spe1m_deck, tmp_path):
    from arsnt.core import db
    from arsnt.sim import runner
    con = db.connect(cfg.database)
    h = {"id": 0, "name": "v", "revision": 1, "deck_id": spe1m_deck,
         "parameters": pm.check(GATE, pm.deck_models(con, spe1m_deck))}
    deck = jobs.build_variant(con, h, TRUTH, tmp_path / "case")
    text = deck.read_text()
    assert text.startswith("-- History-match variant, not for decisions")
    kx = pm.read_array(tmp_path / "case" / "include" / "PERMX.INC", 300).reshape(3, 100)
    ky = pm.read_array(tmp_path / "case" / "include" / "PERMY.INC", 300).reshape(3, 100)
    assert (kx[0] == 250).all() and (kx[1] == 50).all() and (kx[2] == 200).all() and (ky == kx).all()
    assert not (tmp_path / "case" / "include" / "PERMZ.INC").exists()   # untouched: the model's own file
    # SGOF rebuilt by the res modeler's own Corey builder with krg_max 0.5
    from arsnt.res.pipeline import scal_tables
    _, sg, _ = scal_tables({"swc": 0.12, "sorw": 0.2, "sorg": 0.1, "sgc": 0.05, "nw": 2.0, "now": 2.0, "ng": 2.0,
                            "nog": 2.0, "krw_max": 0.4, "krg_max": 0.5})
    mid = next(r for r in sg if 0.3 < r["sg"] < 0.5)
    assert f"{mid['krg']:.10g}" in text
    # the stored models are untouched
    geo = pm.deck_models(con, spe1m_deck)["geo"]
    fid = next(p["file_id"] for p in geo["tables"]["geo_properties"] if p["keyword"] == "PERMX")
    path = con.execute("SELECT path FROM files WHERE id = ?", (fid,)).fetchone()[0]
    assert list(pm.read_array(path, 300).reshape(3, 100)[:, 0]) == [500, 50, 200]
    r = runner.run_deck(deck, tmp_path / "case" / "run", cfg.flow_bin)
    assert r["ok"], r["log_tail"]


def _truth_run(cfg, con, deck_id, tmp_path) -> int:
    """The synthetic truth: a variant with TRUTH applied, run in Flow and registered as a run of the deck."""
    from arsnt.sim import runner
    h = {"id": 0, "name": "truth", "revision": 1, "deck_id": deck_id,
         "parameters": pm.check(GATE, pm.deck_models(con, deck_id))}
    d = jobs.build_variant(con, h, TRUTH, tmp_path / "truth")
    r = runner.run_deck(d, tmp_path / "truth" / "run", cfg.flow_bin)
    assert r["ok"], r["log_tail"]
    return con.execute("INSERT INTO runs(deck_id, status, out_dir, smspec_path, note) VALUES (?,?,?,?,?)",
                       (deck_id, "done", str(tmp_path / "truth" / "run"), r["smspec"], "synthetic truth")).lastrowid


def test_gate_sensitivity_ranks_the_truth_first(cfg, spe1m_deck, tmp_path):
    """Phase 2 gate: truth PERMX x 0.5 in layer 1 and krg_max 0.5; the sensitivity ranks those two first."""
    from arsnt.servers.hm_server import HMService, wrap
    cfg.hm_parallel = 4
    svc = HMService(cfg)
    H = lambda n, **k: wrap(svc, n)(**k)  # noqa: E731
    truth = _truth_run(cfg, svc.con, spe1m_deck, tmp_path)
    s = H("hm_setup", name="SYN", deck_id=spe1m_deck, parameters=GATE, source="run", truth_run_id=truth)
    assert s["ok"] and "kx_L1: permx x 0.4-2.5 log in layers 1" in s["read_back"], s
    b = H("hm_base", hm="SYN")
    assert b["ok"] and b["base"]["misfit"] > 0.5, b          # the base deck is off the truth
    j = H("hm_sensitivity", hm="SYN", wait=True)
    assert j["ok"] and j["job"]["status"] == "done", j
    tor = j["job"]["result"]["tornado"]
    assert [d["name"] for d in tor[:2]] == ["kx_L1", "krg"], [(d["name"], d["best_reduction"]) for d in tor]
    assert {d["name"]: d["better_end"] for d in tor[:2]} == {"kx_L1": "low", "krg": "low"}
    assert j["job"]["progress"]["failed"] == 0 and j["job"]["progress"]["done"] == 1 + 2 * len(GATE)
    st = H("hm_status", job_id=j["job_id"])
    assert "Most improving: kx_L1 at its low end" in st["spoken_summary"]

    # again: every case is reused, nothing runs twice
    n_cases = svc.con.execute("SELECT COUNT(*) FROM hm_cases").fetchone()[0]
    again = H("hm_sensitivity", hm="SYN", wait=True)
    assert again["job"]["status"] == "done"
    assert svc.con.execute("SELECT COUNT(*) FROM hm_cases").fetchone()[0] == n_cases
    # the setup is frozen: a new hm_setup is a new revision; editing a frozen parameter is refused
    with pytest.raises(Exception, match="frozen"):
        svc.con.execute("UPDATE hm_parameters SET high = 9 WHERE hm_id = ?", (s["hm_id"],))
    s2 = H("hm_setup", name="SYN", deck_id=spe1m_deck, parameters=GATE[:2], source="run", truth_run_id=truth)
    assert s2["revision"] == 2

    cs = H("hm_cases", hm=str(s["hm_id"]), limit=3)
    assert cs["cases"][0]["misfit"] <= cs["cases"][1]["misfit"]
    one = H("hm_case", hm=str(s["hm_id"]), case=cs["cases"][0]["case_no"])
    assert one["case"]["terms"] and one["case"]["status"] == "done"
    rep = H("hm_match_report", hm=str(s["hm_id"]))
    assert rep["ok"] and rep["report_ok"], rep.get("report_error")
    assert "Sensitivity" in open(rep["report"]).read()


def test_layers_that_act_differently_are_told_apart(cfg, spe1m_deck, tmp_path):
    """SPE1's layers differ (500, 50 and 200 mD; gas injected into layer 1, oil produced from layer 3), and the
    truth changes layer 1 only: its multiplier lowers the misfit far more than the others'. Water barely moves
    (the OWC is below the grid), so nw does next to nothing."""
    from arsnt.core import db
    cfg.hm_parallel = 4
    con = db.connect(cfg.database)
    truth = _truth_run(cfg, con, spe1m_deck, tmp_path)
    s = jobs.setup(con, "LAYERS", spe1m_deck, LAYERS, source="run", truth_run_id=truth)
    j = jobs.Runner(cfg, jobs.create_job(con, jobs.get_hm(con, s["hm_id"]), "sensitivity")).run()
    red = {d["name"]: d["best_reduction"] for d in j["result"]["tornado"]}
    assert red["kx_L1"] > 5 * max(red["kx_L2"], red["kx_L3"]), red
    assert red["nw"] < 0.01 * red["kx_L1"], red


def test_stop_before_start_and_continue(cfg, spe1m_deck, tmp_path):
    from arsnt.core import db
    con = db.connect(cfg.database)
    truth = _truth_run(cfg, con, spe1m_deck, tmp_path)
    s = jobs.setup(con, "STOP", spe1m_deck, GATE[:2], source="run", truth_run_id=truth)
    h = jobs.get_hm(con, s["hm_id"])
    job = jobs.create_job(con, h, "sensitivity")
    with pytest.raises(ToolError) as e:
        jobs.create_job(con, h, "sensitivity")
    assert e.value.code == "BUSY"
    jobs.stop_job(con, job)
    j = jobs.Runner(cfg, job).run()
    # stopped before any case started (the deck has no run of its own: the truth is never the base)
    assert j["status"] == "stopped" and j["progress"]["done"] == 0 and j["progress"]["left"] == 5
    j2 = jobs.Runner(cfg, jobs.create_job(con, h, "sensitivity")).run()
    assert j2["status"] == "done" and j2["progress"]["done"] == 5


@pytest.mark.parametrize("short", ["memory", "disk"])
def test_a_batch_no_case_can_start_says_why_and_gives_up(cfg, spe1m_deck, tmp_path, monkeypatch, short):
    """Nothing running and memory or disk short: the job says why it waits, and fails after START_WAIT_S instead of
    waiting forever; its cases stay queued for the next job (#354)."""
    from arsnt.core import db
    con = db.connect(cfg.database)
    truth = _truth_run(cfg, con, spe1m_deck, tmp_path)
    s = jobs.setup(con, "SHORT", spe1m_deck, GATE[:1], source="run", truth_run_id=truth)
    h = jobs.get_hm(con, s["hm_id"])
    if short == "memory":
        cfg.hm_min_free_mb = 10 ** 9
    else:
        cfg.hm_min_free_disk_mb = 10 ** 9
    monkeypatch.setattr(jobs, "START_WAIT_S", 1)
    said, seen = [], []
    report = jobs.Runner._report
    monkeypatch.setattr(jobs.Runner, "_report", lambda self, *a: seen.append(a[-1].get("waiting")) or report(self, *a))
    job = jobs.create_job(con, h, "sensitivity")
    with pytest.raises(ToolError) as e:
        jobs.Runner(cfg, job, log=said.append).run()
    assert e.value.code == jobs.CANT_START and f"{short} is" in e.value.message
    j = jobs.get_job(con, job)
    assert j["status"] == "failed" and "no case could start" in j["error"] and f"{short} is" in j["error"]
    assert len(said) == 1 and said[0].startswith(f"no case can start: ") and f" {short} is" in said[0]
    assert f"min_free{'_disk' if short == 'disk' else ''}_mb" in said[0] and f"{short} is" in seen[-1]
    assert {r[0] for r in con.execute("SELECT status FROM hm_cases WHERE hm_id = ?", (h["id"],))} == {"queued"}


def test_a_running_jobs_status_says_why_no_case_starts():
    j = {"id": 1, "kind": "sensitivity", "status": "running",
         "progress": {"cases": 3, "done": 0, "running": 0, "failed": 0, "waiting": "120 MB of memory is available"}}
    assert "no case can start: 120 MB of memory is available" in jobs.spoken_job(j)
    assert "no case can start" not in jobs.spoken_job({**j, "status": "failed"})


def test_ordinary_runs_holding_the_slots_are_waited_for(cfg, spe1m_deck, tmp_path, monkeypatch):
    """Slots taken by ordinary runs free up when they end: the job waits, however long (#354)."""
    import threading
    import time
    from arsnt.core import db
    con = db.connect(cfg.database)
    truth = _truth_run(cfg, con, spe1m_deck, tmp_path)
    s = jobs.setup(con, "BUSY", spe1m_deck, GATE[:1], source="run", truth_run_id=truth)
    h = jobs.get_hm(con, s["hm_id"])
    monkeypatch.setattr(jobs, "START_WAIT_S", 0)
    monkeypatch.setattr(jobs, "ordinary_runs", lambda con: jobs.slots(cfg))
    cfg.hm_min_free_disk_mb = 10 ** 9                     # short too: not what keeps it waiting
    job = jobs.create_job(con, h, "sensitivity")
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("j", jobs.Runner(cfg, job).run()))
    t.start()
    time.sleep(2)
    assert jobs.get_job(con, job)["status"] == "running"
    jobs.stop_job(con, job)
    t.join(30)
    assert out["j"]["status"] == "stopped"


def test_capacity(cfg):
    cfg.hm_parallel, cfg.hm_threads = None, 2
    assert jobs.slots(cfg) >= 1
    cfg.hm_parallel = 3
    assert jobs.slots(cfg) == 3
    cfg.hm_min_free_mb = 10 ** 9
    assert jobs.memory_ok(cfg, 100) is (jobs.free_mb() is None)
    assert json.loads(pm.values_key({"x": 1})) == {"x": 1.0}


def test_failed_case_is_retried_by_the_next_job(cfg, spe1m_deck, tmp_path):
    """A case that failed for the machine's sake (here: marked failed by hand) runs again in the next job; the
    variant's restart and grid files are dropped after scoring."""
    from arsnt.core import db
    con = db.connect(cfg.database)
    truth = _truth_run(cfg, con, spe1m_deck, tmp_path)
    s = jobs.setup(con, "RETRY", spe1m_deck, GATE[:1], source="run", truth_run_id=truth)
    h = jobs.get_hm(con, s["hm_id"])
    j = jobs.Runner(cfg, jobs.create_job(con, h, "sensitivity")).run()
    assert j["progress"]["done"] == 3
    case = con.execute("SELECT * FROM hm_cases WHERE hm_id = ? AND label = 'kx_L1 low'", (h["id"],)).fetchone()
    run_dir = jobs.hm_dir(cfg.file_store, h) / f"case_{case['case_no']}" / "run"
    assert not list(run_dir.glob("*.UNRST")) and list(run_dir.glob("*.SMSPEC"))
    con.execute("UPDATE hm_cases SET status = 'failed', misfit = NULL, error = 'disk full' WHERE id = ?",
                (case["id"],))
    j2 = jobs.Runner(cfg, jobs.create_job(con, h, "sensitivity")).run()
    again = con.execute("SELECT status, misfit FROM hm_cases WHERE id = ?", (case["id"],)).fetchone()
    assert j2["status"] == "done" and again["status"] == "done" and again["misfit"] is not None
