"""#642: the deck's well connections against the initialized grid. Each well's connections at the first report step
where it has any, as opm.io's Schedule gives them, with the deck's raw COMPDAT records for what the Schedule merges or
drops; each beside its cell: active, depth, EQLNUM, contacts and initial saturations. Reported, not judged."""
from __future__ import annotations

import builtins
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

from arsnt import contract
from arsnt.core import db
from arsnt.deck import importer
from arsnt.deck import init_view as IV
from arsnt.deck.qc_data import read_workspace_init_qc_data
from tests.test_init_qc_dataset import _seed_validated_deck, _write_init_view

SPE1 = Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA"
CONTACTS = [{"eqlnum": 1, "owc_depth": 1050.0, "goc_depth": 1020.0}]

# a 2 x 1 x 2 grid: (2,1,1) inactive; the other three active, in natural order (1,1,1), (1,1,2), (2,1,2)
DIMS = [2, 1, 2]
PORV = [10.0, 0.0, 30.0, 40.0]


def _state(**static):
    return {"state": {"SWAT": np.asarray([0.1, 0.9, 1.0]), "SGAS": np.asarray([0.6, 0.0, 0.0])},
            "static": {"PORV": np.asarray(PORV), "DEPTH": np.asarray([1000.0, 1100.0, 1100.0]),
                       "EQLNUM": np.asarray([1.0, 1.0, 1.0]), **static},
            "dims": DIMS}


def _conn(i, j, k, cf=2.0, depth=None, state="OPEN"):
    return {"i": i, "j": j, "k": k, "state": state, "cf_si": cf, "depth_si": depth}


def _rec(well, i, j, k1, k2=None, cf=0.0, step=0):
    return {"step": step, "well": well, "i": i, "j": j, "k1": k1, "k2": k2 or k1, "cf": cf}


def _conns(wells, compdat=()):
    return {"status": "available", "unit_system": "Metric", "report_steps": 3, "wells": wells,
            "compdat": list(compdat)}


def _well(name, conns, defined=0, step=0):
    return {"name": name, "defined_step": defined, "connections_step": step if conns else None,
            "defined_date": "2026-01-01", "connections_date": "2026-01-01" if conns else None, "connections": conns}


@pytest.fixture(autouse=True)
def _si(monkeypatch):
    """OPM's factors for METRIC (a metre; TRANX's cP.rm3/day/bar), without parsing a deck."""
    monkeypatch.setattr(importer, "si_factor", lambda units, name: {"DEPTH": 1.0, "TRANX": 0.5}[name])


def _by_cell(well):
    return {(c["i"], c["j"], c["k"]): c for c in well["connections"]}


def test_each_connection_beside_its_cell():
    out = IV.completion_checks(_state(), _conns([_well("P1", [_conn(1, 1, 1, cf=2.0, depth=1001.0),
                                                              _conn(1, 1, 2, cf=3.0)])]), CONTACTS)
    assert out["status"] == "available" and out["judged"] is False
    assert out["units"] == {"depth": "m", "cf": "cP.rm3/day/bar"}
    c = _by_cell(out["wells"][0])
    top = c[(1, 1, 1)]
    assert top["cf"] == 4.0 and top["connection_depth"] == 1001.0          # SI / OPM's factor: the deck's units
    assert (top["active"], top["cell_depth"], top["eqlnum"]) == (True, 1000.0, 1)
    assert (top["swat"], top["sgas"]) == (0.1, 0.6) and top["in_schedule"] is True
    assert top["above_goc_by"] == 20.0 and top["below_owc_by"] == -50.0 and top["flags"] == ["above_goc"]
    deep = c[(1, 1, 2)]
    assert deep["below_owc_by"] == 50.0 and deep["flags"] == ["below_owc"] and deep["swat"] == 0.9
    assert out["flags"] == {"above_goc": 1, "below_owc": 1}


def test_a_connection_inside_the_contacts_is_flagged_nothing():
    contacts = [{"eqlnum": 1, "owc_depth": 1200.0, "goc_depth": None}]
    out = IV.completion_checks(_state(), _conns([_well("P1", [_conn(2, 1, 2)])]), contacts)
    c = _by_cell(out["wells"][0])[(2, 1, 2)]
    assert c["flags"] == [] and c["above_goc_by"] is None and c["below_owc_by"] == -100.0
    assert out["flags"] == {}


def test_a_cell_two_compdat_records_connect_and_one_opm_dropped():
    """OPM's Schedule keeps one connection for a cell connected twice (the later record's), and drops one in an
    inactive cell: the raw records show both."""
    wells = [_well("P1", [_conn(1, 1, 2, cf=7.5)])]
    recs = [_rec("P1", 1, 1, 2, cf=0.0), _rec("P1", 1, 1, 2, cf=3.75), _rec("P1", 2, 1, 1),
            _rec("P2", 1, 1, 1), _rec("P1", 1, 1, 1, step=1)]                  # another well, another step
    out = IV.completion_checks(_state(), _conns(wells, recs), CONTACTS)
    w = out["wells"][0]
    assert w["repeated_cells"] == [{"i": 1, "j": 1, "k": 2, "records": [{"record": 1, "cf_typed": 0.0},
                                                                         {"record": 2, "cf_typed": 3.75}]}]
    c = _by_cell(w)
    assert c[(1, 1, 2)]["flags"] == ["below_owc", "connected_twice"] and c[(1, 1, 2)]["cf"] == 15.0
    gone = c[(2, 1, 1)]
    assert gone["in_schedule"] is False and gone["active"] is False and gone["cf"] is None
    assert gone["flags"] == ["inactive_cell", "not_in_schedule"]
    assert set(c) == {(1, 1, 2), (2, 1, 1)}


def test_a_well_whose_only_connection_opm_dropped():
    """No connection in the Schedule at any step: its first COMPDAT step is read instead."""
    w = _well("P1", [])
    out = IV.completion_checks(_state(), _conns([w], [_rec("P1", 2, 1, 1, step=2)]), CONTACTS)
    row = out["wells"][0]
    assert row["connections_step"] is None and row["compdat_step"] == 2 and "no connection" in row["note"]
    assert _by_cell(row)[(2, 1, 1)]["flags"] == ["inactive_cell", "not_in_schedule"]


def test_a_factor_of_zero_or_none_and_a_cell_outside_the_grid():
    wells = [_well("P1", [_conn(1, 1, 1, cf=0.0), _conn(1, 1, 2, cf=None), _conn(3, 1, 1)])]
    c = _by_cell(IV.completion_checks(_state(), _conns(wells), [])["wells"][0])
    assert c[(1, 1, 1)]["flags"] == ["zero_factor"] and c[(1, 1, 2)]["flags"] == ["factor_not_given"]
    assert c[(3, 1, 1)]["flags"] == ["outside_grid"] and c[(3, 1, 1)]["active"] is None
    assert c[(1, 1, 1)]["owc_depth"] is None and c[(1, 1, 1)]["below_owc_by"] is None      # no contacts stored


def test_a_well_defined_later_and_a_pattern_record():
    w = _well("LATE", [_conn(1, 1, 1)], defined=1, step=2)
    out = IV.completion_checks(_state(), _conns([w], [_rec("LATE", 1, 1, 1, step=2), _rec("P*", 1, 1, 2, step=2)]),
                               CONTACTS)
    row = out["wells"][0]
    assert (row["defined_step"], row["connections_step"], row["compdat_step"]) == (1, 2, 2)
    assert row["not_evaluated_records"] == [{"well": "P*", "step": 2,
                                             "reason": "names wells by a pattern or a well list: not expanded"}]


def test_not_available_without_the_connections_or_the_grid():
    assert IV.completion_checks(_state(), {"status": "not_available", "reason": "x"}, [])["reason"] == "x"
    s = _state()
    s["dims"] = None
    assert IV.completion_checks(s, _conns([]), [])["status"] == "not_available"


def test_without_opm_io_the_block_says_why(monkeypatch):
    real = builtins.__import__

    def no_opm(name, *a, **k):
        if name == "opm.io" or name.startswith("opm"):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_opm)
    r = IV.deck_connections(SPE1)
    assert r["status"] == "not_available" and "opm.io" in r["reason"]


# ---- opm.io reading a deck

def _synthetic(tmp_path: Path, actnum: bool = False) -> Path:
    """SPE1 with PROD's bottom cell connected twice (typed factors 0 and 7.5) and its middle cell too; a well defined
    a step later, and one defined before its COMPDAT; and, with actnum, PROD's middle cell inactive."""
    t = SPE1.read_text()
    t = re.sub(r"\nCOMPDAT\n.*?\n/\n", "\nCOMPDAT\n 'PROD' 10 10 3 3 'OPEN' 1* 1* 0.5 /\n"
               " 'PROD' 10 10 3 3 'OPEN' 1* 7.5 0.5 /\n 'PROD' 10 10 2 2 'OPEN' 1* 0 0.5 /\n"
               " 'INJ' 1 1 1 1 'OPEN' 1* 1* 0.5 /\n/\n", t, count=1, flags=re.S)
    i = t.index("\nTSTEP\n")
    t = t[:i] + ("\nTSTEP\n 31 /\nWELSPECS\n 'LATE' 'G1' 3 3 1* 'OIL' /\n 'NOCOMP' 'G1' 2 2 1* 'OIL' /\n/\n"
                 "COMPDAT\n 'LATE' 3 3 1 3 'OPEN' 1* 1* 0.5 /\n/\nTSTEP\n 31 /\n"
                 "COMPDAT\n 'NOCOMP' 2* 1 1 'OPEN' 1* 1* 0.5 /\n/\n") + t[i:]
    if actnum:
        act = ["1"] * 300
        act[9 + 10 * 9 + 100 * 1] = "0"
        i = t.index("\nPORO")
        t = t[:i] + "\nACTNUM\n" + " ".join(act) + " /\n" + t[i:]
    deck = tmp_path / "SYN.DATA"
    deck.write_text(t)
    return deck


def test_opm_io_gives_each_well_s_first_connections_and_the_raw_records(tmp_path):
    pytest.importorskip("opm.io")
    r = IV.deck_connections(_synthetic(tmp_path))
    assert r["status"] == "available" and r["unit_system"] == "Field", r
    w = {x["name"]: x for x in r["wells"]}
    assert set(w) == {"PROD", "INJ", "LATE", "NOCOMP"}
    assert [(c["i"], c["j"], c["k"]) for c in w["PROD"]["connections"]] == [(10, 10, 2), (10, 10, 3)]  # one per cell
    assert (w["LATE"]["defined_step"], w["LATE"]["connections_step"]) == (1, 1)
    assert (w["NOCOMP"]["defined_step"], w["NOCOMP"]["connections_step"]) == (1, 2)
    assert w["NOCOMP"]["connections_date"] == "2015-03-04"
    nocomp = [x for x in r["compdat"] if x["well"] == "NOCOMP"]
    assert nocomp == [{"step": 2, "well": "NOCOMP", "i": 2, "j": 2, "k1": 1, "k2": 1, "cf": 0.0}]  # I, J defaulted
    prod = [x["cf"] for x in r["compdat"] if x["well"] == "PROD" and x["k1"] == 3]
    assert prod == [0.0, 7.5]


def test_a_garbled_deck_is_not_available(tmp_path):
    pytest.importorskip("opm.io")
    bad = tmp_path / "BAD.DATA"
    bad.write_text("RUNSPEC\nDIMENS\n 1 1 /\n")
    r = IV.deck_connections(bad)
    assert r["status"] == "not_available" and "opm.io couldn't read" in r["reason"]


@pytest.mark.skipif(not shutil.which("flow"), reason="needs OPM Flow")
def test_the_synthetic_deck_initialized_by_flow(tmp_path, monkeypatch):
    """OPM drops PROD's connection in its inactive middle cell, and keeps one connection for the bottom cell: the
    raw records give both. OPM's factors, in the deck's FIELD units: the typed 7.5 comes back as 7.5."""
    pytest.importorskip("opm.io")
    monkeypatch.undo()                                                    # OPM's own factors
    deck = _synthetic(tmp_path, actnum=True)
    IV._run(deck, tmp_path / "init", "flow", 600)
    s = IV.initial_state(tmp_path / "init")
    assert s["dims"] == [10, 10, 3]
    out = IV.completion_checks(s, IV.deck_connections(deck), [{"eqlnum": 1, "owc_depth": 8450.0, "goc_depth": 8300.0}])
    assert out["units"] == {"depth": "ft", "cf": "cP.rb/day/psi"}
    prod = _by_cell(next(w for w in out["wells"] if w["well"] == "PROD"))
    assert prod[(10, 10, 3)]["cf"] == pytest.approx(7.5) and prod[(10, 10, 3)]["cell_depth"] == pytest.approx(8400.0)
    assert prod[(10, 10, 3)]["flags"] == ["connected_twice"]
    assert prod[(10, 10, 2)]["flags"] == ["inactive_cell", "not_in_schedule"]
    assert out["flags"] == {"connected_twice": 1, "inactive_cell": 1, "not_in_schedule": 1}


# ---- the dataset

def _dataset(cfg, block):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
    _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id)
    view = cfg.file_store / "init_views" / f"SYNTH_DECK_deck{deck_id}" / "init_view.json"
    data = json.loads(view.read_text())
    if block is not None:
        data["completions"] = block
    view.write_text(json.dumps(data, indent=1))
    return read_workspace_init_qc_data(cfg, deck_id)


def test_the_dataset_passes_it_through(cfg):
    block = json.loads(json.dumps(IV.completion_checks(_state(), _conns([_well("P1", [_conn(1, 1, 1)])]),
                                                       CONTACTS)))
    ds = _dataset(cfg, block)
    assert ds["completions"] == block and "completions" not in ds["init_view"]
    assert "completion_checks_not_evaluated" not in ds["scope_gaps"]


def test_a_view_made_before_642_says_so(cfg):
    ds = _dataset(cfg, None)
    assert ds["completions"]["status"] == "not_available" and "#642" in ds["completions"]["reason"]
    assert "completion_checks_not_evaluated" in ds["scope_gaps"]


def test_not_available_is_a_scope_gap(cfg):
    ds = _dataset(cfg, {"status": "not_available", "reason": "no opm.io"})
    assert "completion_checks_not_evaluated" in ds["scope_gaps"]


def test_the_contract_declares_it():
    assert "completions" in contract.COMMANDS["deck qc-data"]["json"]
