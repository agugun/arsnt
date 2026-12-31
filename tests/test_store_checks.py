"""#799: a summary with a fault isn't stored, in part or at all, and says what is wrong."""
import math

import pytest

from arsnt.core import db
from arsnt.servers.sim_server import SimService
from arsnt.servers.sim_server import wrap as swrap
from arsnt.sim import runner

GOOD = ([1.0, 2.0, 3.0], {"FOPR": [3.0, 2.0, 1.0], "FPR": [9.0, 8.0, 7.0]})


@pytest.fixture
def store(cfg, spe1_deck, monkeypatch):
    """store(times, vectors, unread) -> the answer of store_results for a finished run with that summary."""
    con = db.connect(cfg.database)
    rid = con.execute("INSERT INTO runs(deck_id, status, out_dir, smspec_path) VALUES (?, 'done', 'x', 'x.SMSPEC')",
                      (spe1_deck,)).lastrowid
    con.commit()

    def go(t, vecs, unread=()):
        monkeypatch.setattr(runner, "read_all", lambda p: (t, vecs))
        monkeypatch.setattr(runner, "unreadable", lambda p, v: list(unread))
        return swrap(SimService(cfg), "store_results")(run_id=rid)
    go.rows = lambda: con.execute("SELECT vector, time_days, value FROM results WHERE run_id=? ORDER BY 1, 2",
                                  (rid,)).fetchall()
    go.status = lambda: con.execute("SELECT status FROM runs WHERE id=?", (rid,)).fetchone()[0]
    return go


@pytest.mark.parametrize("t, vecs, says", [
    ([], {}, "no time steps"),
    ([1.0, 1.0, 2.0], {"FOPR": [1.0, 2.0, 3.0]}, "its time repeats at day 1"),
    ([1.0, 3.0, 2.0], {"FOPR": [1.0, 2.0, 3.0]}, "its time goes backward at day 2"),
    ([1.0, math.nan], {"FOPR": [1.0, 2.0]}, "a time isn't finite"),
    ([1.0, 2.0], {"FOPR": [1.0, 2.0], "FPR": [5.0]}, "not 2 values, one per time step: FPR"),
    ([1.0, 2.0], {"FOPR": [1.0, 2.0], "FPR": [5.0, -math.inf]}, "infinite values: FPR"),
])
def test_a_fault_is_named_and_nothing_is_stored(store, t, vecs, says):
    r = store(t, vecs)
    assert r["ok"] is False and says in r["message"] and "Nothing was stored" in r["message"]
    assert store.rows() == [] and store.status() == "done"
    assert store(*GOOD)["ok"] and store.status() == "stored" and len(store.rows()) == 6     # tried again


def test_every_fault_is_named_and_long_lists_are_cut():
    faults = runner.summary_faults([1.0, 1.0, 1.0, 0.5], {f"V{i:02}": [1.0] for i in range(12)})
    assert faults[0] == "its time repeats at day 1 and 1 more" and "backward at day 0.5" in faults[1]
    assert faults[2].endswith("V09 and 2 more")


def test_undefined_values_are_no_fault_and_unread_vectors_are_named(store):
    r = store([1.0, 2.0], {"FOPR": [math.nan, 2.0]}, ["WBHP:P1"])
    assert r["ok"] and r["unreadable"] == ["WBHP:P1"] and "couldn't be read: WBHP:P1" in r["spoken_summary"]
    assert [tuple(x) for x in store.rows()] == [("FOPR", 2.0, 2.0)]


def test_a_vector_the_reader_can_t_read_is_found(monkeypatch):
    ecl = pytest.importorskip("opm.io.ecl")

    class Smry:
        def __init__(self, path):
            pass

        def keys(self):
            return ["TIME", "YEARS", "FOPR", "BAD"]

        def __getitem__(self, k):
            if k == "BAD":
                raise ValueError(k)
            return [1.0, 2.0]
    monkeypatch.setattr(ecl, "ESmry", Smry)
    t, vecs = runner.read_all("x")
    assert list(vecs) == ["FOPR"] and runner.unreadable("x", vecs) == ["BAD"]


def test_a_real_run_is_stored_whole(cfg, spe1_deck):
    pytest.importorskip("opm.simulators")
    sim = SimService(cfg)
    rid = swrap(sim, "run_simulation")(deck_id=spe1_deck)["run_id"]
    r = swrap(sim, "wait")(run_id=rid, timeout_s=300)
    assert r["ok"] and r["time_steps"] == 123 and r["unreadable"] == [] and r["undefined"] == []
    n = sim.con.execute("SELECT COUNT(*) FROM results WHERE run_id=?", (rid,)).fetchone()[0]
    assert n == r["vectors"] * 123
