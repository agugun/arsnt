"""Revision comparison, cell for cell (#524; GT06 and G10 of agugun/arsnt-studio#98).

Known answers on #514's synthetic 4 x 3 x 4 model (tests/test_geo_filters.py): a base and a version with changes
made by hand in known cells. Through Core's review app on a preview: tests/test_geo_review_preview.py."""
import copy

import numpy as np
import pytest

from arsnt.geo import review_views as views
from arsnt.geo import revisions as RV
from arsnt.geo.review_diff import _change
from tests.test_geo_filters import model


def pair():
    """base (version id 1) and this (version id 2). In this, against the base:
      PORO   +0.05 at (2, 2, 2), -0.02 at (3, 3, 3), missing at (1, 1, 4); still missing at (2, 1, 1)
      PERMX  x (1 + 1e-7) at (4, 1, 1): below D2's rule
      SATNUM 2 -> 1 at (4, 3, 1)
      ACTNUM cell (1, 1, 2) inactive (PORO there 0.9, never compared)
      PERMZ  in this only; FACIES in the base only"""
    base = model()
    this = copy.deepcopy(base)
    this["version_id"], this["version"] = 2, 2
    a = this["arrays"]
    a["PORO"][1, 1, 1] += 0.05
    a["PORO"][2, 2, 2] -= 0.02
    a["PORO"][3, 0, 0] = np.nan
    a["PERMX"][0, 0, 3] *= 1 + 1e-7
    a["SATNUM"][0, 2, 3] = 1.0
    a["ACTNUM"][1, 0, 0] = 0
    a["PORO"][1, 0, 0] = 0.9
    a["PERMZ"] = a["PERMX"] * 0.1
    del a["FACIES"]
    this["keywords"] = ["NTG", "PERMX", "PERMZ", "PORO", "SATNUM"]
    return this, base


def test_d2_is_the_version_diff_s_rule_cell_by_cell():
    rng = np.random.default_rng(524)
    old = 10 ** rng.uniform(-3, 4, 4000)
    new = old * (1 + rng.choice([0, 1e-7, 2e-6, 4e-6, 9e-6, 4e-5, 1e-4, 3e-4, 1e-2], old.size))
    new[:50] = np.round(old[:50], 3)                                          # values rounded as a file stores them
    got = RV.changed(new, old)
    want = np.array([_change(float(o), float(n)) != 0.0 for o, n in zip(old, new)])
    assert (got == want).all() and 0 < got.sum() < got.size
    assert list(RV.changed([np.nan, np.nan, 1.0, 2.0], [np.nan, 1.0, np.nan, 2.0])) == [False, True, True, False]


def test_the_table_s_known_answers():
    this, base = pair()
    s = views.check_spec({"fig": "revision_compare", "base_version_id": 1}, this, base)
    assert s == {"fig": "revision_compare", "version_id": 2, "base_version_id": 1} and views.check_spec(s, this, base) == s
    t = views.view_stats(s, this, base)
    assert views.figure(s, this, base=base) is None
    assert t["activity"] == {"active_both": 46, "active_only_this": 0, "active_only_base": 1, "inactive_both": 1}
    rows = {r["keyword"]: r for r in t["rows"]}
    assert list(rows) == ["FACIES", "NTG", "PERMX", "PERMZ", "PORO", "SATNUM"]
    p = rows["PORO"]
    assert (p["compared"], p["changed"], p["unchanged"], p["missing_in_one"]) == (46, 3, 43, 1)
    assert p["delta"] == {"count": 2, "min": -0.02, "mean": pytest.approx(0.015), "max": 0.05}
    assert rows["PERMX"]["changed"] == 0 and rows["PERMX"]["delta"] is None and rows["NTG"]["changed"] == 0
    assert (rows["SATNUM"]["kind"], rows["SATNUM"]["changed"], rows["SATNUM"]["delta"]) == ("region", 1, None)
    assert (rows["PERMZ"]["presence"], rows["PERMZ"]["changed"]) == ("this", None)
    assert (rows["FACIES"]["presence"], rows["FACIES"]["kind"]) == ("base", "region")
    assert all(r["unit"] is None for r in t["rows"]) and t["basis"]["unit"] == "not recorded by Core"
    assert t["basis"]["changed"].startswith("two values are equal when they agree to 5 significant digits")
    assert (t["this"]["version_id"], t["base"]["version_id"], t["grid"]) == (2, 1, [4, 3, 4])
    assert views.summarize(s, this, base)["rows"] == t["rows"]
    assert "revision_compare" in views.meta(this)["views"]
    assert "revision_compare" not in views.meta(this)["filter"]["views"]


def test_what_the_table_refuses():
    this, base = pair()
    with pytest.raises(Exception, match="base_version_id is the version to compare with"):
        views.check_spec({"fig": "revision_compare"}, this, base)
    other = copy.deepcopy(base)
    other["model_name"] = "N"
    with pytest.raises(Exception, match="same model"):
        views.check_spec({"fig": "revision_compare", "base_version_id": 1}, this, other)
    feet = copy.deepcopy(base)
    feet["header"]["unit_system"] = "FIELD"
    for fig, extra in (("revision_compare", {}), ("diff_map", {"kw": "PORO", "layer": 1})):
        with pytest.raises(Exception, match=r"unit systems differ \(METRIC and FIELD\)"):
            views.check_spec({"fig": fig, "base_version_id": 1, **extra}, this, feet)
    relayered = copy.deepcopy(base)
    relayered["spec"]["layers"] = [1, 3]                                       # same NZ, other layering
    with pytest.raises(Exception, match="can't be compared one for one"):
        views.check_spec({"fig": "revision_compare", "base_version_id": 1}, this, relayered)
    with pytest.raises(Exception, match="unknown argument"):
        views.check_spec({"fig": "revision_compare", "base_version_id": 1, "filter": {"zone": "Upper"}}, this, base)


def test_the_diff_map_counts_over_the_cells_active_in_both():
    this, base = pair()
    s = views.check_spec({"fig": "diff_map", "base_version_id": 1, "kw": "PORO", "layer": 2}, this, base)
    st = views.view_stats(s, this, base)
    assert st["changed"] == {"count": 1, "compared": 11, "of": "cells"}         # (2, 2, 2); (1, 1, 2) not compared
    assert st["activity_changed"] == {"count": 1, "of": "cells"}
    assert st["range"]["max"] == pytest.approx(0.05) and st["range"]["min"] == 0.0     # 0.9 - base ignored
    fig = views.figure(s, this, base=base)
    main, grey = fig.data[0], fig.data[1]
    assert grey.meta == {"role": "activity_changed"} and grey.showscale is False
    assert np.isnan(main.z[0][0]) and grey.z[0][0] == 1.0 and main.zmax == pytest.approx(0.05)
    a = views.locate(s, this, "activity_changed", {"x": 50.0, "y": 25.0})
    assert a == {"cell": [1, 1, 2], "kw": "PORO"}
    assert views.active_in(s, this, base, a) == {"this": False, "base": True}
    sm = views.summarize(s, this, base)
    assert sm["changed"] == st["changed"] and sm["range"] == st["range"]
    one = views.figure(views.check_spec({"fig": "diff_map", "base_version_id": 1, "kw": "PORO", "layer": 3},
                                        this, base), this, base=base)
    assert len([t for t in one.data if (t.meta or {}).get("role") == "activity_changed"]) == 0   # none on layer 3
