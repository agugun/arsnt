"""Large-grid reads for an imported grid's review (#544): the vectorised parser, the derived binary copies (one per
cell array and one per grid file, named by the source's sha256), the bounded review cache, and answers that don't
depend on any of them."""
from __future__ import annotations

import json
import shutil

import numpy as np
import pytest

from arsnt.geo import array_cache as AC
from arsnt.validators import _util as U

# ---------------------------------------------------------------- D3: the parser


CASES = [
    "PORO\n 0.1 0.2 0.3\n/\n",
    "-- a comment\nPORO -- the keyword\n 3*0.25 0.1 -- trailing\n 2*1 0.5e-1 -1.5E+2 +4 .5\n/\n",
    "SATNUM\n 1 1 2 2\n 4*3 /\n 9 9 9\n",                       # data after '/' is not read
    "1 2 3\n 4 5\n",                                               # no keyword, no '/'
    "PERMX\n 10 20 PERMY 30\n 40\n/\n",                             # a keyword token ends its line
    "NTG\n 0.1\t0.2\t\t0.3\n\n\n 0.4\n/\n",                          # tabs and blank lines
    "PORO\n/\n",                                                    # nothing
    "",
]


@pytest.mark.parametrize("text", CASES)
def test_the_vectorised_parser_gives_parse_arrays_values(text):
    want = np.asarray(U.parse_array(text), dtype=float)
    got = U.parse_cells(text)
    assert got.dtype == np.float64 and np.array_equal(got, want)


def test_random_arrays_with_repeats_and_comments():
    rng = np.random.default_rng(544)
    for _ in range(20):
        toks = []
        for v in rng.random(400) * 10.0 ** rng.integers(-3, 4, 400):
            r = int(rng.integers(0, 4))
            toks.append(f"{r + 1}*{float(v)!r}" if r == 3 else repr(float(v)))
        lines = [" ".join(toks[i:i + 7]) + (" -- note" if i % 21 == 0 else "") for i in range(0, len(toks), 7)]
        text = "-- exported\nPORO\n" + "\n".join(lines) + "\n/\n"
        assert np.array_equal(U.parse_cells(text), np.asarray(U.parse_array(text), dtype=float))


@pytest.mark.parametrize("bad", ["PORO\n 0.1 0.2.3 /\n", "PORO\n 3* 0.1 /\n", "PORO\n 1.0D0 /\n", "PORO\n 1_0 /\n"])
def test_what_it_doesnt_understand_is_parse_arrays_answer(bad):
    try:
        want = np.asarray(U.parse_array(bad), dtype=float)
    except ValueError:
        with pytest.raises(ValueError):
            U.parse_cells(bad)
        return
    assert np.array_equal(U.parse_cells(bad), want)


def test_read_array_is_unchanged(tmp_path):
    p = tmp_path / "PORO.INC"
    p.write_text(CASES[1])
    assert U.read_array(p) == U.parse_array(CASES[1])
    assert isinstance(U.read_array(p), list)


# ---------------------------------------------------------------- D6: the cell array copy


def _file(tmp_path, text):
    from arsnt.core.files import sha256_of
    p = tmp_path / "src" / "PORO.INC"
    p.parent.mkdir(exist_ok=True)
    p.write_text(text)
    return p, sha256_of(p)


def test_a_copy_is_written_once_and_memory_mapped_after(tmp_path, monkeypatch):
    p, sha = _file(tmp_path, "PORO\n 4*0.2 0.3\n/\n")
    cache = tmp_path / "cache"
    a = AC.cells(p, sha, cache)
    assert (cache / f"{sha}.npy").is_file() and a.tolist() == [0.2] * 4 + [0.3]
    calls = []
    monkeypatch.setattr(AC, "read_cells", lambda path: calls.append(path) or U.read_cells(path))
    b = AC.cells(p, sha, cache)
    assert calls == [] and isinstance(b, np.memmap) and not b.flags.writeable
    assert np.array_equal(a, b)


def test_a_new_file_gets_its_own_copy_and_a_bad_copy_is_rebuilt(tmp_path):
    cache = tmp_path / "cache"
    p, sha = _file(tmp_path, "PORO\n 0.1 0.2\n/\n")
    AC.cells(p, sha, cache)
    p2, sha2 = _file(tmp_path, "PORO\n 0.5 0.6\n/\n")             # edited: a new hash, a new copy
    assert sha2 != sha and AC.cells(p2, sha2, cache).tolist() == [0.5, 0.6]
    assert {f.name for f in cache.iterdir()} == {f"{sha}.npy", f"{sha2}.npy"}
    (cache / f"{sha2}.npy").write_bytes(b"not a numpy file")       # corrupt
    assert AC.cells(p2, sha2, cache).tolist() == [0.5, 0.6]
    np.save(cache / f"{sha2}.npy", np.zeros((2, 2)))                # the wrong shape
    assert AC.cells(p2, sha2, cache).tolist() == [0.5, 0.6]
    np.save(cache / f"{sha2}.npy", np.zeros(2, dtype=np.int32))     # the wrong type
    assert AC.cells(p2, sha2, cache).tolist() == [0.5, 0.6]


def test_without_a_writable_cache_the_values_are_parsed(tmp_path):
    p, sha = _file(tmp_path, "PORO\n 0.1 0.2\n/\n")
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the folder would be")
    assert AC.cells(p, sha, blocked / "cache").tolist() == [0.1, 0.2]
    assert AC.cells(p, sha, None).tolist() == [0.1, 0.2]
    assert AC.cells(p, "not-a-hash", tmp_path / "c").tolist() == [0.1, 0.2] and not (tmp_path / "c").exists()


# ---------------------------------------------------------------- D6: the grid copy


def test_the_grid_copy_builds_the_same_corner_grid(tmp_path):
    from arsnt.core.files import sha256_of
    from arsnt.geo.cells import CornerGrid
    from tests import grid_samples as gs
    for mapaxes in (False, True):
        g = gs.write_grdecl(tmp_path / f"g{mapaxes}", props_apart=False, mapaxes=mapaxes)[0]
        sha, cache = sha256_of(g), tmp_path / "cache"
        want = CornerGrid.from_grdecl(g)
        first = AC.grid(g, sha, cache)
        assert (cache / f"{sha}.grid.npz").is_file()
        again = AC.grid(g, sha, cache)
        for cg in (first, again):
            assert (cg.nx, cg.ny, cg.nz) == (want.nx, want.ny, want.nz)
            assert np.array_equal(cg.pillars, want.pillars) and np.array_equal(cg.zc, want.zc)
            assert np.array_equal(cg.actnum, want.actnum) and cg._map_coords == want._map_coords
            assert np.array_equal(cg.corners(), want.corners())
            assert cg.to_grid_xy(452100.0, 6780100.0) == want.to_grid_xy(452100.0, 6780100.0)
        (cache / f"{sha}.grid.npz").write_bytes(b"corrupt")
        assert np.array_equal(AC.grid(g, sha, cache).zc, want.zc)


# ---------------------------------------------------------------- the review, with and without the copies


VIEWS = [
    {"fig": "layer_map", "kw": "PORO", "layer": 1},
    {"fig": "layer_map", "kw": "PORO", "layer": 1, "axes": "map"},
    {"fig": "layer_map", "kw": "SATNUM", "layer": 3, "filter": {"region": {"kw": "SATNUM", "ids": [2]}}},
    {"fig": "layer_map", "kw": "DEPTH", "layer": 2},
    {"fig": "section", "kw": "PERMX", "cell": [2, 3], "along": "y"},
    {"fig": "distributions", "kw": "PORO"},
    {"fig": "volumes", "by": "layer"},
    {"fig": "grid_quality"},
    {"fig": "profile", "kw": "PORO", "column": [4, 2]},
    {"fig": "cells", "limit": 50},
    {"fig": "property_stats"},
]


def _answers(app, vid):
    out = {"meta": json.dumps(app.meta(vid), sort_keys=True, default=str)}
    for spec in VIEWS:
        st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": {**spec, "version_id": vid}})
                                .encode())
        assert st == 200, (spec, raw[:300])
        out[json.dumps(spec)] = raw
    return out


def _imported(cfg, name="Imported"):
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / name.lower()), name=name)
    assert r["ok"], r
    return r["version_id"]


def test_answers_are_the_same_with_and_without_the_copies(cfg, monkeypatch):
    from arsnt.geo.review_app import ReviewApp
    vid = _imported(cfg)
    cache = AC.folder(cfg.file_store)
    app = ReviewApp(cfg, vid, token="T")                        # writes the copies
    first = _answers(app, vid)
    app.con.close()
    names = sorted(f.name for f in cache.iterdir())
    assert any(n.endswith(".grid.npz") for n in names) and sum(n.endswith(".npy") for n in names) >= 2
    reads = []
    monkeypatch.setattr(AC, "read_cells", lambda p: reads.append(p) or U.read_cells(p))
    from arsnt.geo import cells
    monkeypatch.setattr(cells.CornerGrid, "from_grdecl", classmethod(lambda c, p: reads.append(p) or 1 / 0))
    app = ReviewApp(cfg, vid, token="T")                        # reads the copies only
    assert _answers(app, vid) == first and reads == []
    app.con.close()
    monkeypatch.undo()
    shutil.rmtree(cache)                                        # no copies: parsed again, the same answers
    app = ReviewApp(cfg, vid, token="T")
    assert _answers(app, vid) == first
    app.con.close()
    monkeypatch.setattr(AC, "folder", lambda fs: None)          # no cache at all
    app = ReviewApp(cfg, vid, token="T")
    assert _answers(app, vid) == first
    app.con.close()


def test_a_changed_file_is_still_left_out_at_open(cfg):
    from arsnt.core import models
    from arsnt.geo import review_views as V
    from arsnt.geo.review_app import ReviewApp
    vid = _imported(cfg)
    app = ReviewApp(cfg, vid, token="T")
    assert "PORO" in app.meta(vid)["keywords"]
    app.con.close()
    from arsnt.core import db
    con = db.connect(cfg.database)
    p = con.execute("SELECT f.path FROM geo_properties g JOIN files f ON f.id = g.file_id WHERE g.version_id = ? "
                    "AND g.keyword = 'PORO'", (vid,)).fetchone()["path"]
    with open(p, "a") as f:
        f.write("-- edited after import\n")
    d = V.load_version(cfg, con, vid)
    assert "PORO" not in d["arrays"] and "PORO" not in d["keywords"] and "PERMX" in d["keywords"]
    assert models.header(con, "geo", vid)
    con.close()


# ---------------------------------------------------------------- D4: the bounded cache


def test_the_review_cache_keeps_the_versions_in_use(cfg):
    from arsnt.geo.review_app import ReviewApp
    v1 = _imported(cfg)
    v2 = _imported(cfg)
    v3 = _imported(cfg)
    assert len({v1, v2, v3}) == 3
    app = ReviewApp(cfg, v1, token="T")
    try:
        app.data(v2)
        assert set(app._cache) == {v1, v2}
        app.data(v3)                                            # another version: v2's arrays are let go
        assert set(app._cache) == {v1, v3}
        st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps(
            {"spec": {"fig": "diff_map", "kw": "PORO", "layer": 1, "version_id": v2, "base_version_id": v3}}).encode())
        assert st == 200, raw[:300]
        assert set(app._cache) == {v1, v2, v3}                  # a comparison holds both of its versions
        app.data(v2)
        app.data(v1)
        assert {v1, v2} <= set(app._cache)
    finally:
        app.con.close()


def test_listing_the_views_needs_no_geometry_and_agrees_with_it(cfg, monkeypatch):
    from arsnt.core import db
    from arsnt.geo import grid_quality as GQ
    from arsnt.geo import review_views as V
    from arsnt.geo import volumes as VOL
    vid = _imported(cfg)
    con = db.connect(cfg.database)
    d = V.load_version(cfg, con, vid)
    monkeypatch.setattr(VOL, "cell_geometry", lambda data: 1 / 0)
    monkeypatch.setattr(VOL, "cell_bulk", lambda data: 1 / 0)
    figs, geo, groups = V.figs(d), V.geometry_keywords(d), V.volume_groups(d)
    assert {"volumes", "grid_quality", "profile"} <= set(figs) and geo and groups
    monkeypatch.undo()
    assert VOL.cell_bulk(d) is not None and GQ.geometry(d) is not None   # what the listing promised
    assert np.shape(VOL.cell_bulk(d)) == (d["nz"], d["ny"], d["nx"])
    assert all(np.shape(v) == np.shape(VOL.cell_bulk(d)) for v in GQ.geometry(d).values())
    con.close()
