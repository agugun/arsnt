"""#757: fluids in place and regions of a deck's initial state by zone and by layer (`arsnt deck init-zones`).

A synthetic 2 x 1 x 4 grid with one inactive cell, two stored zones and numbers worked out by hand; the command's
refusals; then SPE1 and SPE9 on real OPM Flow.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db
from arsnt.deck import init_state as IS
from arsnt.deck import init_view as IV
from arsnt.deck import init_zones as IZ
from arsnt.sim import state as ST
from tests.test_init_state import deck  # noqa: F401 - the fixture
from tests.test_m3_gate import _deck, needs_flow

# cells in natural order, two per layer; the second cell of layer 2 is inactive
PORV = [10.0, 10.0, 10.0, 0.0, 10.0, 10.0, 10.0, 10.0]
ZONES = [{"zone": "Upper", "first": 1, "last": 2}, {"zone": "Lower", "first": 3, "last": 4}]


def _state(drop=(), porv=PORV):
    n = 7
    st = {"PRESSURE": [100.0] * n, "RPORV": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0],
          "SWAT": [0.5] * 5 + [1.0] * 2, "SGAS": [0.25] + [0.0] * 6, "RS": [10.0] * n,
          "1OVERBO": [0.5] * n, "1OVERBG": [100.0] * n, "1OVERBW": [1.0] * n}
    return {"state": {k: np.array(v) for k, v in st.items() if k not in drop}, "dims": [2, 1, 4],
            "static": {"PORV": np.array(porv), "EQLNUM": np.array([1.0, 1, 1, 1, 2, 2, 2])},
            "unit_system": "METRIC", "split": {"units": {"FOIPL": "SM3"}}}


# ---- the rows

def test_zones_and_layers_are_the_hand_calculation():
    out = IZ.by_zone_and_layer(_state(), ZONES, None)
    up, low = out["zones"]["rows"]
    assert (up["zone"], up["first"], up["last"], up["cells"], up["pore_volume"]) == ("Upper", 1, 2, 3, 60.0)
    assert (low["zone"], low["cells"], low["pore_volume"]) == ("Lower", 4, 220.0)
    # So 0.25, 0.5, 0.5 | 0.5, 0.5, 0, 0
    assert up["fluids"]["oil_liquid"] == pytest.approx((10 * .25 + 20 * .5 + 30 * .5) * .5)
    assert low["fluids"]["oil_liquid"] == pytest.approx((40 * .5 + 50 * .5) * .5)
    assert up["fluids"]["gas_free"] == pytest.approx(10 * .25 * 100) and low["fluids"]["gas_free"] == 0
    assert up["fluids"]["gas_total"] == pytest.approx(250 + up["fluids"]["oil_liquid"] * 10)
    assert low["fluids"]["water"] == pytest.approx(40 * .5 + 50 * .5 + 60 + 70)
    assert [(r["first"], r["last"], r["cells"], r["pore_volume"]) for r in out["layers"]["rows"]] == [
        (1, 1, 2, 30.0), (2, 2, 1, 30.0), (3, 3, 2, 90.0), (4, 4, 2, 130.0)]
    assert all("zone" not in r for r in out["layers"]["rows"])


def test_region_numbers_per_row():
    out = IZ.by_zone_and_layer(_state(), ZONES, None)
    assert out["zones"]["rows"][0]["regions"]["EQLNUM"] == [{"value": 1, "cells": 3, "pore_volume": 60.0}]
    assert out["zones"]["rows"][1]["regions"]["EQLNUM"] == [
        {"value": 1, "cells": 1, "pore_volume": 40.0}, {"value": 2, "cells": 3, "pore_volume": 180.0}]
    arrays = {a["array"]: a for a in out["region_arrays"]}
    assert arrays["EQLNUM"]["written"] is True and arrays["PVTNUM"]["written"] is False
    assert "counts as region 1" in arrays["PVTNUM"]["note"]
    assert out["zones"]["rows"][1]["regions"]["PVTNUM"] == [{"value": 1, "cells": 4, "pore_volume": 220.0}]


def test_the_sums_are_the_field_s_and_608_s():
    s = _state()
    out = IZ.by_zone_and_layer(s, ZONES, None)
    theirs = {r["component"]: r["core"] for r in IV.independent_fip({**s, "static": {}})["field"]}
    for c in out["components"]:
        for by in ("zones", "layers"):
            assert out[by]["sum"]["fluids"][c["component"]] == pytest.approx(c["field"]) if c["field"] is not None \
                else out[by]["sum"]["fluids"][c["component"]] is None
        assert c["field"] == theirs[c["component"]]
    assert out["zones"]["sum"]["cells"] == out["layers"]["sum"]["cells"] == 7
    assert out["layers"]["sum"]["pore_volume"] == 280.0


def test_a_component_without_its_array_is_not_evaluated():
    out = IZ.by_zone_and_layer(_state(), ZONES, None)
    c = next(c for c in out["components"] if c["component"] == "oil_vaporized")
    assert c["status"] == "not_evaluated" and c["missing"] == ["RV"] and c["field"] is None
    assert all(r["fluids"]["oil_vaporized"] is None for r in out["zones"]["rows"])


def test_a_layer_without_an_active_cell_has_no_row_and_a_zone_has_zeros():
    s = _state(porv=[0.0, 0.0] + [10.0] * 6)                      # layer 1 inactive: six active cells
    s["state"] = {k: v[1:] for k, v in s["state"].items()}
    s["static"]["EQLNUM"] = s["static"]["EQLNUM"][1:]
    zones = [{"zone": "Top", "first": 1, "last": 1}, {"zone": "Rest", "first": 2, "last": 4}]
    out = IZ.by_zone_and_layer(s, zones, None)
    assert [r["first"] for r in out["layers"]["rows"]] == [2, 3, 4]
    top = out["zones"]["rows"][0]
    assert top["cells"] == 0 and top["pore_volume"] == 0.0 and top["regions"]["EQLNUM"] == []


@pytest.mark.parametrize("change, why", [
    (lambda s: s["state"].pop("RPORV"), "no RPORV"), (lambda s: s["static"].pop("PORV"), "no PORV"),
    (lambda s: s.update(dims=[2, 2, 4]), "no grid dimensions matching"),
    (lambda s: s["static"].update(PORV=np.full(8, 10.0)), "same active cells")])
def test_files_that_don_t_fit_are_refused(change, why):
    s = _state()
    change(s)
    with pytest.raises(ST.StateError, match=why):
        IZ.by_zone_and_layer(s, ZONES, None)


# ---- the stored zones

@pytest.mark.parametrize("spec, nz, why", [
    ({}, 4, "stores no zones"), ({"data_source": 1}, 4, "stores no zones"),
    ({"geo_spec": {"surfaces": ["A", "B", "C"], "layers": [2, 1]}}, 4, "don't match"),
    ({"geo_spec": {"surfaces": ["A", "B"], "layers": [2, 2]}}, 4, "don't match"),
    ({"geo_spec": {"surfaces": ["A", "B", "C"], "layers": [2, 2]}}, 4, None)])
def test_stored_zones(cfg, deck, spec, nz, why):  # noqa: F811
    with db.connect(cfg.database) as con:
        gid = con.execute("SELECT geo_version_id FROM decks WHERE id = ?", (deck[0],)).fetchone()[0]
        con.execute("INSERT INTO geo_model_versions (geo_model_id, version, status, unit_system, grid_type, nx, ny, "
                    "nz, spec_json) SELECT geo_model_id, 99, 'draft', unit_system, grid_type, nx, ny, nz, ? FROM "
                    "geo_model_versions WHERE id = ?", (json.dumps(spec), gid))
        new = con.execute("SELECT max(id) FROM geo_model_versions").fetchone()[0]
        got, reason = IZ.stored_zones(con, new, nz)
    if why:
        assert got == [] and why in reason
    else:
        assert reason is None and got == [{"zone": "A", "first": 1, "last": 2}, {"zone": "B", "first": 3, "last": 4}]


# ---- the command

@pytest.fixture
def view(monkeypatch):
    """The view's files read as the synthetic state (the synthetic restart has no fluids)."""
    monkeypatch.setattr(IV, "initial_state", lambda folder: _state())


def _tree(root):
    return {str(p): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_the_command_gives_what_is_declared_and_writes_nothing(cfg, deck, view, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr("arsnt.core.config.load", lambda *a, **k: cfg)
    before = _tree(cfg.file_store)
    main(["deck", "init-zones", str(deck[0]), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert list(out)[:2] == ["deck", "view_sha256"]
    assert set(out) == set(contract.COMMANDS["deck init-zones"]["json"])
    assert out["view_sha256"] == deck[2] and out["view_current"] is False and out["view_not_current_reason"]
    assert out["zones"]["status"] == "not_available" and "stores no zones" in out["zones"]["reason"]
    assert out["layers"]["status"] == "available" and len(out["layers"]["rows"]) == 4
    assert _tree(cfg.file_store) == before


def test_refusals_go_to_stderr(cfg, deck, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr("arsnt.core.config.load", lambda *a, **k: cfg)
    monkeypatch.setattr(IV, "initial_state", lambda folder: _state(drop=("RPORV",)))
    for did, why in ((deck[0], "make it again"), (999, "no deck 999")):
        with pytest.raises(SystemExit) as e:
            main(["deck", "init-zones", str(did), "--json"])
        got = capsys.readouterr()
        assert e.value.code == 1 and got.out == "" and why in got.err


def test_a_view_made_again_meanwhile_is_refused(cfg, deck, monkeypatch):  # noqa: F811
    def remade(folder):
        (folder / "init_view.json").write_text('{"other": 1}')
        return _state()
    monkeypatch.setattr(IV, "initial_state", remade)
    with pytest.raises(ST.StateError, match="made again"):
        IZ.read_workspace_init_zones(cfg, deck[0])


# ---- real OPM Flow (CI)

@needs_flow
@pytest.mark.parametrize("which", ["SPE1", "SPE9"])
def test_a_real_view_s_layers_add_up_to_flow_s_field(cfg, which):
    from arsnt.deck.qc_data import read_workspace_init_qc_data
    d = _deck(cfg, which)
    out = IZ.read_workspace_init_zones(cfg, d["deck_id"])
    ds = read_workspace_init_qc_data(cfg, d["deck_id"])
    assert out["view_current"] is True and out["view_sha256"] == ds["init_view"]["view_sha256"]
    assert out["deck"]["name"] == which
    assert out["zones"]["status"] == "not_available"                      # imported grids
    assert len(out["layers"]["rows"]) == out["grid"]["dims"][2]
    seen = 0
    for r in ds["independent_fip"]["field"]:
        if r["status"] == "evaluated":
            total = out["layers"]["sum"]["fluids"][r["component"]]
            assert total == pytest.approx(r["core"], rel=1e-12) and total == pytest.approx(r["flow"], rel=1e-5)
            seen += 1
    assert seen == 6                                                      # all but vaporized oil: neither has RV
    assert IS.read_workspace_init_state(cfg, d["deck_id"])["view_sha256"] == out["view_sha256"]
