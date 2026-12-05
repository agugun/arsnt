"""A run whose summary has undefined (NaN) values is stored (#184): Volve's ROEW:7 and ROEW:9 are NaN throughout, as
those regions hold no oil. The NaN values aren't stored, a vector with none defined is named, and a finished run whose
store failed is stored after the fact (`arsnt runs store N`)."""
import math

import pytest

from arsnt.servers.sim_server import SimService
from arsnt.servers.sim_server import wrap as swrap
from arsnt.sim import runner

pytest.importorskip("opm.simulators")


def test_nan_values_are_skipped_and_named(cfg, hello_deck, monkeypatch):
    sim = SimService(cfg)
    S = lambda n, **k: swrap(sim, n)(**k)  # noqa: E731
    a = S("run_simulation", deck_id=hello_deck)
    S("wait", run_id=a["run_id"], timeout_s=300)
    run_id, con = a["run_id"], sim.con
    con.execute("DELETE FROM results WHERE run_id=?", (run_id,))
    con.execute("UPDATE runs SET status='done' WHERE id=?", (run_id,))    # as a run whose store failed
    con.commit()

    read_all = runner.read_all

    def with_nan(smspec):
        t, vecs = read_all(smspec)
        vecs["ROEW:7"] = [math.nan] * len(t)                                  # undefined throughout
        vecs["ROEW:1"] = [math.nan] + [0.5] * (len(t) - 1)                    # undefined at the start only
        return t, vecs
    monkeypatch.setattr(runner, "read_all", with_nan)

    r = S("store_results", run_id=run_id)
    assert r["ok"] and r["undefined"] == ["ROEW:7"], r
    assert "Not stored, undefined throughout: ROEW:7." in r["spoken_summary"]
    n = lambda v: con.execute("SELECT COUNT(*) FROM results WHERE run_id=? AND vector=?",  # noqa: E731
                              (run_id, v)).fetchone()[0]
    assert n("ROEW:7") == 0 and n("ROEW:1") == r["time_steps"] - 1 and n("FOPR") == r["time_steps"]
    assert con.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()[0] == "stored"


def test_runs_store_from_the_terminal(cfg, hello_deck, capsys, monkeypatch):
    from arsnt import cli
    sim = SimService(cfg)
    a = swrap(sim, "run_simulation")(deck_id=hello_deck)
    swrap(sim, "wait")(run_id=a["run_id"], timeout_s=300)
    monkeypatch.setattr(cli.cfgmod, "load", lambda _path: cfg)
    with pytest.raises(SystemExit) as e:
        cli.main(["runs", "store", str(a["run_id"])])
    assert e.value.code == 0 and "already stored" in capsys.readouterr().out
