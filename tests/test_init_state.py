"""#747: a deck's initial state as layer, row and column slices (`arsnt deck init-state`).

The synthetic 3 x 2 x 2 case of test_results_state (one inactive cell, two report steps), put in an initialization
view's folder; then SPE1 and SPE9 on real OPM Flow.
"""
from __future__ import annotations

import hashlib
import json
import shutil

import numpy as np
import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db
from arsnt.deck import init_state as IS
from arsnt.sim import state as ST
from tests.test_init_qc_dataset import _seed_validated_deck, _write_init_view
from tests.test_m3_gate import _deck, needs_flow
from tests.test_results_state import ACTIVE, INACTIVE, NX, NY, NZ, write_run


def _write_init(folder, stem="CASE"):
    from opm.io.ecl import EclOutput
    ih = np.zeros(411, dtype=np.int32)
    ih[ST.IH_NX], ih[ST.IH_NY], ih[ST.IH_NZ], ih[ST.IH_NACTIVE] = NX, NY, NZ, ACTIVE
    f = EclOutput(str(folder / f"{stem}.INIT"))
    f.write("INTEHEAD", ih)
    f.write("EQLNUM", np.array([1 if g < NX * NY else 2 for g in range(NX * NY * NZ) if g != INACTIVE],
                               dtype=np.int32))
    del f


@pytest.fixture
def deck(cfg):
    pytest.importorskip("opm.io")
    with db.connect(cfg.database) as con:
        did = _seed_validated_deck(con)
    folder = write_run(cfg.file_store / "init_views" / f"SYNTH_DECK_deck{did}")
    _write_init(folder)
    sha, _ = _write_init_view(cfg.file_store, "SYNTH_DECK", did)
    return did, folder, sha


def _tree(root):
    return {str(p): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(root.rglob("*")) if p.is_file()}


# ---- the listing

def test_the_listing_is_step_0_of_the_view(cfg, deck):
    did, folder, sha = deck
    r = IS.read_workspace_init_state(cfg, did)
    assert r["deck"] == {"id": did, "name": "SYNTH_DECK", "status": r["deck"]["status"]} and "run" not in r
    assert r["view_sha256"] == sha
    assert [(s["index"], s["elapsed_days"], s["keywords"]) for s in r["steps"]] == [(0, 0.0, ["PRESSURE"])]
    assert r["grid"] == {"dims": [NX, NY, NZ], "active_cells": ACTIVE} and r["unit_system"] == "METRIC"
    assert r["files"]["UNRST"]["path"] == str(folder / "CASE.UNRST") and "INIT" in r["files"]
    assert r["regions"] == [{"keyword": "EQLNUM", "values": [{"value": 1, "cells": 5}, {"value": 2, "cells": 6}]}]
    assert r["geo"]["deck_id"] == did


def test_a_view_no_longer_the_deck_s_is_given_and_says_so(cfg, deck):
    r = IS.read_workspace_init_state(cfg, deck[0])                 # made from a deck file this workspace hasn't got
    assert r["view_current"] is False and r["view_not_current_reason"]


# ---- slices

def test_layer_row_and_column_slices(cfg, deck):
    did, _, sha = deck
    layer = IS.read_workspace_init_state(cfg, did, "PRESSURE", "layer", 1)
    assert layer["values"] == [[0.0, 1.0, 2.0], [3.0, None, 5.0]] and layer["step"]["index"] == 0
    assert layer["stats"] == {"min": 0.0, "max": 5.0, "count": 5, "inactive": 1, "non_finite": 0}
    assert layer["unit"] == "barsa" and layer["view_sha256"] == sha and "connections" not in layer
    row = IS.read_workspace_init_state(cfg, did, "PRESSURE", "row", 2)
    assert row["values"] == [[3.0, None, 5.0], [9.0, 10.0, 11.0]] and row["slice"]["rows"] == "K"
    column = IS.read_workspace_init_state(cfg, did, "PRESSURE", "column", 2)
    assert column["values"] == [[1.0, None], [7.0, 10.0]] and column["slice"]["columns"] == "J"


def test_a_region_narrows_the_slice(cfg, deck):
    r = IS.read_workspace_init_state(cfg, deck[0], "PRESSURE", "row", 1, region="EQLNUM=2")
    assert r["values"] == [[None] * 3, [6.0, 7.0, 8.0]] and r["stats"]["outside_region"] == 3
    assert r["region"] == {"keyword": "EQLNUM", "value": 2, "cells_in_slice": 3}


def test_the_slice_is_results_state_s(cfg, deck):
    did, folder, _ = deck
    mine = IS.read_workspace_init_state(cfg, did, "PRESSURE", "layer", 2)
    theirs = ST.state_slice(folder / "CASE.UNRST", folder / "CASE.EGRID", 0, "PRESSURE", "layer", 2)
    theirs.pop("connections")
    assert {k: v for k, v in mine.items() if k not in ("deck", "view_sha256")} == theirs


# ---- refusals

@pytest.mark.parametrize("ask, why", [
    (("SOIL", "layer", 1), "no cell keyword SOIL"),
    (("SWAT", "layer", 1), "no cell keyword SWAT"),                 # written at the second step only
    (("PRESSURE", "layer", 3), "3"),
    (("PRESSURE", None, None), "layer, row or column"),
    ((None, "layer", 1), "needs a keyword"),
])
def test_a_slice_it_can_t_give_is_refused(cfg, deck, ask, why):
    with pytest.raises(ST.StateError, match=why):
        IS.read_workspace_init_state(cfg, deck[0], *ask)


def test_a_region_needs_a_slice_and_must_be_in_the_init_file(cfg, deck):
    with pytest.raises(ST.StateError, match="narrows a slice"):
        IS.read_workspace_init_state(cfg, deck[0], region="EQLNUM=1")
    with pytest.raises(ST.StateError):
        IS.read_workspace_init_state(cfg, deck[0], "PRESSURE", "layer", 1, region="EQLNUM=9")


def test_no_view_missing_files_and_a_corrupt_view(cfg, deck):
    did, folder, _ = deck
    again = f"arsnt deck init {did}"
    (folder / "CASE.EGRID").rename(folder / "kept")
    with pytest.raises(ST.StateError, match=again):
        IS.read_workspace_init_state(cfg, did)
    (folder / "kept").rename(folder / "CASE.EGRID")
    (folder / "init_view.json").write_text("{")
    with pytest.raises(ST.StateError, match="can't be read"):
        IS.read_workspace_init_state(cfg, did)
    shutil.rmtree(folder)
    with pytest.raises(ST.StateError, match=f"no initialization view; make it with {again}"):
        IS.read_workspace_init_state(cfg, did)
    with pytest.raises(LookupError):
        IS.read_workspace_init_state(cfg, did + 99)


@pytest.mark.parametrize("ask", [(), ("PRESSURE", "layer", 1)])
@pytest.mark.parametrize("how", ["remade", "deleted", "failed"])
def test_a_view_made_again_during_the_read_is_refused(cfg, deck, monkeypatch, ask, how):
    did, folder, _ = deck
    name = "state_slice" if ask else "listing"
    real = getattr(ST, name)

    def meanwhile(*a, **k):
        out = real(*a, **k)
        if how == "remade":
            _write_init_view(cfg.file_store, "SYNTH_DECK", did, foip=1.0)
        else:
            (folder / "init_view.json").unlink()
            if how == "failed":
                raise RuntimeError("half a file")
        return out
    monkeypatch.setattr(ST, name, meanwhile)
    with pytest.raises(ST.StateError, match="made again while it was read"):
        IS.read_workspace_init_state(cfg, did, *ask)


# ---- read-only, the CLI and the contract

def test_nothing_is_written(cfg, deck):
    before = _tree(cfg.file_store), hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    IS.read_workspace_init_state(cfg, deck[0])
    IS.read_workspace_init_state(cfg, deck[0], "PRESSURE", "layer", 1)
    assert (_tree(cfg.file_store), hashlib.sha256(cfg.database.read_bytes()).hexdigest()) == before


def test_the_cli_answers_and_refuses(cfg, deck, capsys, monkeypatch):
    from arsnt import cli
    monkeypatch.setattr(cli.cfgmod, "load", lambda *_: cfg)
    did = str(deck[0])
    declared = set(contract.COMMANDS["deck init-state"]["json"])
    main(["deck", "init-state", did, "--json"])
    assert declared | {"steps", "geo", "view_current"} <= set(json.loads(capsys.readouterr().out))
    main(["deck", "init-state", did, "--kw", "PRESSURE", "--column", "1", "--region", "EQLNUM=1", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert declared <= set(out) and out["values"] == [[0.0, 3.0], [None, None]]
    with pytest.raises(SystemExit) as e:
        main(["deck", "init-state", did, "--kw", "SOIL", "--layer", "1", "--json"])
    err = capsys.readouterr()
    assert e.value.code == 1 and "SOIL" in err.err and not err.out


# ---- real OPM Flow

@needs_flow
@pytest.mark.parametrize("which", ["SPE1", "SPE9"])
def test_a_real_view_s_slices_are_the_restart_file_s(cfg, which):
    from opm.io.ecl import ERst
    from arsnt.deck.qc_data import read_workspace_init_qc_data
    d = _deck(cfg, which)
    r = IS.read_workspace_init_state(cfg, d["deck_id"])
    ds = read_workspace_init_qc_data(cfg, d["deck_id"])
    assert r["view_current"] is True and r["view_sha256"] == ds["init_view"]["view_sha256"]
    assert {"PRESSURE", "SWAT", "SGAS", "RS"} <= set(r["steps"][0]["keywords"]) and len(r["steps"]) == 1
    assert r["geo"]["geo"]["same_dims"] is True
    nx, ny, nz = r["grid"]["dims"]
    assert r["grid"]["active_cells"] == nx * ny * nz                       # every cell active in both decks
    rst = ERst(r["files"]["UNRST"]["path"])
    for kw in ("PRESSURE", "SWAT", "RS"):
        whole = np.asarray(rst[kw, 0], dtype=float).reshape(nz, ny, nx)
        for axis, i, want in (("layer", nz, whole[nz - 1]), ("row", 2, whole[:, 1]), ("column", nx, whole[:, :, -1])):
            got = IS.read_workspace_init_state(cfg, d["deck_id"], kw, axis, i)
            np.testing.assert_array_equal(np.array(got["values"], dtype=float), want)
