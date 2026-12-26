"""Imported grids' sections by depth, and faults on layer maps and sections (#535; G01/G02 of
agugun/arsnt-studio#98).

Unit tests on #506's hand-built 3 x 1 x 2 corner-point grid (tests/test_geo_grid_quality.py: vertical pillars 10 m
apart; layer 1 from 1000 to 1005 m, layer 2 from 1005 to 1015 m; (i 1, k 1) inactive with no thickness, (i 2, k 2)
inverted, (i 3, k 2) collapsed), then the views through Core's review app on an imported grid with a throw and FAULTS
(tests/grid_samples.py: F1 on the X face of i = 3, J 1-5, K 1-3, and again on J 1, K 1; MULTFLT 0.1)."""
import json

import numpy as np
import pytest

from arsnt.geo import review_views as views
from arsnt.geo import sections as SEC
from tests.test_geo_grid_quality import model

PORO = np.array([[[0.11, 0.12, 0.13]], [[0.21, 0.22, 0.23]]])          # [k, j, i]: a value per cell


def hand(**header):
    m = model(**header)
    m["arrays"]["PORO"] = PORO.copy()
    return m


def _spec(m, fig, **kw):
    return views.check_spec({"fig": fig, **kw}, m)


def _z(tr):
    return np.asarray(tr.z, dtype=float)


def _role(fig, role):
    return [t for t in fig.data if (t.meta or {}).get("role") == role]


# ---------------------------------------------------------------- sections by depth (D1, D2)
def test_a_section_is_drawn_by_depth_from_the_cell_geometry():
    m = hand()
    assert SEC.by_depth(m)
    fig = views.figure(_spec(m, "section", kw="PORO", cell=[1, 1], along="x"), m)
    main = fig.data[0]
    assert main.meta == {"role": "section"}
    assert list(main.x) == pytest.approx([0.0, 10.0, 20.0])                 # distance between the cell centres
    depth, z = np.asarray(main.y, dtype=float), _z(main)
    assert depth.min() > 1000.0 and depth.max() < 1015.0                     # top of (2, 1, 1) to base of (1, 1, 2)
    up, low = depth < 1005.0, depth > 1005.0
    assert np.isnan(z[up, 0]).all()                                          # (1, 1, 1): inactive, no thickness
    assert np.allclose(z[low, 0], 0.21)
    assert np.allclose(z[up, 1], 0.12) and np.isnan(z[low, 1]).all()        # (2, 1, 2): inverted, draws nothing
    assert np.allclose(z[up, 2], 0.13) and np.isnan(z[low, 2]).all()        # (3, 1, 2): collapsed, draws nothing
    assert fig.layout.yaxis.autorange == "reversed" and fig.layout.yaxis.title.text == "depth (m)"
    assert fig.layout.xaxis.title.text == "distance along row j (m)"
    assert fig.layout.title.text.endswith("by depth from the cell geometry")
    lines = [t for t in fig.data if t.type == "scatter" and t.mode == "lines"]
    assert len(lines) == 3                                                   # each layer's top and the base (D2)
    assert list(lines[0].y) == pytest.approx([1000.0, 1000.0, 1000.0])
    assert all(t.meta == {"role": "skip"} for t in lines)


def test_without_a_unit_and_without_a_geometry():
    m = hand()
    m["header"].pop("unit_system")
    fig = views.figure(_spec(m, "section", kw="PORO", cell=[1, 1], along="x"), m)
    assert fig.layout.yaxis.title.text == "depth (unit not recorded)"
    assert views.view_stats(_spec(m, "section", kw="PORO", cell=[1, 1], along="x"), m)["length_unit"] is None
    m = hand()
    m["_corner_grid"] = None                                                 # a deck-only grid: by layer index
    assert not SEC.by_depth(m)
    s = _spec(m, "section", kw="PORO", cell=[1, 1], along="x")
    fig = views.figure(s, m)
    assert fig.layout.yaxis.title.text == "layer" and list(fig.data[0].y) == [1, 2]
    assert views.view_stats(s, m)["basis"] == "by layer index (no cell geometry)"


def test_the_section_stats_locate_and_pins():
    m = hand()
    s = _spec(m, "section", kw="PORO", cell=[1, 1], along="x")
    st = views.view_stats(s, m)
    assert st["basis"] == "by depth from the cell geometry" and st["length_unit"] == "m"
    assert "faults" not in st                                                # none recorded with the version
    assert views.locate(s, m, "section", {"x": 10.2, "y": 1002.0}) == {"cell": [2, 1, 1], "kw": "PORO"}
    assert views.locate(s, m, "section", {"x": 0.0, "y": 1010.0}) == {"cell": [1, 1, 2], "kw": "PORO"}
    assert views.locate(s, m, "section", {"x": 0.0, "y": 1002.0}) == {"column": [1, 1]}     # the inactive cell
    pin = {"id": 7, "comment": "here", "anchor": {"cell": [3, 1, 1]}}
    fig = views.figure(s, m, pins=[pin])
    p = _role(fig, "pins")[0]
    assert (list(p.x), list(p.y)) == ([20.0], [pytest.approx(1002.5)])


def test_a_cell_filter_leaves_cells_out_by_depth():
    m = hand()
    m["arrays"]["SATNUM"] = np.array([[[1.0, 2.0, 2.0]], [[1.0, 2.0, 2.0]]])
    m["keywords"] = ["PORO", "SATNUM"]
    plain = views.figure(_spec(m, "section", kw="PORO", cell=[1, 1], along="x"), m)
    s = _spec(m, "section", kw="PORO", cell=[1, 1], along="x", filter={"region": {"kw": "SATNUM", "ids": [2]}})
    fig = views.figure(s, m)
    main, out = fig.data[0], _role(fig, "filtered_out")[0]
    assert (main.zmin, main.zmax) == (np.nanmin(_z(plain.data[0])), np.nanmax(_z(plain.data[0])))
    left = np.isfinite(_z(out))
    assert left[:, 0].any() and not left[:, 1:].any()                        # column i 1 (SATNUM 1) is left out
    assert np.isnan(_z(main)[:, 0]).all()


def test_a_built_model_states_its_basis_to_the_agent_only():
    from tests.test_geo_filters import model as built
    m = built()
    s = _spec(m, "section", kw="PORO", cell=[2, 2], along="x")
    assert views.summarize(s, m)["basis"] == "by depth from the model's layer depths"
    assert views.view_stats(s, m) is None                                    # served stats as before
    i = hand()
    si = _spec(i, "section", kw="PORO", cell=[1, 1], along="x")
    assert views.summarize(si, i)["basis"] == views.view_stats(si, i)["basis"] == "by depth from the cell geometry"


# ---------------------------------------------------------------- faults (D3, D4)
def faulted():
    m = hand()
    m["faults"] = [
        {"fault_name": "FX", "i1": 1, "i2": 1, "j1": 1, "j2": 1, "k1": 1, "k2": 2, "face": "X"},
        {"fault_name": "FXM", "i1": 3, "i2": 3, "j1": 1, "j2": 1, "k1": 2, "k2": 2, "face": "X-"},
        {"fault_name": "FY", "i1": 1, "i2": 2, "j1": 1, "j2": 1, "k1": 1, "k2": 1, "face": "Y"},
        {"fault_name": "FZ", "i1": 2, "i2": 2, "j1": 1, "j2": 1, "k1": 1, "k2": 1, "face": "Z"}]
    m["fault_multipliers"] = {"FX": 0.1}
    return m


def _segs(tr):
    """The polylines of a trace, separated by None, with their hover text."""
    out, cur = [], []
    for x, y, t in zip(tr.x, tr.y, tr.text):
        if x is None:
            out.append(cur)
            cur = []
        else:
            cur.append((x, y, t))
    return out


def test_faults_on_the_layer_map_are_on_their_faces_and_layers():
    m = faulted()
    fig = views.figure(_spec(m, "layer_map", kw="PORO", layer=1), m)
    f = _role(fig, "faults")[0]
    segs = {s[0][2].split(" ")[0]: [(x, y) for x, y, _ in s] for s in _segs(f)}
    assert segs["FX"] == [(1.5, 0.5), (1.5, 1.5)]                            # the +i face of (1, 1)
    assert segs["FY"] == [(1.5, 1.5), (2.5, 1.5)]                            # the +j face of (2, 1): the last of I 1-2
    assert segs["FZ"] == [(1.5, 0.5), (2.5, 0.5), (2.5, 1.5), (1.5, 1.5), (1.5, 0.5)]   # the cell's outline
    assert "FXM" not in segs                                                 # K 2 only
    texts = {t for t in f.text if t}
    assert "FX (X) · MULTFLT 0.1" in texts and "FY (Y) · MULTFLT 1, not set" in texts
    st = views.view_stats(_spec(m, "layer_map", kw="PORO", layer=1), m)
    assert st["faults"] == [{"name": "FX", "segments": 1}, {"name": "FY", "segments": 1},
                            {"name": "FZ", "segments": 1}]
    l2 = views.figure(_spec(m, "layer_map", kw="PORO", layer=2), m)
    assert {s[0][2].split(" ")[0] for s in _segs(_role(l2, "faults")[0])} == {"FX", "FXM"}
    fxm = next(s for s in _segs(_role(l2, "faults")[0]) if s[0][2].startswith("FXM"))
    assert [(x, y) for x, y, _ in fxm] == [(2.5, 0.5), (2.5, 1.5)]          # the -i face of (3, 1)
    assert not _role(views.figure(_spec(hand(), "layer_map", kw="PORO", layer=1), hand()), "faults")


def test_faults_crossing_a_section_and_those_that_dont():
    m = faulted()
    s = _spec(m, "section", kw="PORO", cell=[1, 1], along="x")
    f = _role(views.figure(s, m), "faults")[0]
    segs = {g[0][2].split(" ")[0]: [(x, y) for x, y, _ in g] for g in _segs(f)}
    assert set(segs) == {"FX", "FXM"}                                        # Y and Z faces don't cross a row
    assert segs["FX"] == [(5.0, 1000.0), (5.0, 1015.0)]                      # between i 1 and 2; K 1 top to K 2 base
    assert segs["FXM"] == [(15.0, 1005.0), (15.0, 1005.0)]                   # the collapsed (3, 1, 2): its own depths
    assert views.view_stats(s, m)["faults"] == [{"name": "FX", "segments": 1}, {"name": "FXM", "segments": 1}]
    y = _spec(m, "section", kw="PORO", cell=[2, 1], along="y")              # a column: only Y faces cross it
    fy = _role(views.figure(y, m), "faults")[0]
    assert [(x, yy) for x, yy, _ in _segs(fy)[0]] == [(0.0, 1000.0), (0.0, 1005.0)]   # one row: at its centre
    assert views.view_stats(y, m)["faults"] == [{"name": "FY", "segments": 1}]


# ---------------------------------------------------------------- through the review app
def _arr(v):
    """A figure array as plain floats: plotly sends numpy arrays as typed arrays (bdata)."""
    import base64
    if isinstance(v, dict) and "bdata" in v:
        a = np.frombuffer(base64.b64decode(v["bdata"]), dtype=v["dtype"])
        return a.reshape([int(n) for n in str(v["shape"]).split(",")]) if "shape" in v else a
    return np.asarray(v, dtype=float)


def _view(app, spec):
    st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())
    return st, json.loads(raw)


def test_an_imported_grid_with_a_throw_and_faults(cfg):
    from arsnt.geo import grid_import as gi
    from arsnt.geo.review_app import ReviewApp
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    try:
        st, res = _view(app, {"fig": "section", "kw": "PORO", "cell": [1, 2], "along": "x"})
        assert st == 200, res
        main = res["figure"]["data"][0]
        x = _arr(main["x"]).astype(float)
        assert len(x) == gs.NX and x[0] == 0.0
        assert np.diff(x) == pytest.approx(gs.DX, rel=0.02)                  # centres ~DX apart, pillars leaning
        assert res["stats"]["basis"] == "by depth from the cell geometry" and res["stats"]["length_unit"] == "m"
        assert res["stats"]["faults"] == [{"name": "F1", "segments": 1}]     # the J 1-5 record; the J 1 one isn't on row 2
        f = next(t for t in res["figure"]["data"] if (t.get("meta") or {}).get("role") == "faults")
        assert f["x"][0] == pytest.approx((x[2] + x[3]) / 2)                 # between i 3 and i 4
        assert f["y"][0] == pytest.approx(gs.surface(2.5, 0, False), abs=1.0)   # top of (3, 2, 1), mean of its corners
        assert "MULTFLT 0.1" in f["text"][0]
        d = app.data(r["version_id"])
        # the throw shows as it is: cell (4, 2, 1) starts THROW deeper than (3, 2, 1) ends its top
        z = _arr(main["z"]).astype(float)
        depth = _arr(main["y"]).astype(float)
        first = [depth[np.isfinite(z[:, c])].min() for c in (2, 3)]
        assert first[1] - first[0] == pytest.approx(gs.THROW + gs.DIP * gs.DX, abs=1.5)
        c = 3
        k = int(np.argmax(np.isfinite(z[:, c])))
        assert z[k, c] == pytest.approx(float(d["arrays"]["PORO"][0, 1, 3]))
        loc = json.loads(app.handle("POST", "/api/locate", {"host": ""}, json.dumps(
            {"spec": res["spec"], "role": "section", "point": {"x": float(x[3]), "y": float(depth[k]) + 0.5}}
        ).encode())[2])
        assert loc["anchor"]["cell"] == [4, 2, 1], loc
        st, lm = _view(app, {"fig": "layer_map", "kw": "PORO", "layer": 1})
        assert st == 200 and lm["stats"]["faults"] == [{"name": "F1", "segments": 2}]
        assert any((t.get("meta") or {}).get("role") == "faults" for t in lm["figure"]["data"])
        st, l3 = _view(app, {"fig": "layer_map", "kw": "PORO", "layer": 3})
        assert l3["stats"]["faults"] == [{"name": "F1", "segments": 1}]
        st, sy = _view(app, {"fig": "section", "kw": "PORO", "cell": [1, 1], "along": "y"})
        assert st == 200 and sy["stats"]["faults"] == []                     # X faces don't cross a column
    finally:
        app.con.close()
