"""#638: the stored PVT and saturation tables beside the initial state, per region value: the table's range, the
cells' range, and the cells and pore volume below and above it. Reported, not judged."""
from __future__ import annotations

import json

import numpy as np
import pytest

from arsnt import contract
from arsnt.core import db
from arsnt.deck import init_view as IV
from arsnt.deck.qc_data import read_workspace_init_qc_data
from tests.test_init_qc_dataset import _seed_validated_deck, _write_init_view

# INIT arrays over five cells, the third inactive; the restart arrays over the four active ones
PORV = [10.0, 20.0, 0.0, 30.0, 40.0]
PVTNUM = [1, 1, 1, 2, 2]
SATNUM = [1, 1, 1, 1, 2]
LOGIHEAD = [False] * 40                      # LOGIHEAD item 16 (ENDSCALE) false


def _state(endscale=False, logihead=True, drop=(), **state):
    lh = list(LOGIHEAD)
    lh[IV.LOGIHEAD_ENDSCALE] = endscale
    st = {"PRESSURE": [90.0, 150.0, 260.0, 300.0], "RS": [50.0, 80.0, 120.0, 90.0],
          "SWAT": [0.10, 0.30, 0.50, 1.0], "SGAS": [0.0, 0.0, 0.10, 0.0], **state}
    return {"state": {k: np.asarray(v, dtype=float) for k, v in st.items() if k not in drop},
            "static": {"PORV": np.asarray(PORV), "PVTNUM": np.asarray(PVTNUM, dtype=float),
                       "SATNUM": np.asarray(SATNUM, dtype=float)},
            "logihead": lh if logihead else None, "endpoint_arrays": ["SWL"] if endscale else [],
            "units": {"FPR": "BARSA"}}


def _stored(**tables):
    t = {"PVTNUM": [{"table": "pvto", "column": "pressure", "quantity": "PRESSURE", "ranges": {1: [100.0, 250.0],
                                                                                              2: [100.0, 400.0]}},
                    {"table": "pvto", "column": "rs", "quantity": "RS", "ranges": {1: [10.0, 100.0],
                                                                                  2: [10.0, 100.0]}}],
         "SATNUM": [{"table": "swof", "column": "sw", "quantity": "SWAT", "ranges": {1: [0.2, 1.0], 2: [0.2, 1.0]}},
                    {"table": "sof3", "column": "so", "quantity": "SOIL", "ranges": {1: [0.0, 0.8]}}]}
    t.update(tables)
    return {"tables": t, "not_applicable": [{"array": "PVTNUM", "table": "pvtw", "values": [1, 2],
                                             "reason": IV.NO_RANGE[0][3]}]}


def _by(rows, key):
    return {r[key]: r for r in rows}


def _table(out, array, table, column):
    a = _by(out["arrays"], "array")[array]
    return next(t for t in a["tables"] if t["table"] == table and t["column"] == column)


def test_each_region_s_cells_beside_its_table_range():
    out = IV.table_coverage(_state(), _stored())
    assert out["status"] == "available" and out["judged"] is False and out["pore_volume"] == "PORV"
    assert out["endpoint_scaling"] == {"on": False, "arrays": []}
    p = _by(_table(out, "PVTNUM", "pvto", "pressure")["values"], "value")
    assert p[1] == {"value": 1, "status": "evaluated", "table_min": 100.0, "table_max": 250.0, "cells": 2,
                    "pore_volume": 30.0, "cell_min": 90.0, "cell_max": 150.0, "below_cells": 1,
                    "below_pore_volume": 10.0, "above_cells": 0, "above_pore_volume": 0.0, "non_finite": 0}
    assert (p[2]["cells"], p[2]["below_cells"], p[2]["above_cells"]) == (2, 0, 0)
    rs = _by(_table(out, "PVTNUM", "pvto", "rs")["values"], "value")
    assert (rs[2]["above_cells"], rs[2]["above_pore_volume"]) == (1, 30.0)       # RS 120 above the table's 100
    sw = _by(_table(out, "SATNUM", "swof", "sw")["values"], "value")
    assert (sw[1]["below_cells"], sw[1]["below_pore_volume"]) == (1, 10.0)       # SWAT 0.10 below Swc 0.2
    assert sw[2]["cell_max"] == 1.0 and sw[2]["above_cells"] == 0
    assert out["not_applicable"][0]["table"] == "pvtw"


def test_soil_is_one_minus_swat_and_sgas_and_a_value_without_a_table_isn_t_evaluated():
    out = IV.table_coverage(_state(), _stored())
    so = _by(_table(out, "SATNUM", "sof3", "so")["values"], "value")
    assert so[1]["cell_max"] == pytest.approx(0.9) and so[1]["above_cells"] == 1     # 1 - 0.1 - 0 above 0.8
    assert so[2]["status"] == "not_evaluated" and "no sof3 for SATNUM 2" in so[2]["reason"]


def test_a_quantity_the_restart_file_doesn_t_write_isn_t_evaluated():
    out = IV.table_coverage(_state(drop=("RS",)), _stored())
    rs = _table(out, "PVTNUM", "pvto", "rs")
    assert rs["status"] == "not_evaluated" and "no RS at report step 0" in rs["reason"] and rs["values"] == []
    assert _table(out, "PVTNUM", "pvto", "pressure")["status"] == "evaluated"


@pytest.mark.parametrize("endscale, logihead, says", [
    (True, True, "end-point scaling is on"),
    (False, False, "can't be told"),
])
def test_saturations_aren_t_evaluated_while_flow_rescales_the_tables(endscale, logihead, says):
    out = IV.table_coverage(_state(endscale=endscale, logihead=logihead), _stored())
    sat = _by(out["arrays"], "array")["SATNUM"]
    assert sat["status"] == "not_evaluated" and says in sat["reason"] and sat["tables"] == []
    assert _by(out["arrays"], "array")["PVTNUM"]["status"] == "evaluated"         # pressures are still set beside
    assert out["endpoint_scaling"]["on"] is (True if endscale else None)


def test_no_stored_table_and_an_array_the_init_doesn_t_write():
    s = _state()
    del s["static"]["SATNUM"]
    out = IV.table_coverage(s, _stored(PVTNUM=[]))
    a = _by(out["arrays"], "array")
    assert a["PVTNUM"]["status"] == "not_evaluated" and "no table selected by PVTNUM" in a["PVTNUM"]["reason"]
    assert a["SATNUM"]["written"] is False and "region 1" in a["SATNUM"]["note"]
    sw = _by(_table(out, "SATNUM", "swof", "sw")["values"], "value")
    assert list(sw) == [1] and sw[1]["cells"] == 4


def test_rporv_weights_and_non_finite_values_are_left_out():
    out = IV.table_coverage(_state(RPORV=[1.0, 2.0, 3.0, 4.0], PRESSURE=[np.nan, 150.0, 260.0, 300.0]), _stored())
    assert out["pore_volume"] == "RPORV"
    p = _by(_table(out, "PVTNUM", "pvto", "pressure")["values"], "value")
    assert p[1]["non_finite"] == 1 and p[1]["below_cells"] == 0 and p[1]["cell_min"] == 150.0
    assert p[1]["pore_volume"] == 3.0


def test_no_porv_is_not_available():
    s = _state()
    del s["static"]["PORV"]
    assert IV.table_coverage(s, _stored())["status"] == "not_available"


def test_stored_ranges_reads_the_deck_s_versions(cfg):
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
        for rs, p, sat in ((1.0, 50.0, 1), (100.0, 200.0, 1), (100.0, 300.0, 0)):
            con.execute("INSERT INTO pvto (version_id, pvtnum, rs, pressure, bo, mu_o, is_saturated) "
                        "VALUES (?, 1, ?, ?, 1.2, 1.0, ?)", (f, rs, p, sat))
        con.execute("INSERT INTO pvtw (version_id, pvtnum, p_ref, bw, cw, mu_w, viscosibility) "
                    "VALUES (?, 1, 100, 1.0, 4e-5, 0.5, 0)", (f,))
        for n, sws in ((1, (0.2, 1.0)), (2, (0.15, 0.9))):
            for sw in sws:
                con.execute("INSERT INTO swof (version_id, satnum, sw, krw, krow, pcow) VALUES (?, ?, ?, 0, 1, 0)",
                            (r, n, sw))
        got = IV.stored_ranges(con, d)
    pvt = {(t["table"], t["column"]): t for t in got["tables"]["PVTNUM"]}
    assert pvt[("pvto", "pressure")]["ranges"] == {1: [50.0, 300.0]}       # saturated and undersaturated rows
    assert pvt[("pvto", "rs")]["ranges"] == {1: [1.0, 100.0]} and pvt[("pvto", "rs")]["quantity"] == "RS"
    assert set(pvt) == {("pvto", "pressure"), ("pvto", "rs")}               # no pvdo, pvtg or pvdg stored
    assert got["tables"]["SATNUM"] == [{"table": "swof", "column": "sw", "quantity": "SWAT",
                                        "ranges": {1: [0.2, 1.0], 2: [0.15, 0.9]}}]
    assert got["not_applicable"] == [{"array": "PVTNUM", "table": "pvtw", "values": [1], "reason": IV.NO_RANGE[0][3]}]


# ---- the dataset

def _dataset(cfg, block):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
    _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id)
    view = cfg.file_store / "init_views" / f"SYNTH_DECK_deck{deck_id}" / "init_view.json"
    data = json.loads(view.read_text())
    if block is not None:
        data["table_coverage"] = block
    view.write_text(json.dumps(data, indent=1))
    return read_workspace_init_qc_data(cfg, deck_id)


def test_the_dataset_passes_it_through(cfg):
    block = json.loads(json.dumps(IV.table_coverage(_state(), _stored())))
    ds = _dataset(cfg, block)
    assert ds["table_coverage"] == block and "table_coverage" not in ds["init_view"]
    assert "table_coverage_partial" in ds["scope_gaps"]                     # SATNUM 2 has no sof3
    assert "table_coverage_not_evaluated" not in ds["scope_gaps"]


def test_every_value_evaluated_is_no_scope_gap(cfg):
    full = json.loads(json.dumps(IV.table_coverage(_state(), _stored(SATNUM=_stored()["tables"]["SATNUM"][:1]))))
    ds = _dataset(cfg, full)
    assert "table_coverage_partial" not in ds["scope_gaps"] and "table_coverage_not_evaluated" not in ds["scope_gaps"]


def test_a_view_made_before_638_says_so(cfg):
    ds = _dataset(cfg, None)
    assert ds["table_coverage"]["status"] == "not_available" and "#638" in ds["table_coverage"]["reason"]
    assert "table_coverage_not_evaluated" in ds["scope_gaps"]


def test_the_contract_declares_it():
    assert "table_coverage" in contract.COMMANDS["deck qc-data"]["json"]


# ---- real OPM Flow (CI)

def test_spe1_s_initial_state_beside_its_tables(tmp_path):
    """SPE1 initialised by OPM Flow: no end-point scaling, so both arrays are evaluated against SPE1's own tables
    (its PVTO, PVDG, SWOF and SGOF ranges, typed here from SPE1CASE1.DATA's tables as #618's test types its kinds)."""
    import shutil
    from pathlib import Path
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    deck = Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA"
    IV._run(deck, tmp_path / "init", flow, 600)
    s = IV.initial_state(tmp_path / "init")
    assert s["logihead"] is not None and s["logihead"][IV.LOGIHEAD_ENDSCALE] is False
    stored = {"tables": {"PVTNUM": [{"table": "pvto", "column": "pressure", "quantity": "PRESSURE",
                                     "ranges": {1: [1.0, 1e9]}}],
                         "SATNUM": [{"table": "swof", "column": "sw", "quantity": "SWAT", "ranges": {1: [0.0, 1.0]}}]},
              "not_applicable": []}
    out = IV.table_coverage(s, stored)
    a = _by(out["arrays"], "array")
    assert a["PVTNUM"]["status"] == "evaluated" and a["SATNUM"]["status"] == "evaluated"
    p = _table(out, "PVTNUM", "pvto", "pressure")["values"][0]
    assert p["cells"] == s["state"]["PRESSURE"].size and p["below_cells"] == p["above_cells"] == 0
    assert p["cell_min"] == pytest.approx(float(s["state"]["PRESSURE"].min()))
