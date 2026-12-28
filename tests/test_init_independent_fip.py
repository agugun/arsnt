"""#608: fluid in place summed from the initialized cells with Flow's FVFs and pore volume, beside Flow's own.

A synthetic initial state of four active cells in two FIPNUM regions, with hand-worked sums; then the dataset
(`arsnt deck qc-data`) passes the init view's block through and names what wasn't evaluated in `scope_gaps`.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from arsnt import contract
from arsnt.core import db
from arsnt.deck import init_view as IV
from arsnt.deck.qc_data import read_workspace_init_qc_data
from tests.test_init_qc_dataset import _seed_validated_deck, _write_init_view

# four cells: pore volume at pressure, saturations, Flow's FVFs, Rs and Rv, two regions
CELLS = {
    "PRESSURE": [250.0, 251.0, 260.0, 261.0],
    "RPORV": [100.0, 200.0, 300.0, 400.0],
    "SWAT": [0.2, 0.3, 1.0, 0.25],
    "SGAS": [0.1, 0.0, 0.0, 0.05],
    "BO": [1.25, 1.25, 1.5, 1.2],
    "BG": [0.005, 0.005, 0.004, 0.004],
    "BW": [1.0, 1.0, 1.02, 1.01],
    "RS": [100.0, 100.0, 80.0, 90.0],
    "RV": [1e-4, 1e-4, 2e-4, 2e-4],
}
FIPNUM = [1, 1, 2, 2]


def _state(drop=(), **flow):
    st = {k: np.asarray(v, dtype=float) for k, v in CELLS.items() if k not in drop}
    return {"state": st, "static": {"FIPNUM": np.asarray(FIPNUM, dtype=float)},
            "split": {"field": flow.get("field", {}), "regions": flow.get("regions", {}),
                      "units": {k: "SM3" for k in ("FOIP", "FGIP", "FWIP", *IV.SPLIT_FIELD)}}}


def _hand():
    """The sums worked out cell by cell, as the issue's D1 writes them."""
    c = {k: np.asarray(v, dtype=float) for k, v in CELLS.items()}
    so = 1 - c["SWAT"] - c["SGAS"]
    pv = c["RPORV"]
    each = {
        "oil_liquid": pv * so / c["BO"],
        "oil_vaporized": pv * c["SGAS"] * c["RV"] / c["BG"],
        "gas_free": pv * c["SGAS"] / c["BG"],
        "gas_dissolved": pv * so * c["RS"] / c["BO"],
        "water": pv * c["SWAT"] / c["BW"],
    }
    each["oil_total"] = each["oil_liquid"] + each["oil_vaporized"]
    each["gas_total"] = each["gas_free"] + each["gas_dissolved"]
    reg = np.asarray(FIPNUM)
    return ({k: float(v.sum()) for k, v in each.items()},
            {r: {k: float(v[reg == r].sum()) for k, v in each.items()} for r in (1, 2)})


def _by(rows):
    return {r["component"]: r for r in rows}


def test_the_sums_are_the_cells_with_flow_s_fvfs_and_pore_volume():
    field, regions = _hand()
    # oil in cell 1 by hand: 100 * (1 - 0.2 - 0.1) / 1.25 = 56
    assert field["oil_liquid"] == pytest.approx(56 + 200 * 0.7 / 1.25 + 0 + 400 * 0.7 / 1.2)
    out = IV.independent_fip(_state())
    assert out["status"] == "available" and out["cells"] == 4 and out["basis"]["judged"] is False
    assert "not evaluated" in out["basis"]["pvt_evaluation"]
    f = _by(out["field"])
    assert list(f) == ["oil_liquid", "oil_vaporized", "oil_total", "gas_free", "gas_dissolved", "gas_total", "water"]
    for name, want in field.items():
        assert f[name]["status"] == "evaluated" and f[name]["core"] == pytest.approx(want)
        assert f[name]["flow"] is None and f[name]["abs_delta"] is None       # Flow gave no vector here
    assert [r["region"] for r in out["regions"]] == [1, 2]
    for r in out["regions"]:
        for row in r["components"]:
            assert row["core"] == pytest.approx(regions[r["region"]][row["component"]])
            assert row["flow_vector"].endswith(f":{r['region']}")


def test_beside_flow_s_the_difference_is_given_and_never_judged():
    field, _ = _hand()
    flow = {"FOIPL": field["oil_liquid"] * 1.01, "FGIP": field["gas_total"], "FWIP": 0.0,
            "FOIP": field["oil_total"] - 3.0}
    out = IV.independent_fip(_state(field=flow, regions={1: {"ROIPL": 10.0}}))
    f = _by(out["field"])
    oil = f["oil_liquid"]
    assert oil["flow"] == flow["FOIPL"] and oil["unit"] == "SM3"
    assert oil["abs_delta"] == pytest.approx(field["oil_liquid"] - flow["FOIPL"])
    assert oil["rel_delta"] == pytest.approx(-0.01 / 1.01)
    assert f["gas_total"]["abs_delta"] == pytest.approx(0) and f["oil_total"]["abs_delta"] == pytest.approx(3.0)
    water = f["water"]
    assert water["flow_zero"] is True and water["rel_delta"] is None and water["abs_delta"] == pytest.approx(
        field["water"])                                                        # Flow's 0: said, not divided by
    assert not any(k in row for row in out["field"] for k in ("pass", "verdict", "tolerance"))
    r1 = _by(out["regions"][0]["components"])
    assert r1["oil_liquid"]["flow"] == 10.0 and r1["oil_liquid"]["flow_vector"] == "ROIPL:1"


def test_what_isn_t_written_isn_t_evaluated():
    out = IV.independent_fip(_state(drop=("RV",)))
    f = _by(out["field"])
    assert f["oil_vaporized"]["status"] == "not_evaluated" and f["oil_vaporized"]["missing"] == ["RV"]
    field, _ = _hand()
    assert f["oil_total"]["core"] == pytest.approx(field["oil_liquid"])       # without RV, the liquid oil
    out = IV.independent_fip(_state(drop=("BW",)))
    assert _by(out["field"])["water"]["status"] == "not_evaluated"
    assert _by(out["field"])["water"]["reason"] == "not written: BW"
    out = IV.independent_fip(_state(drop=("RPORV",)))
    assert out["status"] == "not_available" and "RPORV" in out["reason"]


def test_flow_s_reciprocals_are_used_where_written():
    """OPM 2026.10 writes 1OVERBO for RPTRST 'BO'; later versions BO as well. Where both are, 1OVERBO is used."""
    field, _ = _hand()
    s = _state(drop=("BO",))
    s["state"]["1OVERBO"] = 1 / np.asarray(CELLS["BO"])
    out = IV.independent_fip(s)
    assert out["fvf_arrays"] == {"BO": "1OVERBO", "BG": "BG", "BW": "BW"}
    assert _by(out["field"])["oil_liquid"]["core"] == pytest.approx(field["oil_liquid"])
    s["state"]["BO"] = np.full(4, 99.0)                                # both: the reciprocal wins
    assert IV.independent_fip(s)["fvf_arrays"]["BO"] == "1OVERBO"
    assert _by(IV.independent_fip(s)["field"])["oil_liquid"]["core"] == pytest.approx(field["oil_liquid"])


def test_a_zero_fvf_isn_t_summed():
    s = _state()
    s["state"]["BG"][0] = 0.0
    f = _by(IV.independent_fip(s)["field"])
    assert f["gas_free"]["status"] == "not_evaluated" and "isn't finite" in f["gas_free"]["reason"]
    assert f["oil_liquid"]["status"] == "evaluated"


def test_no_fipnum_is_one_region():
    s = _state()
    s["static"] = {}
    out = IV.independent_fip(s)
    assert [r["region"] for r in out["regions"]] == [1]


def test_the_init_deck_asks_flow_for_its_fvfs_pore_volume_and_split_vectors():
    from tests.spe1_template import DECK
    text = IV.init_deck_text(DECK.read_text())
    summary = text.split("\nSUMMARY\n")[1].split("\nSCHEDULE\n")[0].split("\n")
    for v in IV.SPLIT_FIELD:
        assert v in summary
    for v in IV.SPLIT_REGION:
        assert summary[summary.index(v) + 1] == "/"
    assert text.count(IV.RESTART_ASK) == 2


# ---- the dataset

def _with_block(cfg, block, name="SYNTH_DECK"):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con, name=name)
    _write_init_view(cfg.file_store, name, deck_id)
    view = cfg.file_store / "init_views" / f"{name}_deck{deck_id}" / "init_view.json"
    data = json.loads(view.read_text())
    if block is not None:
        data["independent_fip"] = block
    view.write_text(json.dumps(data, indent=1))
    return read_workspace_init_qc_data(cfg, deck_id)


def test_the_dataset_passes_the_block_through_and_names_what_wasn_t_evaluated(cfg):
    block = json.loads(json.dumps(IV.independent_fip(_state(drop=("RV",)))))
    ds = _with_block(cfg, block)
    assert ds["independent_fip"] == block and "independent_fip" not in ds["init_view"]
    assert "independent_fip_reconciliation_not_evaluated" not in ds["scope_gaps"]
    assert {"fip_pvt_evaluation_not_independent", "independent_fip_partial"} <= set(ds["scope_gaps"])


def test_a_whole_block_is_not_partial(cfg):
    ds = _with_block(cfg, json.loads(json.dumps(IV.independent_fip(_state()))))
    assert "independent_fip_partial" not in ds["scope_gaps"] and "fip_pvt_evaluation_not_independent" in ds[
        "scope_gaps"]


def test_a_view_made_before_608_says_so(cfg):
    ds = _with_block(cfg, None)
    assert ds["independent_fip"]["status"] == "not_available" and "#608" in ds["independent_fip"]["reason"]
    assert "independent_fip_reconciliation_not_evaluated" in ds["scope_gaps"]


def test_the_contract_declares_it():
    assert "independent_fip" in contract.COMMANDS["deck qc-data"]["json"]


# ---- real OPM Flow (CI): SPE1's initialization view

def test_spe1_s_cells_beside_flow_s_fluids_in_place(tmp_path):
    """SPE1 (oil, gas, water, dissolved gas, no vaporized oil) initialised by OPM Flow: Flow writes the FVFs and
    RPORV asked for, and Core's sums stand beside Flow's vectors. No tolerance: only that both are there and the
    differences are their arithmetic."""
    import math
    import shutil
    from pathlib import Path
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    deck = Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA"
    IV._run(deck, tmp_path / "init", flow, 600)
    s = IV.initial_state(tmp_path / "init")
    st = set(s["state"])
    assert {"RPORV", "RS"} <= st and "RV" not in st
    assert all({b, f"1OVER{b}"} & st for b in ("BO", "BG", "BW"))     # 1OVERB<x> in 2026.10, B<x> later too
    out = IV.independent_fip(s)
    assert out["status"] == "available" and set(out["fvf_arrays"]) == {"BO", "BG", "BW"}
    f = _by(out["field"])
    assert f["oil_vaporized"]["status"] == "not_evaluated" and f["oil_vaporized"]["missing"] == ["RV"]
    for name in ("oil_liquid", "oil_total", "gas_free", "gas_dissolved", "gas_total", "water"):
        row = f[name]
        assert row["status"] == "evaluated" and row["flow"] is not None and row["unit"], name
        assert math.isfinite(row["core"]) and row["abs_delta"] == pytest.approx(row["core"] - row["flow"]), name
    assert [r["region"] for r in out["regions"]] == [1]
