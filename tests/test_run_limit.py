"""#808: the limit on parallel runs holds when sessions start runs at the same moment."""
import subprocess
import threading

import pytest

from arsnt.core.errors import ToolError
from arsnt.servers.sim_server import SimService
from arsnt.sim import runner


@pytest.fixture
def held(cfg, monkeypatch):
    """Runs are prepared until released, and none starts Flow: (preparing, release)."""
    cfg.max_parallel = 1
    preparing, release = threading.Event(), threading.Event()

    def start(*a, **k):
        preparing.set()
        assert release.wait(20)
        raise RuntimeError("no Flow in this test")
    monkeypatch.setattr(runner, "start", start)
    yield preparing, release
    release.set()


def test_a_run_being_prepared_takes_a_place(cfg, spe1_deck, held):
    preparing, release = held
    said = []

    def first():
        try:
            SimService(cfg).run_simulation(spe1_deck)
        except ToolError as e:
            said.append(e.message)
    t = threading.Thread(target=first)
    t.start()
    assert preparing.wait(20)
    other = SimService(cfg)
    with pytest.raises(ToolError, match="1 runs already active"):
        other.run_simulation(spe1_deck)
    assert other.con.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1       # the refused start left none
    release.set()
    t.join(20)
    assert said == ["no Flow in this test"]
    row = other._run(1)
    assert row["status"] == "failed" and row["pid"] is None
    assert other._reserve(spe1_deck, None) == 2                                    # its place is free again


def test_only_one_of_many_gets_the_last_place(cfg, spe1_deck):
    cfg.max_parallel = 1
    got, go = [], threading.Barrier(8)

    def take():
        s = SimService(cfg)
        go.wait()
        try:
            got.append(s._reserve(spe1_deck, None))
        except ToolError:
            pass
    threads = [threading.Thread(target=take) for _ in range(8)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert len(got) == 1


def test_a_session_that_ended_while_preparing_gives_its_place_back(cfg, spe1_deck):
    cfg.max_parallel = 1
    s = SimService(cfg)
    gone = subprocess.Popen(["true"])
    gone.wait()
    rid = s._reserve(spe1_deck, "study A")
    s.con.execute("UPDATE runs SET pid=? WHERE id=?", (gone.pid, rid))
    assert s._reserve(spe1_deck, None) != rid
    row = s._run(rid)
    assert row["status"] == "failed" and row["note"] == "study A; the session starting it ended before Flow started"


def test_a_run_queued_before_this_holds_no_place(cfg, spe1_deck):
    cfg.max_parallel = 1
    s = SimService(cfg)
    s.con.execute("INSERT INTO runs(deck_id, out_dir) VALUES (?, '')", (spe1_deck,))
    assert s._reserve(spe1_deck, None)
