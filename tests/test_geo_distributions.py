"""Geo distributions and statistics on active cells, with stated weights (#500; G04/G05, rule Geo.DIST).

Unit tests on in-memory review data with known answers, then the views through Core's review app on a built model
and on SPE1's deck model (database only, cell-index axes, no geometry for a pore-volume weight)."""
import json

import numpy as np
import pytest

from arsnt.geo import distributions as D
from arsnt.geo import review_views as views
from arsnt.geo.review_app import ReviewApp
from arsnt.notebooks import geo_import_qc_lib as iq
from arsnt.notebooks import geo_qc_lib as gq


def grid(arrays, nx, ny=1, nz=1, thickness=None, dx=1.0, dy=1.0):
    """Review data for an nx x ny x nz model; with thickness, layer depths and an areal grid (pore volume known)."""
    arrays = {k: np.asarray(v, dtype=float).reshape((nz, ny, nx)) for k, v in arrays.items()}
    d = {"nx": nx, "ny": ny, "nz": nz, "arrays": arrays, "keywords": sorted(k for k in arrays if k != "ACTNUM"),
         "layer_depths": None, "areal": None}
    if thickness is not None:
        t = np.asarray(thickness, dtype=float).reshape((nz, ny, nx))
        d["layer_depths"] = np.concatenate([np.zeros((1, ny, nx)), np.cumsum(t, axis=0)]) + 2000.0
        d["areal"] = {"x0": 0.0, "y0": 0.0, "dx": dx, "dy": dy}
    return d


# ---------------------------------------------------------------- the calculations
def test_geo_dist_oracle_weighted_mean_and_one_log_exclusion():
    """The rule register's example: k = [0, 2], weights [1, 3] -> mean 1.5, one value off the log axis."""
    d = grid({"PORO": [0.1, 0.3], "PERMX": [0.0, 2.0]}, nx=2, thickness=[10.0, 10.0])   # pore volume 1 and 3
    assert gq.cell_pore_volume(d).ravel().tolist() == pytest.approx([1.0, 3.0])
    s = D.stats(d["arrays"]["PERMX"], d, "pore_volume", log=True, kw="PERMX")
    assert s["mean"] == pytest.approx(1.5) and s["off_log_axis"] == 1 and s["count"] == 2   # the zero stays in
    assert s["total_weight"] == pytest.approx(4.0) and s["min"] == 0.0 and s["max"] == 2.0
    assert s["std"] == pytest.approx(np.sqrt((1 * 1.5 ** 2 + 3 * 0.5 ** 2) / 4))
    b = D.histogram(d, "PERMX", "pore_volume", log=True)
    assert sum(b["model"]) == pytest.approx(1.0) and b["axis"] == "log10 PERMX"   # only the 2 is drawn


def test_inactive_cells_and_missing_values_are_counted_not_used():
    d = grid({"PORO": [0.2, 0.9, np.nan, 0.0, 0.3, 0.25], "ACTNUM": [1, 0, 1, 1, 1, 1]}, nx=6)
    s = D.stats(d["arrays"]["PORO"], d, kw="PORO")
    assert (s["cells"], s["inactive"], s["missing"], s["count"]) == (6, 1, 1, 4)
    assert s["max"] == 0.3 and s["min"] == 0.0 and s["mean"] == pytest.approx(0.75 / 4)   # 0.9 is inactive
    limits = {x["limit"].split(" (")[0]: x["count"] for x in s["outside_qc_limits"]}
    assert limits == {f"above {iq.PORO_HIGH:g}": 0, "at or below 0": 1}             # the existing checks' limits
    assert D.stats(d["arrays"]["PORO"], d, kw="PERMY")["outside_qc_limits"] == []    # no check limits PERMY


def test_percentiles_by_cell_are_numpys_default_and_weighted_ones_its_inverted_cdf():
    """D1 as settled on #500: by cell numpy's linear default; pore-volume weighted numpy's inverted_cdf."""
    rng = np.random.default_rng(3)
    for n in (1, 2, 7, 50):
        x = rng.lognormal(size=n)
        got = D.percentiles(x, None)
        assert [got["P10"], got["P50"], got["P90"]] == pytest.approx(np.percentile(x, [10, 50, 90]).tolist())
    # weight 3 on 1.0 is three cells of 1.0, whatever the volume unit
    for scale in (1.0, 1000.0, 1 / 5.614583):
        w = D.percentiles(np.array([1.0, 2.0]), np.array([3.0, 1.0]) * scale)
        assert [w["P10"], w["P50"], w["P90"]] == [1.0, 1.0, 2.0]
        assert w == D.percentiles(np.array([1.0, 1.0, 1.0, 2.0]), np.ones(4))
    d = grid({"PORO": [0.1, 0.2, 0.3]}, nx=3, thickness=[10.0, 10.0, 10.0])
    s = D.stats(d["arrays"]["PORO"], d)
    assert s["median"] == s["P50"] == pytest.approx(0.2) and "P10 low" in s["percentiles"] and "'linear'" in s["percentiles"]
    assert "'inverted_cdf'" in D.stats(d["arrays"]["PORO"], d, "pore_volume")["percentiles"]


def test_pore_volume_weight_needs_geometry_and_skips_cells_without_one():
    assert D.weights_available(grid({"PORO": [0.2]}, nx=1)) == ["cells"]
    d = grid({"PORO": [0.2, 0.0, 0.1], "PERMX": [5.0, 6.0, 7.0]}, nx=3, thickness=[10.0, 10.0, 10.0])
    assert D.weights_available(d) == ["cells", "pore_volume"]
    s = D.stats(d["arrays"]["PERMX"], d, "pore_volume")
    assert s["no_weight"] == 1 and s["count"] == 2 and s["mean"] == pytest.approx((2 * 5 + 1 * 7) / 3)


def test_crossplot_cells_counts_and_a_stated_sample():
    d = grid({"PORO": [0.2, 0.1, 0.3, 0.2], "PERMX": [10.0, 0.0, np.nan, 5.0], "ACTNUM": [1, 1, 1, 0]}, nx=4)
    c = D.crossplot_cells(d)
    assert (c["inactive"], c["missing"], c["paired"], c["off_log_axis"], c["drawn"]) == (1, 1, 2, 1, 1)
    assert c["index"].tolist() == [0] and c["selection"] == "every drawable cell" and not c["sampled"]
    n = D.CROSSPLOT_CAP + 10
    big = grid({"PORO": np.full(n, 0.2), "PERMX": np.full(n, 10.0)}, nx=n)
    c = D.crossplot_cells(big)
    assert c["sampled"] and c["drawn"] == D.CROSSPLOT_CAP and f"of {n:,} drawable cells" in c["selection"]
    assert c["index"].tolist() == D.crossplot_cells(big)["index"].tolist()           # the same cells every time


# ---------------------------------------------------------------- the views
def test_crossplot_coloured_by_a_region_keeps_cells_without_one():
    import pandas as pd
    d = grid({"PORO": [0.2, 0.1, 0.3, 0.25], "PERMX": [10.0, 3.0, 50.0, 20.0], "SATNUM": [1, 2, 1, np.nan]}, nx=4)
    d.update(logs=pd.DataFrame(columns=["well_name", "tvd", "phi", "perm"]), tops=pd.DataFrame(),
             spec={"surfaces": []}, upscaled=pd.DataFrame(columns=["phi", "perm"]), version_id=1)
    assert D.color_by_available(d) == ["SATNUM"]
    spec = {"fig": "poroperm", "version_id": 1, "color_by": "SATNUM"}      # check_spec: tested through the app
    fig = views.figure(spec, d)
    traces = {t.name: (list(t.x), list(t.text)) for t in fig.data}
    assert traces == {"SATNUM 1": ([0.2, 0.3], ["1,1,1", "3,1,1"]), "SATNUM 2": ([0.1], ["2,1,1"]),
                      "SATNUM missing": ([0.25], ["4,1,1"])}


def _view(app, spec):
    st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())
    return st, json.loads(raw)


@pytest.fixture
def built(cfg, tmp_path):
    pytest.importorskip("lasio")
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    assert g["ok"], g
    app = ReviewApp(cfg, g["version_id"], token="T")
    yield app, g["version_id"]
    app.con.close()


def test_distributions_view_by_property_and_weight(built):
    app, vid = built
    m = json.loads(app.handle("GET", "/api/meta", {"host": ""})[2])
    assert m["distributions"]["weights"] == ["cells", "pore_volume"] and "PERMX" in m["distributions"]["log_keywords"]
    st, r = _view(app, {"fig": "distributions"})                          # the old spec still works: PORO by cell
    assert st == 200 and r["spec"] == {"fig": "distributions", "version_id": vid, "kw": "PORO", "weight": "cells",
                                       "log": False}
    assert [t["type"] for t in r["figure"]["data"]] == ["bar", "bar"]      # Core's bins: model cells, log samples
    assert r["stats"]["stats"]["count"] == 500 and sum(r["stats"]["bins"]["model"]) == pytest.approx(1.0)
    st, r = _view(app, {"fig": "distributions", "kw": "PORO", "weight": "pore_volume"})
    data = app.data(vid)
    assert r["stats"]["stats"]["total_weight"] == pytest.approx(gq.volumes(data)["pore_volume_rm3"].sum())
    assert "pore-volume weighted" in r["figure"]["layout"]["title"]["text"]
    st, r = _view(app, {"fig": "distributions", "kw": "PERMX"})
    assert r["spec"]["log"] is True and r["stats"]["bins"]["axis"] == "log10 PERMX"
    st, r = _view(app, {"fig": "distributions", "kw": "NTG"})
    assert st == 200 and r["stats"]["bins"]["samples"] is None            # no log samples to compare NTG with
    for bad, msg in (({"fig": "distributions", "kw": "__class__"}, "keyword"),
                     ({"fig": "distributions", "weight": "bulk"}, "not available"),
                     ({"fig": "poroperm", "color_by": "PORO"}, "region keyword")):
        st, r = _view(app, bad)
        assert st == 400 and msg in r["message"], (bad, r)
    s = views.summarize(views.check_spec({"fig": "distributions"}, data), data)
    assert s["stats"]["count"] == 500 and s["model_mean_phi"] == pytest.approx(s["stats"]["mean"], abs=1e-4)


def test_poroperm_view_states_its_cells(built):
    app, vid = built
    st, r = _view(app, {"fig": "poroperm"})
    assert st == 200 and r["stats"]["cells"]["drawn"] == 500 and r["stats"]["cells"]["selection"] == "every drawable cell"
    cells = r["figure"]["data"][0]
    assert cells["meta"]["role"] == "cells" and cells["text"][0].count(",") == 2      # each point names its cell
    assert "500 cells drawn" in r["figure"]["layout"]["title"]["text"]


def test_a_deck_model_has_the_crossplot_and_no_pore_volume_weight(cfg):
    from tests.spe1_template import clone
    vid = clone(cfg)["models"]["geo"]
    app = ReviewApp(cfg, vid, token="T")
    try:
        m = json.loads(app.handle("GET", f"/api/meta?version_id={vid}", {"host": ""})[2])
        assert "poroperm" in m["views"] and m["distributions"]["weights"] == ["cells"]
        assert m["distributions"]["color_by"] == [k for k in D.REGION_KEYWORDS if k in m["keywords"]]
        if m["distributions"]["color_by"]:                       # a region keyword colours the crossplot
            kw = m["distributions"]["color_by"][0]
            st, r = _view(app, {"fig": "poroperm", "color_by": kw})
            assert st == 200 and all(t["name"].startswith(kw) for t in r["figure"]["data"] if t["meta"]["role"] == "cells")
        st, r = _view(app, {"fig": "poroperm"})
        assert st == 200 and r["stats"]["cells"]["paired"] == r["stats"]["stats"]["PORO"]["count"]
        st, r = _view(app, {"fig": "distributions", "weight": "pore_volume"})
        assert st == 400 and "not available" in r["message"]
    finally:
        app.con.close()


# ---------------------------------------------------------------- a crossplot point's cell (#502)
def _locate(app, spec, role, point):
    st, _, raw = app.handle("POST", "/api/locate", {"host": ""},
                            json.dumps({"spec": spec, "role": role, "point": point}).encode())
    return st, json.loads(raw)


def _values(v):
    """A figure array as plain floats: plotly sends numpy arrays as typed arrays (bdata)."""
    import base64
    if isinstance(v, dict) and "bdata" in v:
        return np.frombuffer(base64.b64decode(v["bdata"]), dtype=v["dtype"]).tolist()
    return list(v)


def test_a_crossplot_click_pins_its_cell_and_is_checked(built):
    app, vid = built
    st, r = _view(app, {"fig": "poroperm"})
    cells = next(t for t in r["figure"]["data"] if t["meta"]["role"] == "cells")
    xs, ys, n = _values(cells["x"]), _values(cells["y"]), 7
    st, loc = _locate(app, r["spec"], "cells", {"x": xs[n], "y": ys[n], "text": cells["text"][n]})
    i, j, k = (int(v) for v in cells["text"][n].split(","))
    assert st == 200 and loc["anchor"] == {"cell": [i, j, k], "kw": "PERMX"}
    assert loc["describe"]["cell"]["values"]["PORO"] == pytest.approx(xs[n], abs=1e-4)   # Core's describe of it
    for point, msg in (({"x": xs[n], "y": ys[n], "text": "7;1;1"}, "text is its cell"),
                       ({"x": xs[n], "y": ys[n], "text": "99,1,1"}, "outside the grid"),
                       ({"x": xs[n] + 0.01, "y": ys[n], "text": cells["text"][n]}, "does not match this revision"),
                       ({"x": xs[n], "y": ys[n], "text": cells["text"][n + 1]}, "does not match this revision")):
        st, bad = _locate(app, r["spec"], "cells", point)
        assert st == 400 and msg in bad["message"], (point, bad)
    st, other = _locate(app, {"fig": "distributions"}, "cells", {"x": xs[n], "y": ys[n], "text": cells["text"][n]})
    assert st == 200 and other["anchor"] == {}                     # only the crossplot's points are cells


def test_a_click_on_a_region_coloured_point_is_the_same_cell():
    import pandas as pd
    d = grid({"PORO": [0.2, 0.1, 0.3], "PERMX": [10.0, 3.0, 50.0], "SATNUM": [1, 2, 1]}, nx=3)
    d.update(logs=pd.DataFrame(columns=["well_name", "tvd", "phi", "perm"]), tops=pd.DataFrame(),
             spec={"surfaces": []}, upscaled=pd.DataFrame(columns=["phi", "perm"]), version_id=1)
    spec = {"fig": "poroperm", "version_id": 1, "color_by": "SATNUM"}
    t = next(t for t in views.figure(spec, d).data if t.name == "SATNUM 2")
    assert views.locate(spec, d, "cells", {"x": t.x[0], "y": t.y[0], "text": t.text[0]}) == {"cell": [2, 1, 1],
                                                                                             "kw": "PERMX"}
