"""#546: a run's restart state as bounded layer and section slices (`arsnt results state`).

A synthetic run written with opm.io's EclOutput: a 3 x 2 x 2 EGRID with one inactive cell, and a UNRST with two report
steps (PRESSURE at both, SWAT only at the second). No OPM Flow.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db
from arsnt.sim import state as ST
from tests.test_sim_qc_dataset import _seed_deck, _seed_run

NX, NY, NZ = 3, 2, 2
INACTIVE = 4                                  # global cell (i=2, j=2, k=1), 1-based
ACTIVE = NX * NY * NZ - 1


def _global(i, j, k):
    return (k - 1) * NX * NY + (j - 1) * NX + (i - 1)


def _pressure(step):
    """Each active cell's pressure: 100 * step + its global index, so a value says which cell it came from."""
    return np.array([100.0 * step + g for g in range(NX * NY * NZ) if g != INACTIVE], dtype=np.float32)


def write_run(folder, *, stem="CASE", units=1, dims=(NX, NY, NZ), nactive=ACTIVE, swat_nan=False):
    from opm.io.ecl import EclOutput
    folder.mkdir(parents=True, exist_ok=True)
    g = EclOutput(str(folder / f"{stem}.EGRID"))
    g.write("FILEHEAD", np.array([3, 2007] + [0] * 98, dtype=np.int32))
    g.write("GRIDHEAD", np.array([1, NX, NY, NZ] + [0] * 96, dtype=np.int32))
    g.write("COORD", np.array([v for j in range(NY + 1) for i in range(NX + 1)
                               for v in (i * 10., j * 10., 0., i * 10., j * 10., 20.)], dtype=np.float32))
    g.write("ZCORN", np.array([(k + t) * 10. for k in range(NZ) for t in (0, 1) for _ in range(4 * NX * NY)],
                              dtype=np.float32))
    act = np.ones(NX * NY * NZ, dtype=np.int32)
    act[INACTIVE] = 0
    g.write("ACTNUM", act)
    g.write("ENDGRID", np.array([], dtype=np.int32))
    del g
    r = EclOutput(str(folder / f"{stem}.UNRST"))
    for step, (day, month, elapsed) in enumerate(((1, 1, 0.0), (1, 2, 31.0))):
        ih = np.zeros(411, dtype=np.int32)
        ih[ST.IH_UNITS] = units
        ih[ST.IH_NX], ih[ST.IH_NY], ih[ST.IH_NZ] = dims
        ih[ST.IH_NACTIVE] = nactive
        ih[ST.IH_DAY], ih[ST.IH_MONTH], ih[ST.IH_YEAR] = day, month, 2025
        dh = np.zeros(229)
        dh[0] = elapsed
        r.write("SEQNUM", np.array([step], dtype=np.int32))
        r.write("INTEHEAD", ih)
        r.write("DOUBHEAD", dh)
        r.write("PRESSURE", _pressure(step))
        if step:
            sw = np.full(ACTIVE, 0.25, dtype=np.float32)
            if swat_nan:
                sw[0] = np.nan
            r.write("SWAT", sw)
    del r
    return folder


@pytest.fixture
def run(cfg, tmp_path):
    out = write_run(tmp_path / "run1")
    con = db.connect(cfg.database)
    rid = _seed_run(con, _seed_deck(con), out_dir=str(out))
    con.close()
    return rid, out



def test_the_listing_names_steps_keywords_grid_and_units(cfg, run):
    rid, out = run
    r = ST.read_workspace_state(cfg, rid)
    assert r["run"]["id"] == rid and r["grid"] == {"dims": [NX, NY, NZ], "active_cells": ACTIVE}
    assert r["unit_system"] == "METRIC"
    assert r["steps"] == [{"index": 0, "date": "2025-01-01", "elapsed_days": 0.0, "keywords": ["PRESSURE"]},
                          {"index": 1, "date": "2025-02-01", "elapsed_days": 31.0, "keywords": ["PRESSURE", "SWAT"]}]
    assert r["files"]["UNRST"]["path"] == str(out / "CASE.UNRST") and r["files"]["UNRST"]["size_bytes"] > 0
    assert r["files"]["EGRID"]["modified"] and "sha256" not in r["files"]["EGRID"]   # no hashing (#546)


def test_a_layer_slice_places_active_values_and_leaves_the_inactive_cell_null(cfg, run):
    rid, _ = run
    r = ST.read_workspace_state(cfg, rid, 1, "PRESSURE", "layer", 1)
    assert r["slice"] == {"axis": "layer", "index": 1, "rows": "J", "columns": "I", "shape": [NY, NX]}
    assert r["step"] == {"index": 1, "date": "2025-02-01", "elapsed_days": 31.0}
    assert r["values"] == [[100.0, 101.0, 102.0], [103.0, None, 105.0]]
    assert r["stats"] == {"min": 100.0, "max": 105.0, "count": 5, "inactive": 1, "non_finite": 0}
    assert r["unit"] == "barsa" and r["convention"] == "Eclipse METRIC"
    lower = ST.read_workspace_state(cfg, rid, 0, "PRESSURE", "layer", 2)
    assert lower["values"] == [[6.0, 7.0, 8.0], [9.0, 10.0, 11.0]]           # global cells 6..11, past the gap


def test_row_and_column_sections(cfg, run):
    rid, _ = run
    row = ST.read_workspace_state(cfg, rid, 0, "PRESSURE", "row", 2)
    assert row["slice"]["rows"] == "K" and row["slice"]["columns"] == "I" and row["slice"]["shape"] == [NZ, NX]
    assert row["values"] == [[3.0, None, 5.0], [9.0, 10.0, 11.0]]
    col = ST.read_workspace_state(cfg, rid, 0, "PRESSURE", "column", 2)
    assert col["slice"]["rows"] == "K" and col["slice"]["columns"] == "J" and col["slice"]["shape"] == [NZ, NY]
    assert col["values"] == [[1.0, None], [7.0, 10.0]]


def test_units_follow_the_header_and_say_when_not_known(cfg, tmp_path):
    out = write_run(tmp_path / "field", units=2)
    unrst, egrid = ST.run_files(str(out))
    r = ST.state_slice(unrst, egrid, 1, "PRESSURE", "layer", 1)
    assert r["unit_system"] == "FIELD" and r["unit"] == "psia"
    assert ST.state_slice(unrst, egrid, 1, "SWAT", "layer", 1)["unit"] == "fraction"
    assert ST.unit("RS", "FIELD")["unit"] == "Mscf/stb" and ST.unit("RV", "FIELD")["unit"] == "stb/Mscf"
    other = ST.unit("TEMP", "METRIC")
    assert other["unit"] is None and "not in Core's Eclipse unit convention table" in other["reason"]
    lab = write_run(tmp_path / "lab", units=3)
    u, e = ST.run_files(str(lab))
    r = ST.state_slice(u, e, 0, "PRESSURE", "layer", 1)
    assert r["unit_system"] == "LAB" and r["unit"] is None and "LAB" in r["reason"]


def test_non_finite_values_are_null_and_counted_apart(tmp_path):
    out = write_run(tmp_path / "nan", swat_nan=True)
    r = ST.state_slice(*ST.run_files(str(out)), 1, "SWAT", "layer", 1)
    assert r["values"][0][0] is None and r["stats"]["non_finite"] == 1 and r["stats"]["count"] == 4
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("args, says", [
    ((5, "PRESSURE", "layer", 1), "no report step 5; it has 0, 1"),
    ((0, "SWAT", "layer", 1), "no cell keyword SWAT; it has PRESSURE"),
    ((0, "PRESSURE", "layer", 3), "K 3 is outside the grid: K runs 1 to 2"),
    ((0, "PRESSURE", "column", 0), "I 0 is outside the grid"),
])
def test_what_the_run_doesnt_hold_is_refused(tmp_path, args, says):
    files = ST.run_files(str(write_run(tmp_path / "r")))
    with pytest.raises(ST.StateError, match=says):
        ST.state_slice(*files, *args)


def test_a_grid_that_doesnt_match_the_restart_file_is_refused(tmp_path):
    files = ST.run_files(str(write_run(tmp_path / "dims", dims=(NX, NY, 3))))
    with pytest.raises(ST.StateError, match=r"is for a 3 x 2 x 3 grid, CASE.EGRID is 3 x 2 x 2"):
        ST.listing(*files)
    files = ST.run_files(str(write_run(tmp_path / "act", nactive=NX * NY * NZ)))
    with pytest.raises(ST.StateError, match="has 12 active cells, CASE.EGRID has 11"):
        ST.state_slice(*files, 0, "PRESSURE", "layer", 1)


def test_missing_and_ambiguous_files_are_refused(tmp_path):
    with pytest.raises(ST.StateError, match="no output folder"):
        ST.run_files(None)
    with pytest.raises(ST.StateError, match="not there"):
        ST.run_files(str(tmp_path / "nowhere"))
    (tmp_path / "empty").mkdir()
    with pytest.raises(ST.StateError, match=r"no unified restart file \(.UNRST\)"):
        ST.run_files(str(tmp_path / "empty"))
    out = write_run(tmp_path / "noegrid")
    (out / "CASE.EGRID").unlink()
    with pytest.raises(ST.StateError, match="no CASE.EGRID"):
        ST.run_files(str(out))
    write_run(tmp_path / "two", stem="A")
    write_run(tmp_path / "two", stem="B")
    with pytest.raises(ST.StateError, match="several restart files"):
        ST.run_files(str(tmp_path / "two"))


def test_a_half_asked_slice_and_an_unknown_run_are_refused(cfg, run):
    rid, _ = run
    with pytest.raises(ST.StateError, match="needs a report step, a keyword"):
        ST.read_workspace_state(cfg, rid, 1, None, None)
    with pytest.raises(LookupError, match="no simulation run 99"):
        ST.read_workspace_state(cfg, 99)


def test_only_the_asked_step_and_keyword_are_read(tmp_path, monkeypatch):
    files = ST.run_files(str(write_run(tmp_path / "r")))
    reads = []
    real = ST._restart

    class Counting:
        def __init__(self, path):
            self.inner = real(path)
            self.report_steps = self.inner.report_steps

        def arrays(self, step):
            return self.inner.arrays(step)

        def __getitem__(self, key):
            reads.append(key)
            return self.inner[key]
    monkeypatch.setattr(ST, "_restart", Counting)
    ST.state_slice(*files, 1, "SWAT", "layer", 1)
    assert [k for k in reads if k[0] not in ("INTEHEAD", "DOUBHEAD")] == [("SWAT", 1)]
    assert {k[1] for k in reads} == {1}
    reads.clear()
    ST.listing(*files)
    assert {k[0] for k in reads} <= {"INTEHEAD", "DOUBHEAD"}               # the listing reads no cell array


def test_the_cli_answers_and_refuses_with_the_reason(cfg, run, tmp_path, capsys):
    from tests.test_contract import _toml
    rid, _ = run
    conf = str(_toml(cfg, tmp_path))
    assert main(["--config", conf, "results", "state", str(rid), "--json"]) in (None, 0)
    listing = json.loads(capsys.readouterr().out)
    assert set(contract.COMMANDS["results state"]["json"]) <= set(listing) and len(listing["steps"]) == 2
    main(["--config", conf, "results", "state", str(rid), "--step", "1", "--kw", "SWAT", "--row", "1", "--json"])
    sl = json.loads(capsys.readouterr().out)
    assert sl["values"] == [[0.25, 0.25, 0.25], [0.25, 0.25, 0.25]] and sl["unit"] == "fraction"
    with pytest.raises(SystemExit) as e:
        main(["--config", conf, "results", "state", str(rid), "--step", "1", "--kw", "SOIL", "--layer", "1",
              "--json"])
    assert e.value.code == 1 and "no cell keyword SOIL" in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        main(["--config", conf, "results", "state", str(rid), "--layer", "1", "--row", "1", "--json"])
    assert e.value.code == 2                                                # argparse: one slice at a time


def test_the_contract_declares_the_command():
    c = contract.COMMANDS["results state"]
    assert "--layer K | --row J | --column I" in c["args"] and set(c["exit"]) == {"0", "1"}
