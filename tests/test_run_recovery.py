"""#798: what a run is recorded as when this process didn't start it (another session's, or the server restarted).
The log and the process say it, not a summary file that is there."""
import os
import signal
import subprocess
import sys
import time

import pytest

from arsnt.core import db
from arsnt.servers.sim_server import SimService
from arsnt.servers.sim_server import wrap as swrap
from arsnt.sim import runner

PARTWAY = ("Report step  0/120 at day 0/3650, date = 01-Jan-2015\n"
           "Report step  3/120 at day 90/3650, date = 01-Apr-2015\n")


@pytest.fixture
def run(cfg, spe1_deck, tmp_path):
    """Adds a run recorded as running, as another session left it: run(log, smspec) -> (service, run id)."""
    def make(log=PARTWAY, smspec=True, pid=None, note=None, name="r"):
        out = tmp_path / name
        out.mkdir()
        if log is not None:
            (out / "run.log").write_text(log)
        if smspec:
            (out / "SPE1.SMSPEC").write_bytes(b"x")
        con = db.connect(cfg.database)
        rid = con.execute("INSERT INTO runs(deck_id, status, out_dir, pid, log_path, smspec_path, note, started_at) "
                          "VALUES (?, 'running', ?, ?, ?, ?, ?, '2026-12-31T10:00:00')",
                          (spe1_deck, str(out), pid, str(out / "run.log"), str(out / "SPE1.SMSPEC"), note)).lastrowid
        con.commit()
        con.close()
        return SimService(cfg), rid
    return make


def _idle(*args) -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-c", "import time; print('up', flush=True); time.sleep(60)", *args],
                         stdout=subprocess.PIPE)
    p.stdout.readline()
    return p


def test_a_run_that_stopped_partway_is_failed_and_not_stored(run):
    sim, rid = run(note="study A")
    r = swrap(sim, "job_status")(run_id=rid)["run"]
    assert r["status"] == "failed" and r["returncode"] is None and r["finished_at"]
    assert r["note"] == ("study A; it stopped before the end of its simulation, at day 90 of 3650 "
                         "(report step 3 of 120)")
    s = swrap(sim, "store_results")(run_id=rid)
    assert s["ok"] is False and "is failed" in s["message"]
    assert sim.con.execute("SELECT COUNT(*) FROM results").fetchone()[0] == 0


@pytest.mark.parametrize("log, smspec, status, says", [
    (PARTWAY + "End of simulation\n", True, "done", None),
    (PARTWAY + "End of simulation\n", False, "failed", "without a summary file"),
    ("", True, "failed", "before its first time step"),
    (None, True, "failed", "before its first time step"),
])
def test_the_log_decides(run, log, smspec, status, says):
    sim, rid = run(log, smspec)
    r = sim._refresh(rid)
    assert r["status"] == status and r["returncode"] is None
    assert (says in r["note"]) if says else r["note"] is None


def test_a_reused_process_number_isn_t_the_run(run):
    p = _idle()
    try:
        sim, rid = run(pid=p.pid)
        assert sim._refresh(rid)["status"] == "failed"
    finally:
        p.kill()
        p.wait()


def test_the_run_s_own_process_is(run, tmp_path):
    p = _idle(f"--output-dir={tmp_path / 'r'}")
    try:
        sim, rid = run(pid=p.pid)
        assert sim._refresh(rid)["status"] == "running"
        assert not runner.is_run(p.pid, tmp_path / "r2") and not runner.is_run(p.pid, "") \
            and not runner.is_run(None, tmp_path / "r")
    finally:
        p.kill()
    os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOWAIT)
    assert not runner.is_run(p.pid, tmp_path / "r")          # ended, and not yet collected by its parent
    p.wait()
    assert sim._refresh(rid)["status"] == "failed"


def test_a_status_another_session_settled_stands(run):
    sim, rid = run()
    row = sim._run(rid)
    sim.con.execute("UPDATE runs SET status='stored' WHERE id=?", (rid,))
    sim._run = lambda _id, _real=sim._run, _seen=[]: _seen.append(1) or (row if len(_seen) == 1 else _real(_id))
    assert sim._refresh(rid)["status"] == "stored"


# ---- real OPM Flow

def _wait(sim, rid):
    for _ in range(600):
        r = sim._refresh(rid)
        if r["status"] != "running":
            return r
        time.sleep(0.1)
    raise AssertionError("the run didn't end")


def test_real_runs_across_a_restart(cfg, spe1_deck):
    pytest.importorskip("opm.simulators")
    cfg.max_parallel = 1
    first = SimService(cfg)
    rid = first.run_simulation(spe1_deck)["run_id"]
    proc = first.procs[rid]
    assert SimService(cfg)._refresh(rid)["status"] == "running"            # seen by another session while it runs
    row = first._run(rid)
    for _ in range(6000):
        if runner.progress(row["log_path"]).get("report_step", 0) >= 3:
            break
        time.sleep(0.005)
    os.kill(proc.pid, signal.SIGKILL)
    proc.wait()
    second = SimService(cfg)                                               # the restarted server
    good = second.run_simulation(spe1_deck)["run_id"]                      # the limit is 1: the dead run isn't one
    r = second._run(rid)
    assert r["status"] == "failed" and "it stopped before the end of its simulation, at day" in r["note"]
    second.procs[good].wait()
    third = SimService(cfg)
    assert _wait(third, good)["status"] == "done"
    assert third.store_results(good)["time_steps"] == 123
