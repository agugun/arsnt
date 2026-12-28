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


def write_run(folder, *, stem="CASE", units=1, dims=(NX, NY, NZ), nactive=ACTIVE, swat_nan=False, wells=None):
    """Core's synthetic run. wells, if given, is {well name: [(i, j, k, status), ...]}, written at every step as
    ZWEL, IWEL and ICON at opm-common's positions (#558), or a callable(step, ih, writer) writing them itself."""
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
        if callable(wells):
            wells(step, ih, r)
        else:
            _well_header(ih, wells)
            r.write("INTEHEAD", ih)
            _write_wells(r, wells)
        r.write("DOUBHEAD", dh)
        r.write("PRESSURE", _pressure(step))
        if step:
            sw = np.full(ACTIVE, 0.25, dtype=np.float32)
            if swat_nan:
                sw[0] = np.nan
            r.write("SWAT", sw)
    del r
    return folder


NIWELZ, NZWELZ, NICONZ = 155, 3, 26          # as OPM Flow writes them; only the positions Core reads matter


def _well_header(ih, wells):
    if wells:
        ih[ST.IH_NWELLS] = len(wells)
        ih[ST.IH_NCWMAX] = max(len(c) for c in wells.values())
        ih[ST.IH_NIWELZ], ih[ST.IH_NZWELZ], ih[ST.IH_NICONZ] = NIWELZ, NZWELZ, NICONZ


def _well_arrays(wells):
    ncw = max(len(c) for c in wells.values())
    zwel, iwel = [], np.zeros(len(wells) * NIWELZ, dtype=np.int32)
    icon = np.zeros(len(wells) * ncw * NICONZ, dtype=np.int32)
    for w, (name, conns) in enumerate(wells.items()):
        zwel += [name.ljust(8)] + [""] * (NZWELZ - 1)
        iwel[w * NIWELZ + ST.IW_NCONN] = len(conns)
        for c, (i, j, k, st) in enumerate(conns):
            base = (w * ncw + c) * NICONZ
            icon[base] = c + 1
            icon[base + ST.IC_I], icon[base + ST.IC_J], icon[base + ST.IC_K], icon[base + ST.IC_STATUS] = i, j, k, st
    return zwel, iwel, icon


def _write_wells(r, wells):
    if wells:
        zwel, iwel, icon = _well_arrays(wells)
        r.write("ZWEL", zwel)
        r.write("IWEL", iwel)
        r.write("ICON", icon)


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
    located, read = [], []
    real_locate, real_values = ST.eclbin.locate, ST.eclbin.read_values

    def locate(path, step, name):
        located.append((name, step))
        return real_locate(path, step, name)

    def values(path, arr, indices):
        read.append((arr.name, indices.tolist()))
        return real_values(path, arr, indices)
    monkeypatch.setattr(ST, "_restart", Counting)
    monkeypatch.setattr(ST.eclbin, "locate", locate)
    monkeypatch.setattr(ST.eclbin, "read_values", values)
    ST.state_slice(*files, 1, "SWAT", "layer", 1)
    assert [k for k in reads if k[0] not in ("INTEHEAD", "DOUBHEAD")] == []      # no whole cell array (#584)
    assert {k[1] for k in reads} == {1}
    assert located == [("SWAT", 1)] and read == [("SWAT", [0, 1, 2, 3, 4])]     # layer 1's five active cells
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


# ---------------------------------------------------------------- #550: the run's grid against its geo version
from arsnt.core.files import register_file  # noqa: E402
from arsnt.geo import array_cache  # noqa: E402


def _geo_of(cfg, rid):
    con = db.connect(cfg.database)
    gv = con.execute("SELECT d.geo_version_id FROM runs r JOIN decks d ON d.id = r.deck_id WHERE r.id = ?",
                     (rid,)).fetchone()[0]
    con.close()
    return gv


def _actnum_file(tmp_path, values, name="ACTNUM.GRDECL", keyword="ACTNUM"):
    p = tmp_path / name
    p.write_text(f"{keyword}\n" + " ".join(str(int(v)) for v in values) + "\n/\n")
    return p


def _geo(cfg, tmp_path, *, dims=(NX, NY, NZ), actnum=None, as_grid=False):
    """A run whose deck's geo version has the given dims and, if asked, an ACTNUM: registered, or in its grid
    file; set before Core's seed approves it."""
    def prepare(con, gv):
        con.execute("UPDATE geo_model_versions SET nx = ?, ny = ?, nz = ? WHERE id = ?", (*dims, gv))
        if actnum is not None and not as_grid:
            fid = register_file(con, _actnum_file(tmp_path, actnum), "property")
            con.execute("INSERT INTO geo_properties (version_id, keyword, file_id) VALUES (?, 'ACTNUM', ?)",
                        (gv, fid))
        elif actnum is not None:
            fid = register_file(con, _actnum_file(tmp_path, actnum, "GRID.GRDECL"), "grid")
            con.execute("UPDATE geo_model_versions SET grid_type = 'corner_point', grid_file_id = ? WHERE id = ?",
                        (fid, gv))
    out = write_run(tmp_path / "run1")
    con = db.connect(cfg.database)
    try:
        return _seed_run(con, _seed_deck(con, prepare), out_dir=str(out))
    finally:
        con.close()


RUN_ACT = [0 if g == INACTIVE else 1 for g in range(NX * NY * NZ)]


def test_the_listing_names_the_deck_s_geo_version_and_compares_dims_first(cfg, run):
    rid, _ = run
    geo = ST.read_workspace_state(cfg, rid)["geo"]          # Core's sim QC seed: a 5 x 5 x 2 geo version
    assert geo["deck_id"] and geo["geo"]["geo_version_id"] == _geo_of(cfg, rid)
    g = geo["geo"]
    assert (g["model_name"], g["version"]) == ("G1", 1)
    assert g["same_dims"] is False and g["dims"] == [5, 5, 2] and g["run_dims"] == [NX, NY, NZ]
    assert g["actnum"] is None and g["reason"] == "the dimensions differ: ACTNUM not compared"
    assert g["geometry"] == "not compared"
    assert "geo" not in ST.read_workspace_state(cfg, rid, 0, "PRESSURE", "layer", 1)     # a slice is unchanged


def test_the_same_actnum_is_counted_as_the_same(cfg, tmp_path):
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["same_dims"] is True and g["actnum_source"] == "registered ACTNUM"
    a = g["actnum"]
    assert a["same"] is True and a["listed_up_to"] == 1000
    assert a["counts"] == {"active_in_both": 11, "active_in_geo_only": 0, "active_in_run_only": 0,
                           "inactive_in_both": 1}
    assert a["cells"] == {"active_in_geo_only": [], "active_in_run_only": []}


def test_a_geo_version_without_actnum_is_every_cell_active(cfg, tmp_path):
    rid = _geo(cfg, tmp_path)
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["actnum_source"] == "none registered: every cell active"
    assert g["actnum"]["counts"]["active_in_geo_only"] == 1 and g["actnum"]["same"] is False
    assert g["actnum"]["cells"]["active_in_geo_only"] == [[2, 2, 1]]       # as MINPV would leave it


def test_the_grid_file_s_actnum_and_cells_active_on_either_side_only(cfg, tmp_path):
    geo_act = [0 if g == 0 else 1 for g in range(NX * NY * NZ)]           # (1, 1, 1) inactive in the geo version
    rid = _geo(cfg, tmp_path, actnum=geo_act, as_grid=True)
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["actnum_source"] == "grid file"
    assert g["actnum"]["counts"] == {"active_in_both": 10, "active_in_geo_only": 1, "active_in_run_only": 1,
                                     "inactive_in_both": 0}
    assert g["actnum"]["cells"] == {"active_in_geo_only": [[2, 2, 1]], "active_in_run_only": [[1, 1, 1]]}


def test_a_changed_actnum_file_is_not_compared(cfg, tmp_path):
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
    (tmp_path / "ACTNUM.GRDECL").write_text("ACTNUM\n12*1\n/\n")
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["actnum"] is None and "changed since it was registered" in g["reason"]


def test_the_registered_content_s_copy_answers_and_nothing_is_written(cfg, tmp_path):
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
    folder = array_cache.folder(cfg.file_store)
    ST.read_workspace_state(cfg, rid)
    assert not folder.exists()                                              # read only: no copy made
    con = db.connect(cfg.database)
    sha = con.execute("SELECT sha256 FROM files WHERE path LIKE '%ACTNUM.GRDECL'").fetchone()[0]
    con.close()
    array_cache.cells(tmp_path / "ACTNUM.GRDECL", sha, folder)              # as the geo review would make it
    (tmp_path / "ACTNUM.GRDECL").write_text("ACTNUM\n12*0\n/\n")            # the source changed since
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["actnum"]["same"] is True                                       # the registered content, from its copy


def test_the_listed_cells_stop_at_the_limit_and_the_counts_stay_whole():
    dims = (100, 100, 1)
    run_act = np.zeros(10000, bool)
    out = ST.compare_grids(dims, run_act, {"geo_version_id": 1, "dims": list(dims), "actnum": np.ones(10000, bool),
                                           "actnum_source": "grid file"})
    assert out["actnum"]["counts"]["active_in_geo_only"] == 10000
    cells = out["actnum"]["cells"]["active_in_geo_only"]
    assert len(cells) == ST.DIFF_LIST_LIMIT == 1000 and cells[0] == [1, 1, 1] and cells[100] == [1, 2, 1]


def test_a_missing_deck_says_so():
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE decks (id INTEGER PRIMARY KEY, geo_version_id INTEGER)")
    con.execute("INSERT INTO decks VALUES (2, NULL)")
    act = np.ones(12, bool)
    assert ST.geo_link(con, "/nowhere", {"deck_id": 2}, (NX, NY, NZ), act) == \
        {"deck_id": 2, "geo": None, "reason": "the deck names no geo version"}
    assert ST.geo_link(con, "/nowhere", {"deck_id": 9}, (NX, NY, NZ), act)["reason"] == \
        "deck 9 is not in the workspace"


def test_the_comparison_reads_actnum_and_no_cell_values(cfg, tmp_path, monkeypatch):
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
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
    ST.read_workspace_state(cfg, rid)
    assert {k[0] for k in reads} <= {"INTEHEAD", "DOUBHEAD"}


# ---------------------------------------------------------------- well connections in a slice (#558)
WELLS = {"PROD": [(1, 1, 1, 1), (1, 1, 2, -1000)], "INJ": [(3, 2, 2, 2)]}


def _slice(files, axis, index, step=0):
    return ST.state_slice(*files, step, "PRESSURE", axis, index)


def _conn(well, i, j, k, st, label):
    return {"well": well, "i": i, "j": j, "k": k, "status": st, "status_label": label}


def test_a_slice_gives_the_step_s_connections_that_lie_in_it(tmp_path):
    files = ST.run_files(str(write_run(tmp_path / "r", wells=WELLS)))
    assert _slice(files, "layer", 1)["connections"] == [_conn("PROD", 1, 1, 1, 1, "open")]
    assert _slice(files, "layer", 2)["connections"] == [_conn("PROD", 1, 1, 2, -1000, "shut"),
                                                         _conn("INJ", 3, 2, 2, 2, "open")]
    assert _slice(files, "column", 1)["connections"] == [_conn("PROD", 1, 1, 1, 1, "open"),
                                                          _conn("PROD", 1, 1, 2, -1000, "shut")]
    assert _slice(files, "row", 2)["connections"] == [_conn("INJ", 3, 2, 2, 2, "open")]
    assert _slice(files, "column", 2)["connections"] == []                 # wells elsewhere: none in this slice


def test_the_status_is_icon_s_value_with_opm_common_s_label():
    assert [ST.status_label(v) for v in (1, 2, 0, -1, -1000)] == ["open", "open", "shut", "shut", "shut"]


def test_a_step_with_no_wells_gives_none(tmp_path):
    files = ST.run_files(str(write_run(tmp_path / "r")))
    sl = _slice(files, "layer", 1)
    assert sl["connections"] == [] and "connections_reason" not in sl


def _writer(mutate):
    def write(step, ih, r):
        zwel, iwel, icon = _well_arrays(WELLS)
        _well_header(ih, WELLS)
        arrays = {"ZWEL": zwel, "IWEL": iwel, "ICON": icon}
        mutate(ih, arrays)
        r.write("INTEHEAD", ih)
        for name, a in arrays.items():
            if a is not None:
                r.write(name, a)
    return write


def _drop_icon(ih, a):
    a["ICON"] = None


def _short_icon(ih, a):
    a["ICON"] = a["ICON"][:-1]


def _outside(ih, a):
    a["ICON"][ST.IC_I] = NX + 1


def _too_many(ih, a):
    a["IWEL"][ST.IW_NCONN] = 9


def _lgr(ih, a):
    a["LGRNAMES"] = ["LGR1"]


@pytest.mark.parametrize("mutate, says", [
    (_drop_icon, "report step 0: INTEHEAD gives 2 wells but the file has no ICON: connections not read"),
    (_short_icon, "report step 0: ICON has 103 values, INTEHEAD gives 104: connections not read"),
    (_outside, "report step 0: well PROD's connection 1 is at (4, 1, 1), outside the 3 x 2 x 2 grid: connections "
               "not read"),
    (_too_many, "report step 0: well PROD has 9 connections, INTEHEAD allows 2: connections not read"),
])
def test_well_arrays_that_don_t_hold_together_are_not_read(tmp_path, mutate, says):
    files = ST.run_files(str(write_run(tmp_path / "r", wells=_writer(mutate))))
    sl = _slice(files, "layer", 1)
    assert sl["connections"] is None and sl["connections_reason"] == says
    assert sl["values"][0][0] == 0.0                                      # the slice itself is still given


def test_local_grids_are_said_and_their_connections_not_read(tmp_path):
    files = ST.run_files(str(write_run(tmp_path / "r", wells=_writer(_lgr))))
    sl = _slice(files, "layer", 1)
    assert sl["connections_note"] == "the restart file has local grids: connections in them are not read"
    assert sl["connections"] == [_conn("PROD", 1, 1, 1, 1, "open")]


def test_only_the_asked_step_s_well_arrays_are_read(tmp_path, monkeypatch):
    files = ST.run_files(str(write_run(tmp_path / "r", wells=WELLS)))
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
    _slice(files, "layer", 1, step=1)
    assert sorted({k for k in reads if k[0] not in ("INTEHEAD", "DOUBHEAD")}) == [
        ("ICON", 1), ("IWEL", 1), ("ZWEL", 1)]                     # PRESSURE's slice is read directly (#584)
    reads.clear()
    ST.listing(*files)
    assert {k[0] for k in reads} <= {"INTEHEAD", "DOUBHEAD"}               # the listing reads no well array


def test_the_cli_gives_the_connections(cfg, tmp_path, capsys):
    out = write_run(tmp_path / "run1", wells=WELLS)
    con = db.connect(cfg.database)
    rid = _seed_run(con, _seed_deck(con), out_dir=str(out))
    con.close()
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    capsys.readouterr()
    main(["--config", str(toml), "results", "state", str(rid), "--json", "--step", "1", "--kw", "PRESSURE",
          "--row", "2"])
    assert json.loads(capsys.readouterr().out)["connections"] == [_conn("INJ", 3, 2, 2, 2, "open")]


def test_a_real_opm_flow_run_s_connections(tmp_path):
    """SPE1 with a second PROD connection shut by COMPDAT, run by OPM Flow for two report steps: the connections
    as Flow wrote them, against the deck."""
    import shutil
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    from pathlib import Path
    from arsnt.sim.runner import run_deck
    text = (Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA").read_text()
    for old, new in (("   2 1 1 2 /", "   2 2 1 2 /"),
                     ("\t'PROD'\t10\t10\t3\t3\t'OPEN'\t1*\t1*\t0.5 /",
                      "\t'PROD'\t10\t10\t2\t2\t'SHUT'\t1*\t1*\t0.5 /\n\t'PROD'\t10\t10\t3\t3\t'OPEN'\t1*\t1*\t0.5 /")):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    sched = text.index("TSTEP", text.index("SCHEDULE"))
    text = text[:sched] + "TSTEP\n31 28 /\nEND\n"
    deck = tmp_path / "deck" / "SPE1W.DATA"
    deck.parent.mkdir()
    deck.write_text(text)
    assert run_deck(deck, tmp_path / "out", flow)["ok"]
    files = ST.run_files(str(tmp_path / "out"))
    step = max(ST.listing(*files)["steps"], key=lambda s: s["index"])["index"]
    col = ST.state_slice(*files, step, "PRESSURE", "column", 10)
    assert col["connections"] == [_conn("PROD", 10, 10, 2, col["connections"][0]["status"], "shut"),
                                  _conn("PROD", 10, 10, 3, col["connections"][1]["status"], "open")]
    lay = ST.state_slice(*files, step, "PRESSURE", "layer", 1)
    assert [(c["well"], c["i"], c["j"], c["k"], c["status_label"]) for c in lay["connections"]] == [
        ("INJ", 1, 1, 1, "open")]


# ---- #573: slices within one region, from the run's INIT file

def _fip(g):
    """FIPNUM per global cell: 1 in columns I 1-2, 2 in column I 3."""
    return 1 if g % NX < 2 else 2


def write_init(folder, *, stem="CASE", dims=(NX, NY, NZ), nactive=ACTIVE, keywords=None):
    """The run's INIT file: INTEHEAD, PORV for every cell and, per active cell, FIPNUM and SATNUM, plus arrays that
    aren't region keywords (an integer one not named NUM, a NUM one of reals, a NUM one per global cell)."""
    from opm.io.ecl import EclOutput
    ih = np.zeros(411, dtype=np.int32)
    ih[ST.IH_UNITS] = 1
    ih[ST.IH_NX], ih[ST.IH_NY], ih[ST.IH_NZ] = dims
    ih[ST.IH_NACTIVE] = nactive
    act = [g for g in range(NX * NY * NZ) if g != INACTIVE]
    if keywords is None:
        keywords = {"FIPNUM": np.array([_fip(g) for g in act], dtype=np.int32),
                    "SATNUM": np.ones(ACTIVE, dtype=np.int32),
                    "MULTIDX": np.ones(ACTIVE, dtype=np.int32),
                    "REALNUM": np.ones(ACTIVE, dtype=np.float32),
                    "GLOBNUM": np.ones(NX * NY * NZ, dtype=np.int32)}
    f = EclOutput(str(folder / f"{stem}.INIT"))
    f.write("INTEHEAD", ih)
    f.write("PORV", np.ones(NX * NY * NZ, dtype=np.float32))
    for kw, arr in keywords.items():
        f.write(kw, arr)
    del f
    return folder


def _regioned(tmp_path, name="r", **kw):
    out = write_run(tmp_path / name, wells=kw.pop("wells", None), swat_nan=kw.pop("swat_nan", False))
    write_init(out, **kw)
    return ST.run_files(str(out)), out


def test_the_listing_gives_the_init_file_s_num_keywords_with_their_values(tmp_path):
    files, out = _regioned(tmp_path)
    r = ST.listing(*files)
    assert r["regions"] == [
        {"keyword": "FIPNUM", "values": [{"value": 1, "cells": 7}, {"value": 2, "cells": 4}]},
        {"keyword": "SATNUM", "values": [{"value": 1, "cells": ACTIVE}]}]              # only integer NUM per cell
    assert "regions_reason" not in r and r["files"]["INIT"]["path"] == str(out / "CASE.INIT")


def test_without_an_init_file_the_listing_says_why(tmp_path):
    r = ST.listing(*ST.run_files(str(write_run(tmp_path / "r"))))
    assert r["regions"] is None and "no CASE.INIT in" in r["regions_reason"] and "INIT" not in r["files"]
    assert r["steps"]                                                                  # the listing still answers


@pytest.mark.parametrize("kw, says", [
    ({"dims": (NX, NY, 3)}, "is for a 3 x 2 x 3 grid, the EGRID is 3 x 2 x 2"),
    ({"nactive": ACTIVE + 1}, f"has {ACTIVE + 1} active cells, the EGRID has {ACTIVE}"),
])
def test_an_init_file_for_another_grid_isn_t_read(tmp_path, kw, says):
    files, _ = _regioned(tmp_path, **kw)
    r = ST.listing(*files)
    assert r["regions"] is None and says in r["regions_reason"]
    with pytest.raises(ST.StateError, match=says):
        ST.state_slice(*files, 1, "PRESSURE", "layer", 1, ("FIPNUM", 2))


def test_a_region_slice_nulls_the_cells_outside_it_and_counts_them_apart(tmp_path):
    files, out = _regioned(tmp_path, wells=WELLS)
    whole = ST.state_slice(*files, 1, "PRESSURE", "layer", 1)
    r = ST.state_slice(*files, 1, "PRESSURE", "layer", 1, ("FIPNUM", 2))
    assert r["values"] == [[None, None, 102.0], [None, None, 105.0]]           # column I 3; (2, 2, 1) inactive
    assert r["stats"] == {"min": 102.0, "max": 105.0, "count": 2, "inactive": 1, "non_finite": 0,
                          "outside_region": 3}
    assert r["region"] == {"keyword": "FIPNUM", "value": 2, "cells_in_slice": 2}
    assert r["files"]["INIT"]["path"] == str(out / "CASE.INIT")
    assert r["connections"] == whole["connections"] != []                       # a well isn't in a region (D2)
    one = ST.state_slice(*files, 1, "PRESSURE", "layer", 1, ("FIPNUM", 1))
    assert one["values"] == [[100.0, 101.0, None], [103.0, None, None]]
    assert one["stats"]["count"] == 3 and one["stats"]["outside_region"] == 2 and one["stats"]["inactive"] == 1
    assert "region" not in whole and "outside_region" not in whole["stats"] and "INIT" not in whole["files"]


def test_a_region_slice_on_a_section_and_non_finite_values_only_inside_it(tmp_path):
    files, _ = _regioned(tmp_path, swat_nan=True)                               # SWAT NaN at global cell 0
    r = ST.state_slice(*files, 1, "SWAT", "row", 1, ("FIPNUM", 1))
    assert r["values"] == [[None, 0.25, None], [0.25, 0.25, None]]
    assert r["stats"] == {"min": 0.25, "max": 0.25, "count": 3, "inactive": 0, "non_finite": 1,
                          "outside_region": 2}
    other = ST.state_slice(*files, 1, "SWAT", "row", 1, ("FIPNUM", 2))
    assert other["stats"]["non_finite"] == 0 and other["stats"]["count"] == 2   # the NaN isn't in region 2
    assert ST.state_slice(*files, 1, "SWAT", "row", 1, ("SATNUM", 1))["stats"]["outside_region"] == 0


@pytest.mark.parametrize("text, says", [
    ("FIPNUM=2,3", "one region per slice: FIPNUM=2,3 names several values"),
    ("FIPNUM=2 3", "one region per slice"),
    ("FIPNUM", "a region is NAME=N"),
    ("=2", "a region is NAME=N"),
    ("PORV=1", "whose name ends in NUM"),
    ("FIPNUM=two", "a region value is an integer"),
])
def test_a_region_that_isn_t_one_num_keyword_and_one_value_is_refused(text, says):
    with pytest.raises(ST.StateError, match=says):
        ST.parse_region(text)


def test_the_region_text_is_read_as_one_keyword_and_value():
    assert ST.parse_region(" fipnum = 2 ") == ("FIPNUM", 2) and ST.parse_region(None) is None


@pytest.mark.parametrize("region, says", [
    (("EQLNUM", 1), "has no integer cell keyword EQLNUM; its NUM keywords are FIPNUM, SATNUM"),
    (("REALNUM", 1), "has no integer cell keyword REALNUM"),
    (("GLOBNUM", 1), "has no integer cell keyword GLOBNUM"),
    (("FIPNUM", 7), "FIPNUM in CASE.INIT holds no cell with value 7; it holds 1, 2"),
])
def test_a_region_the_init_file_doesn_t_hold_is_refused(tmp_path, region, says):
    files, _ = _regioned(tmp_path)
    with pytest.raises(ST.StateError, match=says):
        ST.state_slice(*files, 1, "PRESSURE", "layer", 1, region)


def test_a_region_without_an_init_file_or_a_slice_is_refused(cfg, run):
    rid, out = run
    with pytest.raises(ST.StateError, match="no CASE.INIT in .*: the run's region numbers are in its INIT file"):
        ST.read_workspace_state(cfg, rid, 1, "PRESSURE", "layer", 1, region="FIPNUM=1")
    with pytest.raises(ST.StateError, match="a region narrows a slice"):
        ST.read_workspace_state(cfg, rid, region="FIPNUM=1")


def test_a_region_slice_reads_one_init_array(tmp_path, monkeypatch):
    from opm.io.ecl import EclFile
    files, _ = _regioned(tmp_path)
    reads = []

    class Counting(EclFile):
        def __getitem__(self, key):
            reads.append(key)
            return super().__getitem__(key)
    monkeypatch.setattr("opm.io.ecl.EclFile", Counting)
    ST.state_slice(*files, 1, "PRESSURE", "layer", 1, ("FIPNUM", 2))
    assert [k for k in reads if k not in ("INTEHEAD", "GRIDHEAD", "ACTNUM")] == ["FIPNUM"]    # GRIDHEAD: #594
    reads.clear()
    ST.listing(*files)
    assert [k for k in reads if k not in ("INTEHEAD", "GRIDHEAD", "ACTNUM")] == ["FIPNUM", "SATNUM"]   # NUM only


def test_the_cli_gives_a_region_slice_and_refuses_with_the_reason(cfg, tmp_path, capsys):
    out = write_init(write_run(tmp_path / "run1"))
    con = db.connect(cfg.database)
    rid = _seed_run(con, _seed_deck(con), out_dir=str(out))
    con.close()
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    capsys.readouterr()
    main(["--config", str(toml), "results", "state", str(rid), "--json", "--step", "1", "--kw", "PRESSURE",
          "--layer", "1", "--region", "FIPNUM=2"])
    r = json.loads(capsys.readouterr().out)
    assert r["region"] == {"keyword": "FIPNUM", "value": 2, "cells_in_slice": 2}
    main(["--config", str(toml), "results", "state", str(rid), "--json"])
    assert json.loads(capsys.readouterr().out)["regions"][0]["keyword"] == "FIPNUM"
    with pytest.raises(SystemExit) as e:
        main(["--config", str(toml), "results", "state", str(rid), "--json", "--step", "1", "--kw", "PRESSURE",
              "--layer", "1", "--region", "FIPNUM=1,2"])
    assert e.value.code == 1 and "one region per slice" in capsys.readouterr().err


def test_the_contract_s_args_stay_as_studio_checks_them():
    """Studio checks the declared args exactly (agugun/arsnt-studio sim_state_data.ARGS): --region is found from the
    listing's regions field, as #550's and #558's fields are, so the declaration is unchanged."""
    assert contract.COMMANDS["results state"]["args"] == (
        "<run_id> --json [--step N --kw NAME (--layer K | --row J | --column I)]")


def test_a_real_opm_flow_run_s_regions(tmp_path):
    """SPE1 with FIPNUM 1 in layer K 1 and 2 below, run by OPM Flow: the regions as Flow wrote them in its INIT
    file, against the deck."""
    import shutil
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    from pathlib import Path
    from arsnt.sim.runner import run_deck
    text = (Path(__file__).parent / "data" / "spe1" / "SPE1CASE1.DATA").read_text()
    assert text.count("\nSOLUTION") == 1 and "\nREGIONS" not in text
    text = text.replace("\nSOLUTION", "\nREGIONS\nFIPNUM\n100*1 200*2 /\n\nSOLUTION")
    sched = text.index("TSTEP", text.index("SCHEDULE"))
    text = text[:sched] + "TSTEP\n31 /\nEND\n"
    deck = tmp_path / "deck" / "SPE1R.DATA"
    deck.parent.mkdir()
    deck.write_text(text)
    assert run_deck(deck, tmp_path / "out", flow)["ok"]
    files = ST.run_files(str(tmp_path / "out"))
    listing = ST.listing(*files)
    fip = next(r for r in listing["regions"] if r["keyword"] == "FIPNUM")
    assert fip["values"] == [{"value": 1, "cells": 100}, {"value": 2, "cells": 200}]
    step = max(s["index"] for s in listing["steps"])
    col = ST.state_slice(*files, step, "PRESSURE", "column", 10, ("FIPNUM", 1))
    assert col["slice"]["rows"] == "K"
    assert all(v is not None for v in col["values"][0]) and all(v is None for row in col["values"][1:] for v in row)
    assert col["stats"]["count"] == 10 and col["stats"]["outside_region"] == 20
    assert col["region"] == {"keyword": "FIPNUM", "value": 1, "cells_in_slice": 10}
    from opm.io.ecl import EGrid, ERst
    dims, actnum = ST._grid(files[1])
    assert list(dims) == [int(n) for n in EGrid(str(files[1])).dimension]           # #594: GRIDHEAD's are EGrid's
    whole = np.full(actnum.size, np.nan)                                           # #584: as opm.io reads it
    whole[actnum] = np.asarray(ERst(str(files[0]))["PRESSURE", step], dtype=float)
    layer = ST.state_slice(*files, step, "PRESSURE", "layer", 2)
    want = whole.reshape(dims[2], dims[1], dims[0])[1]
    assert [[v for v in row] for row in layer["values"]] == [[None if np.isnan(v) else float(v) for v in row]
                                                             for row in want]


# ---- #578: the geo model's QC findings that name cells or layers

def _cells(*ijk, count=None, truncated=False):
    return {"count": count or len(ijk), "ijk": [list(c) for c in ijk], "truncated": truncated}


FINDINGS = [
    {"area": "geometry", "check": "nonpositive bulk volume", "status": "fail", "detail": "2 cells",
     "affects": {"cells": _cells((1, 1, 1), (3, 2, 2))}, "observed": {"observed_value": -1.0}},
    {"area": "petrophysics", "check": "porosity range", "status": "warn", "detail": "layer 2",
     "affects": {"layers": [2]}},
    {"area": "geometry", "check": "thin cells", "status": "warn", "detail": "many",
     "affects": {"cells": _cells((2, 1, 1), count=1500, truncated=True), "layers": [1]}},
    {"area": "wells", "check": "well in grid", "status": "fail", "detail": "W1", "affects": {"wells": ["W1"]}},
    {"area": "geometry", "check": "aspect ratio", "status": "pass", "detail": "",
     "affects": {"cells": _cells((1, 2, 1))}},
    {"area": "zones", "check": "zone thickness", "status": "n/a", "detail": "no zones"},
    {"area": "geometry", "check": "dimensions", "status": "fail", "detail": "no identity"},
]


def _summary(cfg, rid, findings=FINDINGS, text=None):
    """The deck's geo version's qc_summary.json, where its QC run writes it."""
    from arsnt.core import models
    from arsnt.notebooks import runner
    con = db.connect(cfg.database)
    gv = _geo_of(cfg, rid)
    h = models.header(con, "geo", gv)
    con.close()
    folder = runner.qc_dir(cfg.file_store, h["model_name"], h["version"], kind="geo", version_id=gv)
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "qc_summary.json"
    p.write_text(text if text is not None else json.dumps({"overall": "fail", "findings": findings}))
    return p


def test_the_listing_gives_the_geo_model_s_warn_and_fail_findings_with_cells_or_layers(cfg, tmp_path):
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
    p = _summary(cfg, rid)
    qc = ST.read_workspace_state(cfg, rid)["geo"]["geo"]["qc"]
    assert qc["findings"] == [
        {"area": "geometry", "check": "nonpositive bulk volume", "status": "fail", "detail": "2 cells",
         "cells": _cells((1, 1, 1), (3, 2, 2))},
        {"area": "petrophysics", "check": "porosity range", "status": "warn", "detail": "layer 2", "layers": [2]},
        {"area": "geometry", "check": "thin cells", "status": "warn", "detail": "many",
         "cells": _cells((2, 1, 1), count=1500, truncated=True), "layers": [1]}]          # as written: 1 of 1500
    assert qc["findings_total"] == len(FINDINGS) and qc["file"]["path"] == str(p) and "sha256" not in qc["file"]


def test_a_different_actnum_doesn_t_block_the_findings(cfg, tmp_path):
    rid = _geo(cfg, tmp_path)                                   # no ACTNUM registered: every geo cell active
    _summary(cfg, rid)
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["actnum"]["same"] is False and len(g["qc"]["findings"]) == 3


def test_other_dimensions_give_no_findings(cfg, tmp_path):
    rid = _geo(cfg, tmp_path, dims=(2, 2, 2))
    _summary(cfg, rid)
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["qc"] is None
    assert g["qc_reason"] == "the dimensions differ: the geo model's QC cells aren't the run's cells"


def test_no_summary_says_so(cfg, tmp_path):
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["qc"] is None and g["qc_reason"].startswith("the geo version has no QC summary (")


def _outside(f):
    f[0]["affects"]["cells"]["ijk"][1] = [4, 1, 1]


def _layer(f):
    f[1]["affects"]["layers"] = [3]


def _shape(f):
    f[0]["affects"]["cells"] = [[1, 1, 1]]


def _count(f):
    f[0]["affects"]["cells"]["count"] = 1


@pytest.mark.parametrize("mutate, text, says", [
    (None, "{not json", "qc_summary.json can't be read as JSON"),
    (None, json.dumps({"overall": "pass"}), "qc_summary.json has no findings list"),
    (_outside, None, "finding 1 (nonpositive bulk volume) names cell (4, 1, 1), outside the 3 x 2 x 2 grid"),
    (_layer, None, "finding 2 (porosity range) names layer K 3, outside the grid's 1 to 2"),
    (_shape, None, "finding 1 (nonpositive bulk volume) lists its cells in a form Core doesn't read"),
    (_count, None, "lists its cells in a form Core doesn't read"),
])
def test_a_summary_core_can_t_read_says_why(cfg, tmp_path, mutate, text, says):
    import copy
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
    f = copy.deepcopy(FINDINGS)
    if mutate:
        mutate(f)
    _summary(cfg, rid, f, text)
    g = ST.read_workspace_state(cfg, rid)["geo"]["geo"]
    assert g["qc"] is None and says in g["qc_reason"]


def test_the_findings_are_read_and_nothing_is_written(cfg, tmp_path):
    rid = _geo(cfg, tmp_path, actnum=RUN_ACT)
    p = _summary(cfg, rid)
    before = sorted((q, q.stat().st_mtime_ns) for q in cfg.file_store.rglob("*"))
    ST.read_workspace_state(cfg, rid)
    assert sorted((q, q.stat().st_mtime_ns) for q in cfg.file_store.rglob("*")) == before and p.is_file()
    assert "geo" not in ST.read_workspace_state(cfg, rid, 0, "PRESSURE", "layer", 1)      # a slice is unchanged
