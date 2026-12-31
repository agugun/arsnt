"""#800: `arsnt runs stop` ends a running simulation, only the run's own process, and records who stopped it."""
import getpass
import subprocess
import sys
import time

import pytest

from arsnt import cli
from arsnt.servers.sim_server import TOOLS, SimService
from arsnt.servers.sim_server import wrap as swrap
from arsnt.sim import runner
from tests.test_run_recovery import PARTWAY, run  # noqa: F401 - the fixture

CODE = "import signal, time\n{}\nprint('up', flush=True)\ntime.sleep(60)"


def _without_pidfd(monkeypatch):
    """As a Python built without these functions, such as uv's 3.12.13 (#823)."""
    monkeypatch.delattr("os.pidfd_open", raising=False)
    monkeypatch.delattr("signal.pidfd_send_signal", raising=False)


@pytest.fixture(params=["this Python", "a Python without pidfd_open"])
def flow(request, tmp_path, monkeypatch):
    """flow(setup) -> a process that looks like the run's, in the folder the `run` fixture uses."""
    if request.param != "this Python":
        _without_pidfd(monkeypatch)
    started = []

    def go(setup=""):
        p = subprocess.Popen([sys.executable, "-c", CODE.format(setup), f"--output-dir={tmp_path / 'r'}"],
                             stdout=subprocess.PIPE)
        p.stdout.readline()
        started.append(p)
        return p
    yield go
    for p in started:
        p.kill()
        p.wait()


def test_a_run_is_stopped_from_the_terminal(cfg, run, flow, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr("arsnt.core.config.load", lambda *a, **k: cfg)
    p = flow()
    sim, rid = run(pid=p.pid, note="study A")
    with pytest.raises(SystemExit) as e:
        cli.main(["runs", "stop", str(rid)])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "Stopped run" in out and "day 90 of 3650" in out
    assert p.wait(5) == -15                                                # asked, not killed
    r = sim._run(rid)
    assert r["status"] == "failed" and r["finished_at"]
    assert r["note"].startswith(f"study A; stopped by {getpass.getuser()} on ") and "report step 3 of 120" in r["note"]
    with pytest.raises(SystemExit) as e:
        cli.main(["runs", "stop", str(rid)])
    assert e.value.code == 2 and "nothing to stop" in capsys.readouterr().out


def test_one_that_ignores_the_request_is_killed(run, flow):  # noqa: F811
    p = flow("signal.signal(signal.SIGTERM, signal.SIG_IGN)")
    sim, rid = run(pid=p.pid)
    assert sim.stop_run(rid, "tester", grace_s=0.2)["stopped"] is True
    assert p.wait(5) == -9 and sim._run(rid)["status"] == "failed"


def test_a_process_that_isn_t_the_run_s_is_never_signalled(run, tmp_path):  # noqa: F811
    p = subprocess.Popen([sys.executable, "-c", CODE.format(""), f"--output-dir={tmp_path / 'other'}"],
                         stdout=subprocess.PIPE)
    p.stdout.readline()
    try:
        assert runner.stop(p.pid, tmp_path / "r") is None and p.poll() is None
        sim, rid = run(pid=p.pid)
        r = swrap(sim, "stop_run")(run_id=rid, by="tester")
        assert r["ok"] is False and "nothing to stop" in r["message"] and p.poll() is None
    finally:
        p.kill()
        p.wait()


def test_a_process_that_has_gone_is_not_the_run_s_on_any_python(tmp_path, monkeypatch):
    p = subprocess.Popen([sys.executable, "-c", ""])
    p.wait()
    assert runner.stop(p.pid, tmp_path / "r") is None
    _without_pidfd(monkeypatch)
    with pytest.raises(ProcessLookupError):
        runner._pidfd_open(p.pid)
    assert runner.stop(p.pid, tmp_path / "r") is None


def test_a_run_that_finishes_first_is_done(run, flow, monkeypatch):  # noqa: F811
    p = flow()
    sim, rid = run(PARTWAY + "End of simulation\n", pid=p.pid)     # its last line written, not yet gone
    r = sim.stop_run(rid, "tester")
    assert r["stopped"] is False and r["run"]["status"] == "done" and r["run"]["note"] is None


def test_agents_have_no_such_tool():
    assert "stop_run" not in TOOLS


def test_a_real_run_is_stopped(cfg, spe1_deck):
    pytest.importorskip("opm.simulators")
    owner = SimService(cfg)
    rid = owner.run_simulation(spe1_deck)["run_id"]
    log = owner._run(rid)["log_path"]
    for _ in range(6000):
        if runner.progress(log).get("report_step", 0) >= 3:
            break
        time.sleep(0.005)
    r = SimService(cfg).stop_run(rid, "tester")                            # from another session
    assert r["stopped"] is True and "stopped by tester" in r["run"]["note"]
    assert owner._refresh(rid)["status"] == "failed" and owner.procs[rid].wait(5) != 0
    assert swrap(owner, "wait")(run_id=rid)["ok"] is False
    s = swrap(owner, "store_results")(run_id=rid)
    assert s["ok"] is False and "is failed" in s["message"]
