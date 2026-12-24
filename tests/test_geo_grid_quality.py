"""Grid quality distributions, geometry flags and geometry layer maps (#506; G09 and rule Geo.GRID of
agugun/arsnt-studio#98).

Unit tests on a hand-built corner-point grid with known geometry, then the views through Core's review app on an
imported corner-point grid (tests/grid_samples.py) and on a built model."""
import json

import numpy as np
import pandas as pd
import pytest

from arsnt.geo import grid_quality as GQ
from arsnt.geo import review_views as views
from arsnt.geo.cells import CornerGrid
from arsnt.geo.review_app import ReviewApp
from arsnt.notebooks import geo_import_qc_lib as iq

NX, NY, NZ, DX, DY = 3, 1, 2, 10.0, 20.0


def corner_grid():
    """3 x 1 x 2 cells of 10 x 20 m on vertical pillars; layer 1 from 1000 to 1005 m, layer 2 from 1005 to 1015 m,
    except: (i 1, k 1) has no thickness and is inactive (a pinch-out); (i 2, k 2) is inverted (base 1003 above top
    1005); (i 3, k 2) is collapsed (no thickness, active)."""
    coord = []
    for j in range(NY + 1):
        for i in range(NX + 1):
            coord += [i * DX, j * DY, 900.0, i * DX, j * DY, 1100.0]
    z = np.zeros((2 * NZ, 2 * NY, 2 * NX))
    top, base = {0: 1000.0, 1: 1005.0}, {0: 1005.0, 1: 1015.0}
    for k in range(NZ):
        for i in range(NX):
            t, b = top[k], base[k]
            if (i, k) == (0, 0):
                b = t
            if (i, k) == (1, 1):
                b = 1003.0
            if (i, k) == (2, 1):
                b = t
            z[2 * k, :, 2 * i:2 * i + 2] = t
            z[2 * k + 1, :, 2 * i:2 * i + 2] = b
    act = np.ones((NZ, NY, NX), dtype=int)
    act[0, 0, 0] = 0
    return CornerGrid(NX, NY, NZ, coord, z.ravel(), act.ravel())


def model(**header):
    cg = corner_grid()
    arrays = {"ACTNUM": cg.actnum.astype(float), "PORO": np.full((NZ, NY, NX), 0.2)}
    return {"model_name": "M", "version_id": 1, "version": 1, "nx": NX, "ny": NY, "nz": NZ, "arrays": arrays,
            "keywords": ["PORO"], "layer_depths": None, "areal": None, "db_only": True,
            "header": {"unit_system": "METRIC", "status": "qc_ready", **header},
            "spec": {"surfaces": [], "layers": []}, "contacts": [], "zones": [], "findings": [], "files": [],
            "tops": pd.DataFrame(columns=["well_name", "surface", "x", "y", "tvd"]),
            "logs": pd.DataFrame(columns=["well_name", "tvd", "phi", "perm", "vsh"]),
            "upscaled": pd.DataFrame(columns=["well_name", "layer", "phi", "perm", "ntg"]),
            "_corner_grid": cg}             # as load_db_only gives it, with the grid already read


def _flags(t):
    return {f["flag"]: (f["count"], [c for c in (f["cells"] or {}).get("ijk", [])]) for f in t["flags"]}


def test_geometry_of_the_hand_built_grid():
    g = GQ.geometry(model())
    assert g["dx"] == pytest.approx(np.full((NZ, NY, NX), DX)) and g["dy"] == pytest.approx(np.full((NZ, NY, NX), DY))
    assert g["dz"][:, 0, :].tolist() == [[0.0, 5.0, 5.0], [10.0, -2.0, 0.0]]
    assert g["depth"][1, 0, 0] == pytest.approx(1010.0)
    assert g["bulk_volume"][:, 0, :] == pytest.approx(np.array([[0, 1000, 1000], [2000, 400, 0]]))   # unsigned
    hv = g["aspect_hv"][:, 0, :]
    assert hv[0, 1] == 4.0 and hv[1, 0] == 2.0 and hv[1, 1] == 10.0 and np.isnan(hv[1, 2]) and np.isnan(hv[0, 0])
    assert np.all(g["aspect_lateral"] == 2.0)


def test_flags_use_existing_limits_and_keep_the_pinch_out_apart():
    f = _flags(GQ.stats(model(), "dz"))
    assert f["inverted"] == (1, [[2, 1, 2]])
    assert f["collapsed"] == (1, [[3, 1, 2]])
    assert f["nonpositive_volume"] == (1, [[3, 1, 2]])                 # the inverted cell's hexahedron isn't negative
    assert f["inactive_pinched"] == (1, [[1, 1, 1]])                   # inactive: counted apart, not as invalid
    assert "below_pinch" not in f and "below_minpv" not in f           # the version records neither (D3)


def test_pinch_and_minpv_are_counted_as_information_where_the_version_has_them():
    t = GQ.stats(model(pinch_threshold=3.0, minpv=100.0), "dz")
    f = _flags(t)
    assert f["below_pinch"] == (2, [[2, 1, 2], [3, 1, 2]])             # |DZ| 2 and 0 below 3
    assert f["below_minpv"] == (2, [[2, 1, 2], [3, 1, 2]])             # pore volume 80 and 0 below 100
    assert all(x.get("information") for x in t["flags"] if x["flag"].startswith("below_"))


def test_statistics_are_500s_by_cell_and_an_undefined_ratio_is_said():
    t = GQ.stats(model(), "aspect_hv")
    st = t["stats"]
    assert (st["count"], st["inactive"], st["undefined"]) == (4, 1, 1) and "missing" not in st
    assert (st["min"], st["max"]) == (2.0, 10.0) and st["P50"] == pytest.approx(np.percentile([4, 4, 2, 10], 50))
    assert t["unit"] is None and t["label"].startswith("aspect ratio")
    d = GQ.stats(model(), "dz")
    assert d["unit"] == "m" and sum(d["bins"]["counts"]) == 5 and d["stats"]["count"] == 5
    assert GQ.stats({**model(), "header": {"unit_system": "FIELD"}}, "bulk_volume")["unit"] == "ft3"


def test_the_flags_agree_with_the_import_qc_findings():
    cg = corner_grid()
    found = {f["check"]: f for f in iq.grid_checks({"grid": cg, "unit_system": "METRIC", "arrays": {}})}
    f = _flags(GQ.stats(model(), "dz"))
    for check, flag in (("Layers increase with depth (k down)", "inverted"), ("No collapsed active cells", "collapsed")):
        assert found[check]["affects"]["cells"]["count"] == f[flag][0]
        assert found[check]["affects"]["cells"]["ijk"] == f[flag][1]


def test_no_geometry_no_view():
    flat = {**model(), "_corner_grid": None}
    flat.pop("_geometry", None)
    assert GQ.geometry(flat) is None and views.geometry_keywords(flat) == [] and "grid_quality" not in views.figs(flat)
    m = model()
    assert "grid_quality" in views.figs(m) and views.geometry_keywords(m) == ["DZ", "DEPTH", "BULK_VOLUME", "ACTIVE"]
    assert views.check_spec({"fig": "grid_quality"}, m) == {"fig": "grid_quality", "version_id": 1,
                                                            "metric": "bulk_volume"}
    with pytest.raises(Exception, match="not one of"):
        views.check_spec({"fig": "grid_quality", "metric": "skewness"}, m)                 # D2: none


# ---------------------------------------------------------------- through the review app
def _view(app, spec):
    st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())
    return st, json.loads(raw)


@pytest.fixture
def imported(cfg):
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    yield app, r
    app.con.close()


def test_an_imported_grid_offers_grid_quality_and_geometry_maps(imported):
    from tests import grid_samples as gs
    app, r = imported
    vid = r["version_id"]
    m = json.loads(app.handle("GET", f"/api/meta?version_id={vid}", {"host": ""})[2])
    assert "grid_quality" in m["views"] and m["geometry_keywords"] == ["DZ", "DEPTH", "BULK_VOLUME", "ACTIVE"]
    assert m["grid_quality"]["metrics"] == list(GQ.METRICS) and m["grid_quality"]["units"]["dz"] == "m"
    assert "DZ" not in m["keywords"]                                    # the property keywords are unchanged
    st, res = _view(app, {"fig": "grid_quality", "metric": "dz"})
    assert st == 200, res
    assert res["stats"]["stats"]["count"] == 88 and res["stats"]["stats"]["inactive"] == 2
    assert res["stats"]["stats"]["min"] == pytest.approx(gs.DZ) and res["stats"]["stats"]["max"] == pytest.approx(gs.DZ)
    assert {f["flag"]: f["count"] for f in res["stats"]["flags"]} == {"nonpositive_volume": 0, "inverted": 0,
                                                                     "collapsed": 0, "inactive_pinched": 0}
    assert [t["type"] for t in res["figure"]["data"]] == ["bar"] and "no geometry flag" in res["figure"]["layout"]["title"]["text"]
    st, res = _view(app, {"fig": "layer_map", "kw": "ACTIVE", "layer": 3, "log": True})
    assert st == 200 and res["spec"]["log"] is False
    hm = res["figure"]["data"][0]
    assert hm["colorbar"]["ticktext"] == ["inactive", "active"]
    st, res = _view(app, {"fig": "layer_map", "kw": "DZ", "layer": 1})
    assert st == 200 and res["spec"]["kw"] == "DZ"
    s = views.summarize({"fig": "layer_map", "version_id": vid, "kw": "ACTIVE", "layer": 3, "log": False}, app.data(vid))
    assert s["range"]["min"] == 0.0                                     # inactive cells shown, not blanked
    st, res = _view(app, {"fig": "section", "kw": "DZ"})
    assert st == 400                                                    # geometry quantities: layer maps only


def test_a_built_model_has_constant_dx_and_its_layer_thicknesses(cfg, tmp_path):
    pytest.importorskip("lasio")
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    assert g["ok"], g
    app = ReviewApp(cfg, g["version_id"], token="T")
    try:
        d = app.data(g["version_id"])
        st, res = _view(app, {"fig": "grid_quality", "metric": "dx"})
        assert st == 200, res
        assert res["stats"]["stats"]["min"] == res["stats"]["stats"]["max"] == d["areal"]["dx"]
        st, res = _view(app, {"fig": "grid_quality", "metric": "dz"})
        th = (d["layer_depths"][1:] - d["layer_depths"][:-1])
        assert res["stats"]["stats"]["min"] == pytest.approx(float(th.min()))
    finally:
        app.con.close()
