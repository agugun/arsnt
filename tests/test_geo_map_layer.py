"""An imported grid's layer map in map coordinates (#540; D5 of #535, G01 of agugun/arsnt-studio#98).

Unit tests on Core's synthetic rotated corner-point grid (tests/grid_samples.py: 6 x 5 x 3, i axis 30 degrees from
east, leaning pillars, a throw between i 3 and i 4, cells (1, 1, 3) and (2, 1, 3) inactive, FAULTS F1 on the X face
of i 3) read as load_db_only gives it, then through Core's review app."""
import json

import numpy as np
import pandas as pd
import pytest

from arsnt.geo import review_views as views
from arsnt.geo import sections as SEC
from arsnt.geo.cells import CornerGrid
from tests import grid_samples as gs

NX, NY, NZ = gs.NX, gs.NY, gs.NZ


def rotated(**extra):
    coord, zcorn, act, poro, permx, satnum = gs.arrays()
    cg = CornerGrid(NX, NY, NZ, coord, zcorn, act)
    shape = (NZ, NY, NX)
    arrays = {"ACTNUM": act.reshape(shape).astype(float), "PORO": poro.reshape(shape),
              "PERMX": permx.reshape(shape), "SATNUM": satnum.reshape(shape).astype(float)}
    return {"model_name": "R", "version_id": 1, "version": 1, "nx": NX, "ny": NY, "nz": NZ, "arrays": arrays,
            "keywords": ["PERMX", "PORO", "SATNUM"], "layer_depths": None, "areal": None, "db_only": True,
            "header": {"unit_system": "METRIC", "status": "qc_ready"}, "spec": {"surfaces": [], "layers": []},
            "contacts": [], "zones": [], "findings": [], "files": [],
            "tops": pd.DataFrame(columns=["well_name", "surface", "x", "y", "tvd"]),
            "logs": pd.DataFrame(columns=["well_name", "tvd", "phi", "perm", "vsh"]),
            "upscaled": pd.DataFrame(columns=["well_name", "layer", "phi", "perm", "ntg"]),
            "faults": [{"fault_name": "F1", "i1": 3, "i2": 3, "j1": 1, "j2": 5, "k1": 1, "k2": 3, "face": "X"},
                       {"fault_name": "FZ", "i1": 2, "i2": 2, "j1": 2, "j2": 2, "k1": 1, "k2": 1, "face": "Z"}],
            "fault_multipliers": {"F1": 0.1}, "_corner_grid": cg, **extra}


def _spec(m, **kw):
    return views.check_spec({"fig": "layer_map", **kw}, m)


def _role(fig, role):
    return [t for t in fig.data if (t.meta or {}).get("role") == role]


def _top_corner(i, j, k, jp, ip):
    """A top corner of cell (i, j, k), 1-based, as the sample grid makes it: on its leaning pillar at that depth."""
    east = i - 1 >= 3
    z = gs.surface(i - 1 + ip, k - 1, east)
    x, y = gs.node_xy(i - 1 + ip, j - 1 + jp)
    t = (z - (gs.TOP - 50.0)) / 250.0
    return x + 5.0 * t, y + 3.0 * t


# ---------------------------------------------------------------- the spec (D2)
def test_map_axes_are_offered_only_with_a_corner_point_geometry():
    m = rotated()
    assert views.meta(m)["layer_map_axes"] == ["index", "map"]
    assert _spec(m, layer=2) == {"fig": "layer_map", "version_id": 1, "kw": "PORO", "log": False, "layer": 2}
    assert _spec(m, layer=2, axes="map")["axes"] == "map"
    with pytest.raises(Exception, match="axes 'globe'"):
        _spec(m, axes="globe")
    deck = rotated(_corner_grid=None)
    assert views.meta(deck)["layer_map_axes"] == ["index"]
    with pytest.raises(Exception, match="corner-point geometry of an imported grid"):
        _spec(deck, axes="map")
    from tests.test_geo_filters import model as built
    with pytest.raises(Exception, match="not available"):
        _spec(built(), axes="map")


# ---------------------------------------------------------------- the mesh (D1, D3)
def test_each_cell_is_its_top_face_in_map_coordinates_with_its_own_value():
    m = rotated()
    fig = views.figure(_spec(m, layer=1, axes="map"), m)
    mesh = fig.data[0]
    assert mesh.type == "mesh3d" and mesh.meta == {"role": "layer"} and mesh.intensitymode == "cell"
    assert len(mesh.x) == 4 * NX * NY and len(mesh.i) == 2 * NX * NY          # every cell of layer 1 is active
    assert set(np.asarray(mesh.z)) == {0.0}
    x, y = np.asarray(mesh.x), np.asarray(mesh.y)
    tri = np.column_stack([mesh.i, mesh.j, mesh.k])
    inten = np.asarray(mesh.intensity)
    poro = m["arrays"]["PORO"][0]
    for n, (jj, ii) in enumerate(np.argwhere(np.ones((NY, NX), bool))):        # cell order: row by row
        for t in (2 * n, 2 * n + 1):
            assert inten[t] == pytest.approx(poro[jj, ii])
        want = [_top_corner(ii + 1, jj + 1, 1, jp, ip) for jp, ip in SEC.QUAD]
        got = list(zip(x[4 * n:4 * n + 4], y[4 * n:4 * n + 4]))
        assert got == [pytest.approx(w) for w in want]
        assert set(tri[2 * n]) | set(tri[2 * n + 1]) == set(range(4 * n, 4 * n + 4))
    assert (mesh.cmin, mesh.cmax) == (pytest.approx(poro.min()), pytest.approx(poro.max()))
    sc = fig.layout.scene
    assert sc.xaxis.title.text == "x (m)" and sc.yaxis.title.text == "y (m)" and sc.aspectmode == "data"
    assert sc.camera.projection.type == "orthographic" and sc.zaxis.visible is False
    assert fig.layout.title.text.endswith("in map coordinates")


def test_inactive_cells_are_not_drawn_and_the_active_map_draws_them_all():
    m = rotated()
    mesh = views.figure(_spec(m, layer=3, axes="map"), m).data[0]
    assert len(mesh.i) == 2 * (NX * NY - 2)                                   # (1, 1, 3) and (2, 1, 3)
    act = views.figure(_spec(m, kw="ACTIVE", layer=3, axes="map"), m).data[0]
    assert len(act.i) == 2 * NX * NY and act.colorbar.ticktext == ("inactive", "active")


def test_regions_get_one_colour_per_id_and_log_keywords_log10():
    m = rotated()
    sat = views.figure(_spec(m, kw="SATNUM", layer=1, axes="map"), m).data[0]
    assert sat.colorbar.tickvals == (1.0, 2.0) and (sat.cmin, sat.cmax) == (0.5, 2.5)
    assert "SATNUM %{intensity:.0f}" in sat.hovertemplate
    perm = views.figure(_spec(m, kw="PERMX", layer=1, axes="map"), m).data[0]
    assert perm.colorbar.title.text == "log10 PERMX"
    assert max(perm.intensity) == pytest.approx(np.log10(m["arrays"]["PERMX"][0].max()))


def test_a_mapaxes_grid_is_placed_in_map_coordinates(tmp_path):
    m = rotated()
    mesh = views.figure(_spec(m, layer=1, axes="map"), m).data[0]
    assert min(mesh.x) > gs.ORIGIN[0] - 1000 and min(mesh.y) > gs.ORIGIN[1] - 10    # map coordinates, not indices
    p = gs.write_grdecl(tmp_path, mapaxes=True)[0]                 # GRIDUNIT without MAP: local axes, MAPAXES applies
    cg = CornerGrid.from_grdecl(p)
    lm = rotated(_corner_grid=cg)
    assert np.allclose(SEC.top_corners(lm), cg.corners()[:, :, :, 0, :, :, :2])


def test_the_cell_filter_draws_left_out_cells_in_grey():
    m = rotated()
    s = _spec(m, layer=1, axes="map", filter={"region": {"kw": "SATNUM", "ids": [2]}})
    fig = views.figure(s, m)
    main, out = fig.data[0], _role(fig, "filtered_out")[0]
    assert len(main.i) == len(out.i) == NX * NY                               # half each: SATNUM 2 is i 4-6
    assert out.color == views.LEFT_OUT_COLOUR
    poro = m["arrays"]["PORO"][0]
    assert (main.cmin, main.cmax) == (pytest.approx(poro.min()), pytest.approx(poro.max()))  # the whole picture


# ---------------------------------------------------------------- faults, clicks, stats (D4-D6)
def test_faults_run_along_the_faces_shared_top_edges():
    m = rotated()
    f = _role(views.figure(_spec(m, layer=1, axes="map"), m), "faults")[0]
    assert f.type == "scatter3d" and f.mode == "lines"
    segs, cur = [], []
    for x, y, t in zip(f.x, f.y, f.text):
        if x is None:
            segs.append(cur)
            cur = []
        else:
            cur.append((x, y, t))
    f1 = [s for s in segs if s[0][2].startswith("F1")]
    assert len(f1) == NY
    for j, s in enumerate(f1, start=1):                                       # the +i edge of (3, j, 1)
        assert [(a, b) for a, b, _ in s] == [pytest.approx(_top_corner(3, j, 1, 0, 1)),
                                             pytest.approx(_top_corner(3, j, 1, 1, 1))]
    assert f1[0][0][2] == "F1 (X) · MULTFLT 0.1"
    fz = [s for s in segs if s[0][2].startswith("FZ")]
    assert len(fz) == 1 and len(fz[0]) == 5 and fz[0][0][:2] == fz[0][-1][:2]  # the top face's outline, closed
    st = views.view_stats(_spec(m, layer=1, axes="map"), m)
    assert st == {"axes": "map", "length_unit": "m",
                  "faults": [{"name": "F1", "segments": 1}, {"name": "FZ", "segments": 1}]}
    assert views.view_stats(_spec(m, layer=2, axes="map"), m)["faults"] == [{"name": "F1", "segments": 1}]


def test_a_click_gives_the_cell_under_the_point():
    m = rotated()
    s = _spec(m, layer=2, axes="map")
    x, y = SEC.cell_centre_xy(m, 2, 4, 2)                                    # cell (5, 3, 2)
    assert views.locate(s, m, "layer", {"x": x, "y": y}) == {"cell": [5, 3, 2], "kw": "PORO"}
    assert views.locate(s, m, "layer", {"x": gs.ORIGIN[0] - 5000, "y": gs.ORIGIN[1]}) == {}
    s3 = _spec(m, layer=3, axes="map")
    x, y = SEC.cell_centre_xy(m, 3, 0, 0)                                    # inactive (1, 1, 3): not drawn
    assert views.locate(s3, m, "layer", {"x": x, "y": y}) == {}
    sf = _spec(m, layer=1, axes="map", filter={"region": {"kw": "SATNUM", "ids": [2]}})
    x, y = SEC.cell_centre_xy(m, 1, 0, 0)                                    # left out: still a cell
    assert views.locate(sf, m, "filtered_out", {"x": x, "y": y}) == {"cell": [1, 1, 1], "kw": "PORO"}
    assert views.locate(s, m, "faults", {"x": x, "y": y}) == {}


def test_pins_sit_at_the_cell_centre_and_index_maps_are_unchanged():
    m = rotated()
    pin = {"id": 4, "comment": "look", "anchor": {"cell": [2, 2, 1]}}
    p = _role(views.figure(_spec(m, layer=1, axes="map"), m, pins=[pin]), "pins")[0]
    assert (p.x[0], p.y[0]) == pytest.approx(SEC.cell_centre_xy(m, 1, 1, 1))
    idx = views.figure(_spec(m, layer=1), m)
    assert idx.data[0].type == "heatmap" and "axes" not in views.view_stats(_spec(m, layer=1), m)
    assert "in map coordinates" in views.summarize(_spec(m, layer=1, axes="map"), m)["shows"]


# ---------------------------------------------------------------- through the review app
def test_an_imported_grid_through_the_app(cfg):
    from arsnt.geo import grid_import as gi
    from arsnt.geo.review_app import ReviewApp
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    try:
        meta = json.loads(app.handle("GET", f"/api/meta?version_id={r['version_id']}", {"host": ""})[2])
        assert meta["layer_map_axes"] == ["index", "map"]
        spec = {"fig": "layer_map", "kw": "PORO", "layer": 1, "axes": "map"}
        st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())
        res = json.loads(raw)
        assert st == 200, res
        assert res["spec"]["axes"] == "map" and res["figure"]["data"][0]["type"] == "mesh3d"
        assert res["stats"] == {"axes": "map", "length_unit": "m", "faults": [{"name": "F1", "segments": 2}]}
        d = app.data(r["version_id"])
        x, y = SEC.cell_centre_xy(d, 1, 3, 1)
        body = {"spec": res["spec"], "role": "layer", "point": {"x": x, "y": y}}
        loc = json.loads(app.handle("POST", "/api/locate", {"host": ""}, json.dumps(body).encode())[2])
        assert loc["anchor"] == {"cell": [4, 2, 1], "kw": "PORO"}, loc
    finally:
        app.con.close()
