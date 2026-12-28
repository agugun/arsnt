"""#618: each SATNUM, PVTNUM, EQLNUM and ROCKNUM value the active cells hold names a table the deck's stored models
have. A value with cells but a missing table fails; a table no cell uses is reported only."""
from __future__ import annotations

import json

import numpy as np
import pytest

from arsnt import contract
from arsnt.core import db
from arsnt.deck import init_view as IV
from arsnt.deck.qc_data import read_workspace_init_qc_data
from tests.test_init_qc_dataset import _seed_validated_deck, _write_init_view

# INIT arrays over five cells, the third inactive
PORV = [10.0, 20.0, 0.0, 30.0, 40.0]
SATNUM = [1, 2, 2, 3, 3]
PVTNUM = [1, 1, 1, 1, 1]
EQLNUM = [1, 1, 1, 1, 1]


def _state(**drop):
    sta = {k: np.asarray(v, dtype=float) for k, v in
           {"PORV": PORV, "SATNUM": SATNUM, "PVTNUM": PVTNUM, "EQLNUM": EQLNUM}.items() if k not in drop}
    return {"state": {"PRESSURE": np.full(4, 100.0)}, "static": sta}


STORED = {"rock_selector": "PVTNUM", "tables": {
    "SATNUM": {"swof": [1, 2], "sgof": [1, 2]},                      # SATNUM 3 has cells, no tables: fails
    "PVTNUM": {"pvdo": [1, 2], "pvtw": [1], "density": [1, 2], "rock": [1]},   # PVT table 2: no cell uses it
    "EQLNUM": {"contacts": [1], "rsvd": [1]},
    "ROCKNUM": {}}}


def _by(arrays):
    return {a["array"]: a for a in arrays}


def test_a_value_with_cells_but_no_table_fails_and_an_unused_table_is_reported():
    out = IV.region_references(_state(), STORED)
    assert out["status"] == "available" and out["pore_volume"] == "PORV"
    a = _by(out["arrays"])
    assert "ROCKNUM" not in a                                          # rock is selected by PVTNUM here
    sat = a["SATNUM"]
    assert sat["status"] == "fail" and sat["written"] is True
    assert [(v["value"], v["cells"], v["pore_volume"], v["status"]) for v in sat["values"]] == [
        (1, 1, 10.0, "pass"), (2, 1, 20.0, "pass"), (3, 2, 70.0, "fail")]   # the inactive cell isn't counted
    assert sat["values"][2]["missing"] == ["sgof", "swof"]
    assert sat["values"][2]["tables"] == {"sgof": False, "swof": False}
    pvt = a["PVTNUM"]
    assert pvt["status"] == "pass"
    assert pvt["unused"] == [{"table": "density", "value": 2}, {"table": "pvdo", "value": 2}]
    assert "status" not in pvt["unused"][0]                            # reported, not judged
    assert a["EQLNUM"]["status"] == "pass"


def test_a_number_missing_one_kind_fails_for_that_kind():
    stored = json.loads(json.dumps(STORED))
    stored["tables"]["PVTNUM"]["pvtw"] = [2]                           # water PVT only for a number no cell uses
    pvt = _by(IV.region_references(_state(), stored)["arrays"])["PVTNUM"]
    assert pvt["status"] == "fail" and pvt["values"][0]["missing"] == ["pvtw"]
    assert {"table": "pvtw", "value": 2} in pvt["unused"]


def test_an_array_the_init_doesn_t_write_is_region_1():
    pvt = _by(IV.region_references(_state(PVTNUM=1), STORED)["arrays"])["PVTNUM"]
    assert pvt["written"] is False and "region 1" in pvt["note"]
    assert [(v["value"], v["cells"]) for v in pvt["values"]] == [(1, 4)]


def test_rocknum_is_checked_when_rock_is_selected_by_it():
    stored = json.loads(json.dumps(STORED))
    stored["rock_selector"] = "ROCKNUM"
    stored["tables"]["PVTNUM"].pop("rock")
    stored["tables"]["ROCKNUM"] = {"rock": [1, 2]}
    s = _state()
    s["static"]["ROCKNUM"] = np.asarray([1, 1, 1, 3, 3], dtype=float)
    rock = _by(IV.region_references(s, stored)["arrays"])["ROCKNUM"]
    assert [(v["value"], v["status"]) for v in rock["values"]] == [(1, "pass"), (3, "fail")]
    assert rock["unused"] == [{"table": "rock", "value": 2}]


def test_no_stored_tables_is_not_evaluated():
    stored = {"rock_selector": None, "tables": {"SATNUM": {}, "PVTNUM": {}, "EQLNUM": {}, "ROCKNUM": {}}}
    a = _by(IV.region_references(_state(), stored)["arrays"])
    assert set(a) == {"SATNUM", "PVTNUM", "EQLNUM"}
    assert all(x["status"] == "not_evaluated" and "no table" in x["reason"] for x in a.values())


def test_rporv_weights_when_flow_writes_it():
    s = _state()
    s["state"]["RPORV"] = np.asarray([11.0, 21.0, 31.0, 41.0])
    out = IV.region_references(s, STORED)
    assert out["pore_volume"] == "RPORV" and _by(out["arrays"])["SATNUM"]["values"][2]["pore_volume"] == 72.0


def test_stored_tables_reads_the_deck_s_versions(cfg):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
        d = dict(con.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone())
        f = con.execute("INSERT INTO fluid_model_versions (fluid_model_id, version, status, unit_system, model_type, "
                        "phases) SELECT fluid_model_id, 2, 'draft', unit_system, model_type, phases "
                        "FROM fluid_model_versions WHERE id = ?", (d["fluid_version_id"],)).lastrowid
        r = con.execute("INSERT INTO res_model_versions (res_model_id, version, status, unit_system, geo_version_id) "
                        "SELECT res_model_id, 2, 'draft', unit_system, geo_version_id FROM res_model_versions "
                        "WHERE id = ?", (d["res_version_id"],)).lastrowid
        d = {**d, "fluid_version_id": f, "res_version_id": r}         # draft versions, so their tables can be filled
        for n in (1, 2):
            con.execute("INSERT INTO pvtw (version_id, pvtnum, p_ref, bw, cw, mu_w, viscosibility) "
                        "VALUES (?, ?, 100, 1.0, 4e-5, 0.5, 0)", (f, n))
            con.execute("INSERT INTO swof (version_id, satnum, sw, krw, krow, pcow) VALUES (?, ?, 0.2, 0, 1, 0)",
                        (r, n))
        con.execute("INSERT INTO rsvd (version_id, eqlnum, depth, rs) VALUES (?, 1, 1000, 100)", (f,))
        con.execute("INSERT INTO contacts (version_id, eqlnum, datum_depth, datum_pressure) VALUES (?, 1, 1000, 100)",
                    (r,))
        con.execute("INSERT INTO rock (version_id, region, p_ref, cr) VALUES (?, 1, 100, 4e-5)", (r,))
        got = IV.stored_tables(con, d)
    assert got["rock_selector"] == "PVTNUM"
    assert got["tables"] == {"SATNUM": {"swof": [1, 2]}, "PVTNUM": {"pvtw": [1, 2], "rock": [1]},
                             "EQLNUM": {"contacts": [1], "rsvd": [1]}, "ROCKNUM": {}}


# ---- the dataset

def _dataset(cfg, block):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
    _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id)
    view = cfg.file_store / "init_views" / f"SYNTH_DECK_deck{deck_id}" / "init_view.json"
    data = json.loads(view.read_text())
    if block is not None:
        data["region_references"] = block
    view.write_text(json.dumps(data, indent=1))
    return read_workspace_init_qc_data(cfg, deck_id)


def test_the_dataset_passes_them_through_with_a_check_per_array(cfg):
    block = json.loads(json.dumps(IV.region_references(_state(), STORED)))
    ds = _dataset(cfg, block)
    assert ds["region_references"] == block and "region_references" not in ds["init_view"]
    checks = {c["check"]: c for c in ds["deck_checks"]["checks"] if c["area"] == "regions"}
    assert checks["satnum_tables"]["status"] == "fail" and "SATNUM 3 (2 cells): no sgof, swof" in checks[
        "satnum_tables"]["detail"]
    assert checks["pvtnum_tables"]["status"] == "pass" and "2 stored table(s) no cell uses" in checks[
        "pvtnum_tables"]["detail"]
    assert checks["eqlnum_tables"]["status"] == "pass"
    assert "deck_consistency_check_failures" in ds["scope_gaps"]
    assert "region_references_not_evaluated" not in ds["scope_gaps"]


def test_a_view_made_before_618_says_so(cfg):
    ds = _dataset(cfg, None)
    assert ds["region_references"]["status"] == "not_available" and "#618" in ds["region_references"]["reason"]
    assert "region_references_not_evaluated" in ds["scope_gaps"]
    assert not [c for c in ds["deck_checks"]["checks"] if c["area"] == "regions"]


def test_the_contract_declares_it():
    assert "region_references" in contract.COMMANDS["deck qc-data"]["json"]


# ---- real OPM Flow (CI)

def test_spe1_s_regions_name_its_tables(tmp_path):
    """SPE1 initialised by OPM Flow: its INIT's region arrays, beside SPE1's own one table of each kind."""
    import shutil
    from pathlib import Path
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    deck = Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA"
    IV._run(deck, tmp_path / "init", flow, 600)
    s = IV.initial_state(tmp_path / "init")
    stored = {"rock_selector": "PVTNUM", "tables": {                   # SPE1's SWOF, SGOF, PVTO, PVDG, PVTW,
        "SATNUM": {"swof": [1], "sgof": [1]},                          # DENSITY, ROCK and EQUIL, one each
        "PVTNUM": {"pvto": [1], "pvdg": [1], "pvtw": [1], "density": [1], "rock": [1]},
        "EQLNUM": {"contacts": [1]}, "ROCKNUM": {}}}
    out = IV.region_references(s, stored)
    assert out["status"] == "available"
    a = _by(out["arrays"])
    assert all(x["status"] == "pass" and x["unused"] == [] for x in a.values())
    assert sum(v["cells"] for v in a["SATNUM"]["values"]) == s["state"]["PRESSURE"].size
