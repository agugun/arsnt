"""#766: water that can flow above the OWC in a deck's initial state (`arsnt deck init-mobile-water`).

A synthetic column of eight cells (one inactive) in two EQLNUM regions, worked out by hand; what can't be evaluated
and why; the command; then SPE1 and SPE9 on real OPM Flow.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db
from arsnt.deck import init_mobile_water as MW
from arsnt.deck import init_view as IV
from arsnt.sim import state as ST
from tests.test_init_state import deck  # noqa: F401 - the fixture
from tests.test_m3_gate import _deck, needs_flow

PORV = [10.0, 10.0, 0.0, 10.0, 10.0, 10.0, 10.0, 10.0]          # the third cell is inactive
CONTACTS = [{"eqlnum": 1, "owc_depth": 1035.0}, {"eqlnum": 2, "owc_depth": 2015.0}]
SWCR = {1: 0.2, 2: 0.3}


def _state(scaling=False, drop=(), **static):
    """Region 1: depths 1000, 1010, 1030, 1040 (below its OWC); region 2: 2000, 2010, 2020 (below)."""
    logihead = [False] * 20
    logihead[IV.LOGIHEAD_ENDSCALE] = scaling
    st = {"PRESSURE": [100.0] * 7, "SWAT": [0.2, 0.2 + 5e-7, 0.5, 1.0, 0.25, 0.4, 1.0],
          "RPORV": [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0]}
    sta = {"PORV": PORV, "DEPTH": [1000.0, 1010.0, 1030.0, 1040.0, 2000.0, 2010.0, 2020.0], "DZ": [10.0] * 7,
           "EQLNUM": [1, 1, 1, 1, 2, 2, 2], "SATNUM": [1, 1, 1, 1, 2, 2, 2], **static}
    return {"state": {k: np.array(v) for k, v in st.items() if k not in drop}, "dims": [1, 1, 8],
            "static": {k: np.array(v, dtype=float) for k, v in sta.items() if k not in drop},
            "logihead": logihead, "unit_system": "METRIC"}


# ---- the rows

def test_each_region_is_the_hand_calculation():
    out = MW.mobile_water(_state(), CONTACTS, SWCR)
    assert out["swcr_source"] == "tables" and out["endpoint_scaling"] is False and out["judged"] is False
    assert out["pore_volume"] == "RPORV" and out["units"] == {"depth": "m"} and "transition zone" in out["note"]
    one, two = out["regions"]
    # 0.2 is critical itself, and 5e-7 above it is single precision: only the cell at 1030 holds mobile water
    assert one["above"] == {"cells": 3, "pore_volume": 7.0} and one["mobile"] == {"cells": 1, "pore_volume": 4.0}
    assert one["shallowest_depth"] == 1030.0 and one["height_above_owc"] == 5.0
    assert one["max_excess"] == pytest.approx(0.3) and one["swcr"] == {"min": 0.2, "max": 0.2}
    assert two["above"] == {"cells": 2, "pore_volume": 48.0} and two["mobile"] == {"cells": 1, "pore_volume": 32.0}
    assert two["max_excess"] == pytest.approx(0.1)


def test_the_bins_are_609_s_and_add_up():
    s = _state()
    out = MW.mobile_water(s, CONTACTS, SWCR)
    profiles = IV.depth_profiles(s, CONTACTS)
    for r, p in zip(out["regions"], profiles["regions"], strict=True):
        edges = {(b["top"], b["bottom"]) for b in p["bins"]}
        assert r["bin_thickness"] == p["bin_thickness"] and {(b["top"], b["bottom"]) for b in r["bins"]} <= edges
        for part in ("above", "mobile"):
            for k in ("cells", "pore_volume"):
                assert sum(b[part][k] for b in r["bins"]) == r[part][k]
    assert [b["top"] for b in out["regions"][0]["bins"]] == [1000.0, 1010.0, 1030.0]        # not the one below


def test_with_scaling_on_flow_s_own_value_per_cell_is_used():
    out = MW.mobile_water(_state(True, SWCR=[0.1, 0.3, 0.6, 0.2, 0.2, 0.5, 0.2]), CONTACTS, {})
    assert out["swcr_source"] == "init" and out["endpoint_scaling"] is True
    one, two = out["regions"]
    assert one["mobile"] == {"cells": 1, "pore_volume": 1.0} and one["swcr"] == {"min": 0.1, "max": 0.6}
    assert two["mobile"] == {"cells": 1, "pore_volume": 16.0}


def test_a_value_that_isn_t_finite_is_counted_apart():
    s = _state()
    s["state"]["SWAT"][2] = np.nan
    one = MW.mobile_water(s, CONTACTS, SWCR)["regions"][0]
    assert one["unknown_cells"] == 1 and one["above"]["cells"] == 3 and one["mobile"]["cells"] == 0
    assert one["shallowest_depth"] is None and one["height_above_owc"] is None and one["max_excess"] is None


def test_a_region_wholly_below_its_contact_has_no_cell_above():
    r = MW.mobile_water(_state(), [{"eqlnum": 1, "owc_depth": 900.0}], SWCR)["regions"][0]
    assert r["status"] == "available" and r["above"]["cells"] == 0 and r["swcr"] is None and r["bins"] == []


def test_without_dz_there_are_no_bins():
    r = MW.mobile_water(_state(drop=("DZ",)), CONTACTS, SWCR)["regions"][0]
    assert r["status"] == "available" and r["mobile"]["cells"] == 1 and r["bins"] == [] and "DZ" in r["bins_reason"]


# ---- what can't be evaluated, and why

@pytest.mark.parametrize("state, contacts, tables, why", [
    (_state(), [], SWCR, "stores no OWC"),
    (_state(), [{"eqlnum": 1, "owc_depth": None}], SWCR, "stores no OWC"),
    (_state(drop=("SWAT",)), CONTACTS, SWCR, "no SWAT"),
    (_state(), CONTACTS, {2: 0.3}, "for SATNUM 1"),
    (_state(True), CONTACTS, SWCR, "no SWCR per cell"),
    ({**_state(), "logihead": None}, CONTACTS, SWCR, "can't be told"),
])
def test_a_region_that_can_t_be_evaluated_says_why(state, contacts, tables, why):
    r = MW.mobile_water(state, contacts, tables)["regions"][0]
    assert r["status"] == "not_evaluated" and why in r["reason"] and "mobile" not in r


def test_only_the_tables_of_cells_above_the_contact_are_needed():
    s = _state(SATNUM=[1, 1, 1, 9, 2, 2, 2])                          # SATNUM 9 only below the contact
    assert MW.mobile_water(s, CONTACTS, SWCR)["regions"][0]["status"] == "available"


# ---- the command

def _tree(root):
    return {str(p): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_the_command_gives_what_is_declared_and_writes_nothing(cfg, deck, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr("arsnt.core.config.load", lambda *a, **k: cfg)
    monkeypatch.setattr(IV, "initial_state", lambda folder: _state())
    before = _tree(cfg.file_store)
    main(["deck", "init-mobile-water", str(deck[0]), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert set(out) == set(contract.COMMANDS["deck init-mobile-water"]["json"])
    assert out["view_sha256"] == deck[2] and out["view_current"] is False and out["view_not_current_reason"]
    assert _tree(cfg.file_store) == before
    with pytest.raises(SystemExit) as e:
        main(["deck", "init-mobile-water", "999", "--json"])
    got = capsys.readouterr()
    assert e.value.code == 1 and got.out == "" and "no deck 999" in got.err


def test_files_without_what_it_needs_are_refused():
    with pytest.raises(ST.StateError, match="no PORV, DEPTH"):
        MW.mobile_water(_state(drop=("DEPTH",)), CONTACTS, SWCR)


# ---- real OPM Flow (CI)

@needs_flow
@pytest.mark.parametrize("which, swcr, above, mobile", [("SPE1", 0.36, 300, 0), ("SPE9", 0.17835, 6025, 4325)])
def test_a_real_view(cfg, which, swcr, above, mobile):
    d = _deck(cfg, which)
    out = MW.read_workspace_mobile_water(cfg, d["deck_id"])
    assert out["deck"]["name"] == which and out["view_current"] is True and out["swcr_source"] == "tables"
    (r,) = out["regions"]
    assert r["status"] == "available" and r["swcr"] == {"min": swcr, "max": swcr}
    assert r["above"]["cells"] == above and r["mobile"]["cells"] == mobile
    with db.connect(cfg.database) as con:
        assert r["owc_depth"] == con.execute("SELECT owc_depth FROM contacts").fetchone()[0]
