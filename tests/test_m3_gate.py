"""The M3 gate (#441, #622): the initialization QC from a deck to a reviewer's decision, on OPM Flow.

- SPE1 and SPE9, each a study whose four models a person approved and whose deck was built and initialised
  (tests/spe1_template.py, tests/spe9_template.py): `deck qc-data` gives fluid in place from the cells beside Flow's
  (#608), depth profiles (#609) and region references (#618), every reference passing.
- An invalid region, both ways: a deck whose SATNUM names a table it doesn't hold, which Flow refuses; and stored
  models lacking a table for a region the cells use, which Core's check fails.
- A stale acceptance: accepted, made again unchanged (still current), then made again from a changed deck (stale,
  and the run refused until accepted again).

No tolerance is asserted on Core's sums beside Flow's (#608 D5): only that both are there and finite.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from pathlib import Path

import pytest

from arsnt.core import db
from arsnt.core.errors import ToolError
from arsnt.deck import init_review as ir
from arsnt.deck import init_view as IV
from arsnt.deck.qc_data import read_workspace_init_qc_data

needs_flow = pytest.mark.skipif(not shutil.which("flow"), reason="the initialisation view needs the OPM Flow binary")

BY_DESIGN = {"fip_pvt_evaluation_not_independent",      # Flow's FVFs are used (#608 D2)
             "hydrostatic_profile_not_computed"}        # no phase densities (#609 D4)
NO_VAPOIL = {"independent_fip_partial"}                 # neither deck has vaporized oil, so no RV to sum


def test_the_spe9_fixture_is_the_samples_copy():
    """The files are the ones `arsnt samples` gives users, by the checksums Core records for them (NOTICE.md)."""
    cases = json.loads(Path("arsnt/samples/cases.json").read_text())["spe9"]
    folder = Path(__file__).with_name("data") / "spe9"
    for name in ("SPE9.DATA", "TOPSVALUES.DATA", "PERMVALUES.DATA"):
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == cases[f"inbox/{name}"], name


def _deck(cfg, which: str) -> dict:
    if which == "SPE1":
        from tests.spe1_template import clone
    else:
        from tests.spe9_template import clone
    d = clone(cfg)
    assert d.get("init_view") and not d.get("init_view_error"), d.get("init_view_error")
    return d


@needs_flow
@pytest.mark.parametrize("which", ["SPE1", "SPE9"])
def test_a_supported_deck_from_its_view_to_the_dataset(cfg, which):
    d = _deck(cfg, which)
    ds = read_workspace_init_qc_data(cfg, d["deck_id"])
    assert ds["init_view"]["status"] == "available" and ds["init_review"]["state"] == "pending"
    assert ds["init_view"]["current"] is True and ds["acceptance_gate"]["view_current"] is True

    fip = ds["independent_fip"]
    assert fip["status"] == "available" and fip["cells"] > 0
    rows = {r["component"]: r for r in fip["field"]}
    assert rows["oil_vaporized"]["status"] == "not_evaluated" and rows["oil_vaporized"]["missing"] == ["RV"]
    for name in ("oil_liquid", "oil_total", "gas_free", "gas_dissolved", "gas_total", "water"):
        r = rows[name]
        assert r["status"] == "evaluated" and r["flow"] is not None and r["unit"], (which, name)
        assert math.isfinite(r["core"]) and math.isfinite(r["abs_delta"]), (which, name)
    for reg in fip["regions"]:
        assert all(c["status"] == "evaluated" for c in reg["components"] if c["component"] != "oil_vaporized")

    prof = ds["depth_profiles"]
    assert prof["status"] == "available" and prof["pore_volume"] == "RPORV"
    for reg in prof["regions"]:
        assert reg["status"] == "available" and reg["contacts"] is not None, (which, reg["eqlnum"])
        assert sum(b["cells"] for b in reg["bins"]) == reg["cells"]

    refs = ds["region_references"]
    assert refs["status"] == "available"
    for a in refs["arrays"]:
        assert a["status"] == "pass", (which, a)
    checks = {c["check"]: c["status"] for c in ds["deck_checks"]["checks"] if c["area"] == "regions"}
    assert checks and set(checks.values()) == {"pass"}

    cov = ds["table_coverage"]                                         # #638: no end-point scaling in either deck
    assert cov["status"] == "available" and cov["endpoint_scaling"]["on"] is False, (which, cov)
    for a in cov["arrays"]:
        assert a["status"] == "evaluated" and a["tables"], (which, a)
        for t in a["tables"]:
            assert t["status"] == "evaluated" and t["values"], (which, t)
            assert all(v["status"] == "evaluated" and v["cells"] > 0 for v in t["values"]), (which, t)
    assert {(t["table"], t["column"]) for a in cov["arrays"] for t in a["tables"]} >= {
        ("pvto", "pressure"), ("pvto", "rs"), ("pvdg", "pressure"), ("swof", "sw"), ("sgof", "sg")}

    comp = ds["completions"]                                           # #642: every well connected, as built
    assert comp["status"] == "available" and comp["wells"], (which, comp)
    for w in comp["wells"]:
        assert w["connections"] and w["connections_step"] is not None and not w["not_evaluated_records"], (which, w)
        for c in w["connections"]:
            assert c["in_schedule"] and c["active"] and c["cell_depth"] is not None and c["cf"] > 0, (which, c)
    assert not set(comp["flags"]) & {"inactive_cell", "not_in_schedule", "connected_twice", "zero_factor",
                                     "factor_not_given", "outside_grid"}, (which, comp["flags"])
    flagged = {w["well"] for w in comp["wells"] for c in w["connections"] if c["flags"]}
    assert flagged == (set() if which == "SPE1" else {"INJE1"}), (which, flagged)   # SPE9's water injector, K 11-15
    assert comp["flags"] == ({} if which == "SPE1" else {"below_owc": 5}), (which, comp["flags"])

    assert set(ds["scope_gaps"]) == BY_DESIGN | NO_VAPOIL, (which, ds["scope_gaps"])
    # what Flow and Core give, for the issue's record; never judged
    print(which, {r["component"]: (r["core"], r["flow"], r["rel_delta"]) for r in fip["field"]})
    print(which, {(a["array"], t["table"], t["column"], v["value"]): (v["table_min"], v["table_max"], v["cell_min"],
                   v["cell_max"], v["below_cells"], v["above_cells"])
                  for a in cov["arrays"] for t in a["tables"] for v in t["values"]})
    print(which, comp["units"], comp["flags"], {w["well"]: (w["connections_step"], len(w["connections"]))
                                                for w in comp["wells"]})


def _cells(con, deck_id: int) -> int:
    g = con.execute("SELECT g.nx * g.ny * g.nz FROM decks d JOIN geo_model_versions g ON g.id = d.geo_version_id "
                    "WHERE d.id = ?", (deck_id,)).fetchone()
    return int(g[0])


@needs_flow
def test_a_region_naming_no_table_is_refused_by_flow(cfg):
    """(a) The deck's SATNUM names table 2, and the deck holds one: Flow refuses it ("Invalid region numbers"),
    already in the dry run that lists what the deck reads, so before the view's folder is cleared: the view made at
    the deck's build stays. The dataset says it no longer describes the deck (#622's finding), and nobody can accept
    it."""
    d = _deck(cfg, "SPE1")
    con = db.connect(cfg.database)
    deck = Path(d["path"])
    text = deck.read_text()
    bad = f"SATNUM\n {_cells(con, d['deck_id'])}*2 /\n"
    i = text.index("\nSOLUTION\n") + 1
    deck.write_text(text[:i] + ("" if "\nREGIONS\n" in text[:i] else "REGIONS\n") + bad + text[i:])
    with pytest.raises(ToolError) as e:
        IV.build_init_view(cfg, con, d["deck_id"])
    assert e.value.code == "INIT_VIEW_FAILED"                         # at Core's dry run, before the view itself
    assert "Invalid region numbers" in e.value.message, e.value.message   # Flow's own reason
    ds = read_workspace_init_qc_data(cfg, d["deck_id"])
    assert ds["init_view"]["current"] is False and ds["init_view"]["not_current_reason"] == "its deck file changed"
    assert "init_view_not_current" in ds["scope_gaps"] and ds["acceptance_gate"]["view_current"] is False
    with pytest.raises(ToolError, match="its deck file changed"):
        ir.accept(cfg, con, d["deck_id"], "tester")


@needs_flow
def test_a_region_whose_stored_table_is_gone_fails_core_s_check(cfg, monkeypatch):
    """(b) Flow initialises the deck, but the stored models no longer hold SATNUM 1's SGOF. An approved version is
    frozen (its tables can't change), so this stands in by reading the stored tables without it: the region
    reference fails, and the dataset counts the failure."""
    d = _deck(cfg, "SPE1")
    con = db.connect(cfg.database)
    real = IV.stored_tables

    def without_sgof(con_, deck_):
        got = real(con_, deck_)
        assert got["tables"]["SATNUM"].pop("sgof", None) == [1]       # SPE1 has one SGOF table
        got["tables"]["SATNUM"]["sgof"] = [2]                         # held, but for a number no cell uses
        return got
    monkeypatch.setattr(IV, "stored_tables", without_sgof)
    IV.build_init_view(cfg, con, d["deck_id"])
    ds = read_workspace_init_qc_data(cfg, d["deck_id"])
    sat = {a["array"]: a for a in ds["region_references"]["arrays"]}["SATNUM"]
    assert sat["status"] == "fail" and sat["values"][0]["missing"] == ["sgof"]
    assert {"table": "sgof", "value": 2} in sat["unused"]
    check = {c["check"]: c for c in ds["deck_checks"]["checks"]}["satnum_tables"]
    assert check["status"] == "fail" and "SATNUM 1" in check["detail"] and "no sgof" in check["detail"]
    assert "deck_consistency_check_failures" in ds["scope_gaps"]


@needs_flow
def test_an_acceptance_goes_stale_when_the_view_is_made_from_a_changed_deck(cfg):
    from arsnt.servers.sim_server import SimService, wrap
    d = _deck(cfg, "SPE1")
    con = db.connect(cfg.database)
    ir.accept(cfg, con, d["deck_id"], "tester")
    assert read_workspace_init_qc_data(cfg, d["deck_id"])["init_review"]["state"] == "accepted_current"

    IV.build_init_view(cfg, con, d["deck_id"])                        # made again, nothing changed: the same view
    ds = read_workspace_init_qc_data(cfg, d["deck_id"])
    assert ds["init_review"]["state"] == "accepted_current" and "stale_init_acceptance" not in ds["scope_gaps"]
    ir.require(cfg, con, d["deck_id"])

    deck = Path(d["path"])                                            # the datum pressure, 10 higher
    text, n = re.subn(r"(EQUIL\n\s*\S+\s+)(\S+)", lambda m: m.group(1) + f"{float(m.group(2)) + 10:g}",
                      deck.read_text(), count=1)
    assert n == 1
    deck.write_text(text)
    IV.build_init_view(cfg, con, d["deck_id"])
    ds = read_workspace_init_qc_data(cfg, d["deck_id"])
    assert ds["init_review"]["state"] == "stale_acceptance" and "stale_init_acceptance" in ds["scope_gaps"]
    assert ds["init_view"]["current"] is True                         # made from the deck as it now is
    assert ds["acceptance_gate"]["view_sha256"] != ds["acceptance_gate"]["accepted_sha256"]
    with pytest.raises(ToolError) as e:
        ir.require(cfg, con, d["deck_id"])
    assert e.value.code == ir.NOT_ACCEPTED
    r = wrap(SimService(cfg), "run_simulation")(deck_id=d["deck_id"])
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED
