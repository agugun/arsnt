"""The property statistics table (#526; GT03 of agugun/arsnt-studio#98).

Known answers on #514's synthetic 4 x 3 x 4 model (tests/test_geo_filters.py): every row is distributions.stats()
called directly on the same cells. Through Core's review app: an imported grid and a built model."""
import json

import numpy as np
import pytest

from arsnt.geo import distributions as D
from arsnt.geo import review_views as views
from arsnt.geo import volumes as VOL
from arsnt.geo.review_app import ReviewApp
from tests.test_geo_filters import model


def _strip(st):
    return {k: v for k, v in st.items() if k not in ("weight", "percentiles")}


def _rows(t):
    return {(r["keyword"], None if r["region"] is None else r["region"]["id"]): r for r in t["rows"]}


def test_the_whole_version_is_stats_of_each_property():
    m = model()
    s = views.check_spec({"fig": "property_stats"}, m)
    assert s == {"fig": "property_stats", "version_id": 1, "weight": "cells"} and views.check_spec(s, m) == s
    t = views.view_stats(s, m)
    assert views.figure(s, m) is None and t["keywords"] == ["NTG", "PERMX", "PORO"]          # no region keyword rows
    rows = _rows(t)
    for kw in ("NTG", "PERMX", "PORO"):
        want = _strip(D.stats(m["arrays"][kw], m, "cells", False, kw))
        assert {k: v for k, v in rows[(kw, None)].items() if k not in ("keyword", "region")} == want
    assert rows[("PORO", None)]["missing"] == 1 and rows[("PORO", None)]["count"] == 46      # NaN at (2, 1, 1): counted
    assert rows[("PORO", None)]["max"] == 0.5 and rows[("PORO", None)]["inactive"] == 1
    assert [x["count"] for x in rows[("PORO", None)]["outside_qc_limits"]] == [1, 0]         # 0.5 above the check's 0.4
    assert t["percentiles"].startswith("Pn: n % of the cells below (P10 low); numpy.percentile method")
    assert views.summarize(s, m)["rows"] == t["rows"]
    assert "property_stats" in views.meta(m)["views"] and "property_stats" in views.meta(m)["filter"]["views"]


def test_by_region_is_the_filter_on_each_id():
    m = model()
    for by, ids in (("SATNUM", [1, 2]), ("FACIES", [1, 2, 3])):
        t = views.view_stats(views.check_spec({"fig": "property_stats", "by": by}, m), m)
        rows = _rows(t)
        assert sorted({r["region"]["id"] for r in t["rows"]}) == ids and t["by"] == by
        for rid in ids:
            f = views.filtered({"filter": {"region": {"kw": by, "ids": [rid]}}}, m)
            assert {k: v for k, v in rows[("PORO", rid)].items() if k not in ("keyword", "region")} == \
                _strip(D.stats(m["arrays"]["PORO"], f, "cells", False, "PORO"))
        assert sum(rows[("PORO", r)]["count"] for r in ids) == 46


def test_the_pore_volume_weight_and_a_filter():
    m = model()
    s = views.check_spec({"fig": "property_stats", "by": "SATNUM", "weight": "pore_volume",
                          "filter": {"zone": "Lower"}}, m)
    t = views.view_stats(s, m)
    f = views.filtered(s, m)
    keep = VOL.cells_kept(f) & (m["arrays"]["SATNUM"] == 2)
    want = _strip(D.stats(m["arrays"]["PERMX"], {**m, VOL.FILTER_MASK: keep}, "pore_volume", False, "PERMX"))
    got = _rows(t)[("PERMX", 2)]
    assert {k: v for k, v in got.items() if k not in ("keyword", "region")} == want
    assert got["count"] == 12 and t["weight"] == "pore_volume" and "pore volume" in t["percentiles"]
    assert t["filter"]["text"].startswith("24 of 47 active cells pass the filter (zone Lower)")


def test_what_it_refuses():
    m = model()
    for bad, msg in (({"by": "PORO"}, "not a region keyword"), ({"weight": "mass"}, "weight 'mass' is not available"),
                     ({"kw": "PORO"}, "unknown argument")):
        with pytest.raises(Exception, match=msg):
            views.check_spec({"fig": "property_stats", **bad}, m)
    m["layer_depths"] = None                                              # no geometry: no pore-volume weight
    with pytest.raises(Exception, match="not available"):
        views.check_spec({"fig": "property_stats", "weight": "pore_volume"}, m)


def test_an_imported_grid_by_satnum(cfg):
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    try:
        st, _, out = app.handle("POST", "/api/view", {"host": "", "x-review-token": "T"},
                                json.dumps({"spec": {"fig": "property_stats", "by": "SATNUM"}}).encode())
        res = json.loads(out)
        assert st == 200 and res["figure"] is None, res
        rows = _rows(res["stats"])
        assert {k for k, _ in rows} == {"PERMX", "PERMY", "PERMZ", "PORO"}
        assert rows[("PORO", 1)]["count"] + rows[("PORO", 2)]["count"] == 88        # 90 cells, 2 inactive
        assert rows[("PORO", 2)]["min"] == pytest.approx(0.165)                    # I 4: 0.15 + 0.005 * 3
    finally:
        app.con.close()


def test_a_built_model_by_zone_filter_and_pore_volume(cfg, tmp_path):
    pytest.importorskip("lasio")
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    assert g["ok"], g
    app = ReviewApp(cfg, g["version_id"], token="T")
    try:
        d = app.data(g["version_id"])
        zone = views.zones(d)[0]["zone"]
        spec = {"fig": "property_stats", "weight": "pore_volume", "filter": {"zone": zone}}
        st, _, out = app.handle("POST", "/api/view", {"host": "", "x-review-token": "T"},
                                json.dumps({"spec": spec}).encode())
        res = json.loads(out)
        assert st == 200 and res["figure"] is None, res
        rows = _rows(res["stats"])
        f = views.filtered(res["spec"], d)
        assert rows[("PORO", None)]["mean"] == pytest.approx(D.stats(d["arrays"]["PORO"], f, "pore_volume")["mean"])
        assert rows[("PORO", None)]["total_weight"] > 0 and res["stats"]["filter"]["filter"] == {"zone": zone}
    finally:
        app.con.close()
