"""#802: a deck asks Flow for what the material balance of each phase needs."""
import pytest

from arsnt.core import db
from arsnt.deck.init_review import accept
from arsnt.deck.render import summary_lines
from arsnt.servers.sim_server import SimService
from arsnt.sim.qc_data import read_workspace_sim_qc_data
from tests.test_m3_gate import _deck, needs_flow

NEEDS = {"FOIP", "FGIP", "FWIP", "FOPT", "FGPT", "FWPT", "FGIT", "FWIT", "FAQT"}


@pytest.mark.parametrize("spec", [{}, {"summary": ["FOPR"]},
                                  {"summary_passthrough": [{"keyword": "FGIP", "raw_text": "FGIP"}]}])
def test_every_deck_asks_for_them_once(spec):
    asked = [ln.split()[0] for ln in summary_lines(spec) if not ln.startswith("--")]
    assert NEEDS <= set(asked) and all(asked.count(v) == 1 for v in NEEDS)


@needs_flow
@pytest.mark.parametrize("which", ["SPE1", "SPE9"])
def test_each_phase_of_a_real_run_is_evaluated(cfg, which):
    deck_id = _deck(cfg, which)["deck_id"]
    con = db.connect(cfg.database)
    accept(cfg, con, deck_id, "tester")
    con.close()
    sim = SimService(cfg)
    run_id = sim.run_simulation(deck_id)["run_id"]
    assert sim.wait(run_id, 600)["ok"]
    phases = read_workspace_sim_qc_data(cfg, run_id)["material_balance"]["phases"]
    assert {p["phase"]: p["status"] for p in phases} == {"oil": "pass", "water": "pass", "gas": "pass"}
    assert all(p["influx_vector"] is None for p in phases)               # neither case has an aquifer
