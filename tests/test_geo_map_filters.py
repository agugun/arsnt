"""The cell filter on layer maps, sections and profiles (#520, follow-up to #514; agugun/arsnt-studio#98).

#514's synthetic 4 x 3 x 4 model (tests/test_geo_filters.py): zones Upper (layers 1-2) and Lower (3-4), SATNUM 1 for
I 1-2 and 2 for I 3-4, FACIES = J, cell (1, 1, 1) inactive. The left-out cells are checked against cells picked by
hand (by_hand): the active cells the filter excludes."""
import json

import numpy as np
import pytest

from arsnt.geo import review_views as views
from tests.test_geo_filters import NX, NY, NZ, by_hand, model, spec


def _z(tr):
    return np.asarray(tr.z, dtype=float)


def _act(m):
    return m["arrays"]["ACTNUM"] > 0


def test_meta_lists_the_picture_views():
    m = model()
    assert {"layer_map", "section", "profile"} <= set(views.meta(m)["filter"]["views"])
    assert "diff_map" not in views.meta(m)["filter"]["views"]                     # D1
    s = spec(m, "layer_map", kw="PORO", layer=1, filter={"region": {"kw": "SATNUM", "ids": [2]}})
    assert s["filter"] == {"region": {"kw": "SATNUM", "ids": [2]}} and views.check_spec(s, m) == s   # echoed
    with pytest.raises(Exception, match="filter zone 'Middle' is not in this version"):
        spec(m, "section", kw="PORO", cell=[1, 1], along="x", filter={"zone": "Middle"})


def test_a_layer_map_draws_the_left_out_cells_apart():
    m = model()
    plain = views.figure(spec(m, "layer_map", kw="PORO", layer=1), m)
    s = spec(m, "layer_map", kw="PORO", layer=1, filter={"region": {"kw": "SATNUM", "ids": [2]}})
    fig = views.figure(s, m)
    main, out = fig.data[0], next(t for t in fig.data if (t.meta or {}).get("role") == "filtered_out")
    left = _act(m)[0] & ~by_hand(m, region=("SATNUM", [2]))[0]
    assert np.array_equal(np.isfinite(_z(out)), left) and np.all(_z(out)[left] == 1)
    assert np.all(np.isnan(_z(main)[left]))                                         # not drawn as a value
    kept = by_hand(m, region=("SATNUM", [2]))[0]
    assert np.array_equal(_z(main)[kept], _z(plain.data[0])[kept], equal_nan=True)
    assert np.isnan(_z(main)[0, 0]) and not np.isfinite(_z(out)[0, 0])             # inactive (1,1,1): blank, not left out
    p = _z(plain.data[0])
    assert (main.zmin, main.zmax) == (np.nanmin(p), np.nanmax(p))                  # D2: the colours don't change
    assert out.colorscale[0][1] == views.LEFT_OUT_COLOUR and out.showscale is False
    assert "active cells in this layer pass the filter (SATNUM 2)" in fig.layout.title.text
    st = views.view_stats(s, m)["filter"]
    assert (st["active_cells"], st["active_cells_passing"]) == (int(_act(m)[0].sum()), int((_act(m)[0] & kept).sum()))
    assert st["text"] == "6 of 11 active cells in this layer pass the filter (SATNUM 2)"


def test_an_unfiltered_picture_is_unchanged():
    m = model()
    fig = views.figure(spec(m, "layer_map", kw="PORO", layer=2), m)
    assert not any((t.meta or {}).get("role") == "filtered_out" for t in fig.data)
    assert views.view_stats(spec(m, "layer_map", kw="PORO", layer=2), m) is None


@pytest.mark.parametrize("depths", [True, False])
@pytest.mark.parametrize("along", ["x", "y"])
def test_sections_along_i_and_j(depths, along):
    m = model()
    if not depths:
        m["layer_depths"] = None
    f = {"zone": "Lower"}
    plain = views.figure(spec(m, "section", kw="PORO", cell=[2, 2], along=along), m)
    s = spec(m, "section", kw="PORO", cell=[2, 2], along=along, filter=f)
    fig = views.figure(s, m)
    main = fig.data[0]
    out = next(t for t in fig.data if (t.meta or {}).get("role") == "filtered_out")
    assert (main.zmin, main.zmax) == (np.nanmin(_z(plain.data[0])), np.nanmax(_z(plain.data[0])))
    sl = (slice(None), 1, slice(None)) if along == "x" else (slice(None), slice(None), 1)
    left = (_act(m) & ~by_hand(m, zone="Lower"))[sl]
    if not depths:                                                                  # one image row per layer
        assert np.array_equal(np.isfinite(_z(out)), left)
    else:                                                                           # resampled by depth: the bins
        z = np.asarray(out.y, dtype=float)                                          # of layers 1-2 are left out
        rows = np.isfinite(_z(out)).any(axis=1)
        assert rows[z < 1020].all() and not rows[z > 1020.5].any()
    assert not np.isfinite(_z(main)[np.isfinite(_z(out))]).any()
    st = views.view_stats(s, m)["filter"]
    n = int(_act(m)[sl].sum())
    assert st["text"] == f"{int((_act(m) & by_hand(m, zone='Lower'))[sl].sum())} of {n} active cells in this section " \
                         "pass the filter (zone Lower)"


def test_a_profile_has_a_left_out_band():
    m = model()
    s = spec(m, "profile", kw="PORO", column=[2, 1], filter={"layers": [3, 4]})
    t = views.view_stats(s, m)
    assert [r["state"] for r in t["rows"]] == ["left_out", "left_out", "value", "value"] or \
        [r["state"] for r in t["rows"]][:2] == ["missing", "left_out"]
    assert t["rows"][0]["active"] is True and [r["passes_filter"] for r in t["rows"]] == [False, False, True, True]
    assert t["counts"]["left_out"] == sum(r["state"] == "left_out" for r in t["rows"])
    assert t["transitions"][1]["why"] == "a cell left out by the cell filter on either side"
    assert t["filter"]["text"] == "2 of 4 active cells in this column pass the filter (layers 3–4)"
    fig = views.figure(s, m)
    bands = [sh for sh in fig.layout.shapes if (sh.name or "").endswith("left out by the cell filter")]
    assert len(bands) == t["counts"]["left_out"] and bands[0].line.dash == "dot"
    assert "left out by the filter" in fig.layout.title.text
    steps = [v for v in fig.data[0].customdata if v is not None]
    assert set(steps) <= {3, 4}                                                   # no step for a left-out cell
    plain = views.view_stats(spec(m, "profile", kw="PORO", column=[2, 1]), m)
    assert "left_out" not in plain["counts"] and "passes_filter" not in plain["rows"][0]


def test_an_inactive_cell_stays_inactive_in_a_profile():
    m = model()
    t = views.view_stats(spec(m, "profile", kw="PORO", column=[1, 1], filter={"layers": [2, 4]}), m)
    assert t["rows"][0]["state"] == "inactive" and t["counts"]["inactive"] == 1


def test_a_layer_the_filter_keeps_nothing_of_is_drawn_and_says_so():
    m = model()
    s = spec(m, "layer_map", kw="PORO", layer=1, filter={"zone": "Lower"})
    fig = views.figure(s, m)
    assert np.all(np.isnan(_z(fig.data[0])))
    out = next(t for t in fig.data if (t.meta or {}).get("role") == "filtered_out")
    assert np.array_equal(np.isfinite(_z(out)), _act(m)[0])
    st = views.view_stats(s, m)["filter"]
    assert st["empty"] and st["text"] == "no active cell in this layer passes the filter (zone Lower)"


def test_region_colours_keep_the_whole_layer_s_ids():
    m = model()
    fig = views.figure(spec(m, "layer_map", kw="SATNUM", layer=2, filter={"region": {"kw": "SATNUM", "ids": [1]}}),
                       m)
    plain = views.figure(spec(m, "layer_map", kw="SATNUM", layer=2), m)
    assert list(fig.data[0].colorbar.tickvals) == list(plain.data[0].colorbar.tickvals) == [1.0, 2.0]
    assert (fig.data[0].zmin, fig.data[0].zmax) == (plain.data[0].zmin, plain.data[0].zmax)


def test_the_active_map_is_not_filtered():
    m = model()
    s = spec(m, "layer_map", kw="ACTIVE", layer=1, filter={"zone": "Lower"})
    fig = views.figure(s, m)
    assert not any((t.meta or {}).get("role") == "filtered_out" for t in fig.data)
    assert np.array_equal(_z(fig.data[0]), _act(m)[0].astype(float))
    assert views.view_stats(s, m)["filter"]["not_filtered"] == \
        "the active-cell map: every cell is drawn, active or not"


def test_geometry_quantities_on_a_filtered_layer_map():
    m = model()
    kw = next(k for k in views.meta(m).get("geometry_keywords") or [] if k != "ACTIVE")
    plain = views.figure(spec(m, "layer_map", kw=kw, layer=3), m)
    fig = views.figure(spec(m, "layer_map", kw=kw, layer=3, filter={"region": {"kw": "FACIES", "ids": [2]}}), m)
    keep = by_hand(m, region=("FACIES", [2]))[2]
    assert np.array_equal(_z(fig.data[0])[keep], _z(plain.data[0])[keep], equal_nan=True)
    assert np.all(np.isnan(_z(fig.data[0])[~keep]))


def test_a_click_on_a_left_out_cell_is_the_cell_and_describe_says_so():
    m = model()
    s = spec(m, "layer_map", kw="PORO", layer=2, filter={"region": {"kw": "SATNUM", "ids": [2]}})
    a = views.locate(s, m, "filtered_out", {"x": 50.0, "y": 75.0})                 # cell (1, 2, 2): SATNUM 1
    assert a == {"cell": [1, 2, 2], "kw": "PORO"}
    assert views.passes_filter(s, m, a) is False
    assert views.passes_filter(s, m, {"cell": [3, 2, 2], "kw": "PORO"}) is True
    assert views.passes_filter({**s, "filter": {}}, m, a) is None and views.passes_filter(s, m, {"layer": 2}) is None
    sec = spec(m, "section", kw="PORO", cell=[2, 2], along="x", filter={"zone": "Lower"})
    assert views.locate(sec, m, "filtered_out", {"x": 150.0, "y": 1005.0}) == {"cell": [2, 2, 1], "kw": "PORO"}


def test_the_echoed_spec_draws_the_same_figure():
    m = model()
    s = spec(m, "section", kw="PERMX", cell=[3, 1], along="y", log=True, filter={"layers": [2, 3], "zone": "Upper"})
    a, b = views.figure(s, m), views.figure(views.check_spec(json.loads(json.dumps(s)), m), m)
    assert a.to_json() == b.to_json()


def test_through_the_review_app(cfg):
    """An imported grid through the app: the layer map's stats and a locate on a left-out cell."""
    from arsnt.geo import grid_import as gi
    from arsnt.geo.review_app import ReviewApp
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    try:
        sp = {"fig": "layer_map", "kw": "PORO", "layer": 2, "filter": {"region": {"kw": "SATNUM", "ids": [2]}}}
        st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": sp}).encode())
        res = json.loads(raw)
        assert st == 200, res
        roles = [(t.get("meta") or {}).get("role") for t in res["figure"]["data"]]
        assert "filtered_out" in roles and res["stats"]["filter"]["text"].endswith("in this layer pass the filter "
                                                                                    "(SATNUM 2)")
        d = app.data(r["version_id"])
        jj, ii = map(int, np.argwhere((d["arrays"]["SATNUM"][1] == 1) & (d["arrays"]["ACTNUM"][1] > 0))[0])
        xs, ys = views.centres(d)
        body = {"spec": sp, "role": "filtered_out", "point": {"x": float(xs[ii]), "y": float(ys[jj])}}
        st, _, raw = app.handle("POST", "/api/locate", {"host": ""}, json.dumps(body).encode())
        loc = json.loads(raw)
        assert st == 200 and loc["anchor"]["cell"] == [ii + 1, jj + 1, 2], loc
        assert loc["describe"]["cell"]["passes_filter"] is False
    finally:
        app.con.close()
