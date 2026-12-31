"""#810: a well that never opens needs no completion; one that opens does."""
import pytest

from arsnt.core import models
from arsnt.core.db import connect
from arsnt.core.files import register_file
from tests.test_m3_gate import needs_flow
from tests.test_validators_geo_well import make_geo, make_well


def _add(con, vid, *events, name="IDLE", origin="built"):
    con.execute("UPDATE well_model_versions SET origin = ? WHERE id = ?", (origin, vid))
    like = con.execute("SELECT group_name, ref_depth FROM wells WHERE version_id = ?", (vid,)).fetchone()
    models.write_tables(con, "well", vid, "wells", [
        dict(well_name=name, well_type="PRODUCER", preferred_phase="OIL", group_name=like[0], head_i=5, head_j=5,
             ref_depth=like[1])])
    for date, mode, status in events:
        con.execute("INSERT INTO well_events (version_id, well_name, event_date, mode, status, control, oil_rate, bhp) "
                    "VALUES (?, ?, ?, ?, ?, 'ORAT', 100, 100)", (vid, name, date, mode, status))


def _completion_errors(con, vid):
    return [e["message"] for e in models.run_validator(con, "well", vid)["errors"] if e["rule"] == "completions"]


SHUT, STOP, OPEN = (("2026-02-01", "PREDICTION", s) for s in ("SHUT", "STOP", "OPEN"))
HISTORY = ("2026-01-01", "HISTORY", "OPEN")


@pytest.mark.parametrize("events", [(), (SHUT,), (STOP,)])
def test_a_well_that_never_opens_needs_none(cfg, events):
    con = connect(cfg.database)
    vid = make_well(con, make_geo(con))
    _add(con, vid, *events)
    assert _completion_errors(con, vid) == []


@pytest.mark.parametrize("events", [(OPEN,), (HISTORY,), (HISTORY, SHUT), (("2026-01-01", "PREDICTION", "SHUT"), OPEN)])
def test_one_that_opens_at_any_time_does(cfg, events):
    con = connect(cfg.database)
    vid = make_well(con, make_geo(con))
    _add(con, vid, *events)
    assert _completion_errors(con, vid) == ["well IDLE has no completions"]


@pytest.mark.parametrize("events", [(), (SHUT,)])
def test_an_imported_model_s_events_can_t_show_it_never_opens(cfg, events):
    """Its deck may open the well with a keyword kept as text, such as WELOPEN."""
    con = connect(cfg.database)
    vid = make_well(con, make_geo(con))
    _add(con, vid, *events, origin="imported")
    assert _completion_errors(con, vid) == ["well IDLE has no completions"]


@needs_flow
def test_flow_runs_the_deck_and_the_other_wells_are_unchanged(cfg, qc_file):
    """The whole way: models with a planned well, their deck, and a real run beside the same one without it."""
    pytest.importorskip("opm.simulators")
    from arsnt.deck.build import build_deck
    from arsnt.deck.init_review import accept
    from arsnt.servers.sim_server import SimService
    from arsnt.sim.runner import read_all
    from tests import spe1_models as M
    M.clone(cfg)
    con = connect(cfg.database)
    base = con.execute("SELECT v.id FROM well_model_versions v JOIN well_models m ON m.id = v.well_model_id "
                       "WHERE m.name = ?", (M.WELLS,)).fetchone()[0]
    header, tables = (models.get_model(con, "well", base)[k] for k in ("header", "tables"))
    vid = models.create_version(con, "well", "PLANNED", {k: header[k] for k in (
        "unit_system", "geo_version_id", "start_date")})["version_id"]
    for t in ("well_groups", "wells", "well_completions", "well_events"):
        models.write_tables(con, "well", vid, t, [{k: v for k, v in r.items() if k not in ("id", "version_id")}
                                                  for r in tables[t]])
    _add(con, vid, ("2015-03-01", "PREDICTION", "SHUT"), name="NEXT")
    assert models.run_validator(con, "well", vid)["errors"] == []
    report = register_file(con, qc_file, "qc_report")
    models.submit_for_review(con, "well", vid, report)
    models.decide(con, "well", vid, "approved", "tester", report)
    con.commit()
    sim, out = SimService(cfg), {}
    for wells in (M.WELLS, "PLANNED"):
        d = build_deck({"name": f"D_{wells}", "fluid": M.FLUID, "geo": M.GEO, "res": M.RES, "well": wells,
                        "years": 1, "report": "monthly", "requirement": "#810"}, cfg)
        assert d["ok"], d
        accept(cfg, con, d["deck_id"], "tester")
        run_id = sim.run_simulation(d["deck_id"])["run_id"]
        done = sim.wait(run_id, 300)
        assert done["ok"], done
        smspec = con.execute("SELECT smspec_path FROM runs WHERE id = ?", (run_id,)).fetchone()[0]
        out[wells] = read_all(smspec)
    (t0, v0), (t1, v1) = out[M.WELLS], out["PLANNED"]
    assert t0 == t1 and {k: v1[k] for k in v0} == v0
    assert not any(v1.get("WOPR:NEXT", [0.0]))
