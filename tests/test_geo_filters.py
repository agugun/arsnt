"""One cell filter (layers, zone, region IDs) across the statistics views (#514; agugun/arsnt-studio#98 filters).

A synthetic 4 x 3 x 4 model with a regular areal grid, two zones, SATNUM and FACIES and an inactive cell; every
filtered number is checked against numpy over the cells picked by hand. Then the view through Core's review app on
an imported corner-point grid (tests/grid_samples.py)."""
import json

import numpy as np
import pandas as pd
import pytest

from arsnt.geo import distributions as D
from arsnt.geo import grid_quality as GQ
from arsnt.geo import review_views as views
from arsnt.geo import volumes as VOL
from arsnt.geo.review_app import ReviewApp

NX, NY, NZ = 4, 3, 4


def model(zoned=True, poro_shift=0.0):
    """Layers 10 m thick from 1000 m, cells 100 x 50 m. Zones Upper (layers 1-2) and Lower (3-4). SATNUM 1 for I 1-2,
    2 for I 3-4; FACIES = J (1-3). Cell (1, 1, 1) inactive; PORO missing at (2, 1, 1); PORO 0.5 at (4, 3, 4)."""
    shape = (NZ, NY, NX)
    rng = np.random.default_rng(514)
    k, j, i = np.indices(shape)
    poro = 0.1 + 0.2 * rng.random(shape) + poro_shift
    poro[0, 0, 1] = np.nan
    poro[3, 2, 3] = 0.5
    act = np.ones(shape)
    act[0, 0, 0] = 0
    arrays = {"ACTNUM": act, "PORO": poro, "PERMX": 10 ** (1 + 2 * rng.random(shape)), "NTG": np.full(shape, 0.8),
              "SATNUM": np.where(i < 2, 1.0, 2.0), "FACIES": (j + 1).astype(float)}
    ld = 1000.0 + 10.0 * np.broadcast_to(np.arange(NZ + 1)[:, None, None], (NZ + 1, NY, NX)).astype(float)
    return {"model_name": "M", "version_id": 2 if poro_shift else 1, "version": 1, "nx": NX, "ny": NY, "nz": NZ,
            "arrays": arrays, "keywords": ["FACIES", "NTG", "PERMX", "PORO", "SATNUM"], "layer_depths": ld,
            "areal": {"x0": 0.0, "y0": 0.0, "dx": 100.0, "dy": 50.0}, "db_only": True,
            "header": {"unit_system": "METRIC", "status": "qc_ready"},
            "spec": {"surfaces": ["Upper", "Lower", "Base"], "layers": [2, 2]} if zoned
            else {"surfaces": [], "layers": []},
            "contacts": [], "zones": [], "findings": [], "files": [],
            "tops": pd.DataFrame(columns=["well_name", "surface", "x", "y", "tvd"]),
            "logs": pd.DataFrame(columns=["well_name", "tvd", "phi", "perm", "vsh"]),
            "upscaled": pd.DataFrame(columns=["well_name", "layer", "phi", "perm", "ntg"])}


def by_hand(m, layers=None, zone=None, region=None):
    """The cells a filter keeps, picked without Core's code."""
    k = np.indices((NZ, NY, NX))[0] + 1
    keep = np.ones((NZ, NY, NX), dtype=bool)
    if layers:
        keep &= (k >= layers[0]) & (k <= layers[1])
    if zone:
        keep &= (k <= 2) if zone == "Upper" else (k >= 3)
    if region:
        keep &= np.isin(m["arrays"][region[0]], region[1])
    return keep


def spec(m, fig, **kw):
    return views.check_spec({"fig": fig, **kw}, m)


def test_the_filter_is_checked_and_echoed_normalized():
    m = model()
    s = spec(m, "distributions", kw="PORO", filter={"layers": [2, 3], "region": {"kw": "FACIES", "ids": [3, 1.0, 1]}})
    assert s["filter"] == {"layers": [2, 3], "region": {"kw": "FACIES", "ids": [1, 3]}}
    assert views.check_spec(s, m) == s                                                # the echo, sent back
    assert "filter" not in spec(m, "distributions", filter={}) and "filter" not in spec(m, "volumes", filter=None)
    for bad, msg in (({"layers": [0, 2]}, "outside 1..4"), ({"layers": [3, 2]}, "first is below the last"),
                     ({"layers": 2}, r"\[first, last\]"), ({"zone": "Middle"}, "zone 'Middle' is not in"),
                     ({"region": {"kw": "PVTNUM", "ids": [1]}}, "PVTNUM' is not in"),
                     ({"region": {"kw": "FACIES", "ids": [4]}}, r"no active cell with ID\(s\) \[4\]"),
                     ({"region": {"kw": "FACIES", "ids": []}}, "non-empty list"),
                     ({"region": {"kw": "FACIES"}}, "region must be"), ({"facies": 1}, "unknown field"),
                     ("Upper", "must be an object")):
        with pytest.raises(Exception, match=msg):
            spec(m, "poroperm", filter=bad)
    with pytest.raises(Exception, match=r"unknown argument\(s\) \['filter'\]"):   # #520 D1: not the diff map
        spec(m, "diff_map", kw="PORO", layer=1, filter={"layers": [1, 1]})


def test_meta_lists_what_a_filter_can_choose():
    f = views.meta(model())["filter"]
    assert f == {"views": ["layer_map", "section", "distributions", "poroperm", "volumes", "grid_quality", "profile",
                           "cells", "property_stats"], "layers": NZ,
                 "zones": ["Upper", "Lower"], "region_ids": {"SATNUM": [1, 2], "FACIES": [1, 2, 3]}}


def test_distributions_are_the_statistics_of_the_cells_kept():
    m = model()
    s = spec(m, "distributions", kw="PORO", filter={"zone": "Upper", "region": {"kw": "SATNUM", "ids": [1]}})
    t = views.view_stats(s, m)
    keep = by_hand(m, zone="Upper", region=("SATNUM", [1]))
    act = m["arrays"]["ACTNUM"] > 0
    v = m["arrays"]["PORO"][keep & act]
    x = v[np.isfinite(v)]
    st = t["stats"]
    assert (st["cells"], st["inactive"], st["missing"], st["count"]) == (keep.sum(), 1, 1, x.size)   # 12 cells
    assert st["mean"] == pytest.approx(x.mean()) and st["P50"] == pytest.approx(np.percentile(x, 50))
    assert t["filter"]["text"] == f"{int((keep & act).sum())} of 47 active cells pass the filter (zone Upper, SATNUM 1)"
    assert (t["filter"]["cells_kept"], t["filter"]["cells_left_out"]) == (12, 36) and not t["filter"]["empty"]
    pv = views.view_stats({**s, "weight": "pore_volume"}, m)["stats"]
    assert pv["total_weight"] == pytest.approx((10 * 100 * 50 * 0.8 * x).sum())
    edges = np.histogram_bin_edges(x, bins="sturges")
    assert t["bins"]["edges"] == pytest.approx(list(edges))
    assert t["bins"]["model"] == pytest.approx(list(np.histogram(x, edges)[0] / x.size))


def test_fields_combine_with_and():
    m = model()
    s = spec(m, "poroperm", filter={"layers": [3, 4], "region": {"kw": "FACIES", "ids": [3]}})
    c = views.view_stats(s, m)["cells"]
    keep = by_hand(m, layers=[3, 4], region=("FACIES", [3]))
    assert c["paired"] == c["drawn"] == int(keep.sum()) == 8 and c["inactive"] == 0
    st = views.view_stats(s, m)["stats"]["PORO"]
    assert st["outside_qc_limits"][0]["count"] == 1                       # PORO 0.5 at (4, 3, 4) is in the filter


def test_volumes_rows_and_totals_are_the_cells_kept():
    m = model()
    t = views.view_stats(spec(m, "volumes", by="layer", filter={"layers": [2, 3]}), m)
    assert [r["group"] for r in t["rows"]] == ["2", "3"]                  # layers left out have no row
    assert t["totals"]["bulk"] == pytest.approx(24 * 50000.0) and t["cells"]["inactive"] == 0
    z = views.view_stats(spec(m, "volumes", by="zone", filter={"region": {"kw": "FACIES", "ids": [1]}}), m)
    keep = by_hand(m, region=("FACIES", [1])) & (m["arrays"]["ACTNUM"] > 0)
    assert [r["group"] for r in z["rows"]] == ["Upper", "Lower"] and z["cells"]["inactive"] == 1
    assert z["totals"]["active_cells"] == int(keep.sum()) == 15
    p = m["arrays"]["PORO"][keep]
    assert z["totals"]["pore"] == pytest.approx((50000.0 * 0.8 * p[np.isfinite(p)]).sum())
    r = views.view_stats(spec(m, "volumes", by="SATNUM", filter={"zone": "Lower"}), m)
    assert [x["group"] for x in r["rows"]] == ["1", "2"] and sum(x["active_cells"] for x in r["rows"]) == 24


def test_grid_quality_counts_and_flags_only_the_cells_kept():
    m = model()
    m["layer_depths"] = m["layer_depths"].copy()
    m["layer_depths"][1:, 0, 3] -= 10.0                                   # (4, 1, 1) 0 m thick: collapsed
    t = views.view_stats(spec(m, "grid_quality", metric="dz", filter={"region": {"kw": "FACIES", "ids": [1]}}), m)
    flags = {f["flag"]: f["count"] for f in t["flags"]}
    assert flags["collapsed"] == 1 and t["stats"]["inactive"] == 1 and t["stats"]["count"] == 15
    o = views.view_stats(spec(m, "grid_quality", metric="dz", filter={"region": {"kw": "FACIES", "ids": [2]}}), m)
    assert {f["flag"]: f["count"] for f in o["flags"]}["collapsed"] == 0 and o["stats"]["inactive"] == 0


def test_a_filter_that_keeps_no_active_cell_says_so():
    m = model()
    s = spec(m, "distributions", kw="PORO", filter={"zone": "Upper", "layers": [3, 4]})
    t = views.view_stats(s, m)
    assert t["filter"]["empty"] and t["filter"]["text"] == "no active cell passes the filter (layers 3–4, zone Upper)"
    assert t["stats"]["count"] == 0 and t["bins"]["edges"] == []
    for fig in ("distributions", "poroperm", "volumes", "grid_quality"):
        f = views.figure(views.check_spec({"fig": fig, "filter": {"zone": "Upper", "layers": [3, 4]}}, m), m)
        assert "no active cell passes the filter" in f.layout.title.text


def test_the_figure_and_summary_say_the_filter():
    m = model()
    s = spec(m, "poroperm", filter={"layers": [1, 1]})
    f = views.figure(s, m)
    assert f.layout.title.text.endswith("<sup>11 of 47 active cells pass the filter (layer 1)</sup>")
    assert len(f.data[0].x) == 10                                         # layer 1: 11 active, PORO missing at one
    assert views.summarize(s, m)["filter"]["active_cells_passing"] == 11
    assert m.get(VOL.FILTER_MASK) is None                                 # the version's data is never changed
    assert D.active(m).sum() == 47 and GQ.active(m).sum() == 47


def test_volumes_against_a_base_version_filter_both():
    m, base = model(), model(poro_shift=0.05)
    s = views.check_spec({"fig": "volumes", "by": "zone", "base_version_id": 2,
                          "filter": {"region": {"kw": "SATNUM", "ids": [2]}}}, m, base)
    t = views.view_stats(s, m, base)
    assert t["base"]["totals"]["active_cells"] == t["totals"]["active_cells"] == 24
    up = next(r for r in t["compare"] if r["group"] == "Upper")
    keep = by_hand(m, zone="Upper", region=("SATNUM", [2]))
    assert up["pore"]["difference"] == pytest.approx(-50000.0 * 0.8 * 0.05 * keep.sum())   # this minus the base
    with pytest.raises(Exception, match="the base version: filter zone 'Upper' is not in"):
        views.check_spec({"fig": "volumes", "by": "layer", "base_version_id": 2, "filter": {"zone": "Upper"}},
                         m, model(zoned=False, poro_shift=0.05))


def test_log_samples_are_said_to_be_unfiltered():
    m = {**model(), "db_only": False}
    s = {"fig": "poroperm", "filter": {"layers": [1, 1]}}
    assert "not_filtered" in views.filter_summary(s, views.filtered(s, m))
    assert "not_filtered" not in views.filter_summary(s, views.filtered(s, model()))


# ---------------------------------------------------------------- through the review app
def test_an_imported_grid_takes_a_filter_and_its_echo(cfg):
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")

    def view(s):
        st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": s}).encode())
        return st, json.loads(raw)
    try:
        m = json.loads(app.handle("GET", f"/api/meta?version_id={r['version_id']}", {"host": ""})[2])
        ids = m["filter"]["region_ids"]["SATNUM"]
        assert "distributions" in m["filter"]["views"] and len(ids) == 2
        st, res = view({"fig": "distributions", "kw": "PORO", "filter": {"region": {"kw": "SATNUM", "ids": ids[:1]}}})
        assert st == 200, res
        d = app.data(r["version_id"])
        keep = (d["arrays"]["SATNUM"] == ids[0]) & (d["arrays"]["ACTNUM"] > 0)
        assert res["stats"]["filter"]["active_cells_passing"] == int(keep.sum()) and res["spec"]["filter"]
        assert res["stats"]["stats"]["mean"] == pytest.approx(float(np.nanmean(d["arrays"]["PORO"][keep])))
        st2, res2 = view(res["spec"])
        assert st2 == 200 and res2["spec"] == res["spec"] and res2["stats"] == res["stats"]
        st3, res3 = view({"fig": "diff_map", "kw": "PORO", "layer": 1, "filter": {"layers": [1, 1]}})
        assert st3 == 400 and "filter" in res3["message"]               # #520 D1: the diff map takes none
    finally:
        app.con.close()
