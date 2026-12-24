"""Vertical property profiles down a cell column (#509; G06 and rule Geo.PROP of agugun/arsnt-studio#98).

Unit tests on #506's hand-built corner-point grid (tests/test_geo_grid_quality.py), then the view through Core's
review app on an imported corner-point grid (tests/grid_samples.py) and on a built model."""
import json

import numpy as np
import pytest

from arsnt.geo import profiles as PR
from arsnt.geo import review_views as views
from arsnt.geo.review_app import ReviewApp
from arsnt.notebooks import geo_qc_lib as gq
from tests.test_geo_grid_quality import model


def flagged(**header):
    """#506's 3 x 1 x 2 grid, PORO 0.2, with PORO missing at (2, 1, 1) and 1.2 (above the QC limit) at (3, 1, 1)."""
    m = model(**header)
    m["arrays"]["PORO"][0, 0, 1] = np.nan
    m["arrays"]["PORO"][0, 0, 2] = 1.2
    return m


def test_a_column_tells_inactive_missing_and_pinched_cells_apart():
    t = PR.column(flagged(), "PORO", 1, 1)
    (l1, l2) = t["rows"]
    assert (l1["state"], l1["pinched"], l1["value"]) == ("inactive", True, 0.2)    # the value Core has, not drawn
    assert (l2["state"], l2["top"], l2["base"], l2["thickness"]) == ("value", 1005.0, 1015.0, 10.0)
    assert t["counts"] == {"active_with_value": 1, "inactive": 1, "missing": 0, "pinched": 1}
    assert t["transitions"] == [{"between": [1, 2], "depth": 1005.0, "change": None,
                                 "why": "a cell without a value on either side"}]
    m = PR.column(flagged(), "PORO", 2, 1)
    assert [r["state"] for r in m["rows"]] == ["missing", "value"] and m["rows"][0]["value"] is None
    assert m["rows"][1]["thickness"] == -2.0                                       # the inverted cell, as it is
    assert m["unit"] == "m" and "mean depth" in m["depth_basis"]


def test_transitions_are_listed_and_only_existing_limits_count():
    t = PR.column(flagged(), "PORO", 3, 1)
    assert t["transitions"][0]["change"] == pytest.approx(0.2 - 1.2)
    assert t["outside_qc_limits"] == [{"limit": "above 0.4 (check 'Porosity within 0-0.4')", "layers": [1]},
                                      {"limit": "at or below 0 (check 'Active cells have porosity')", "layers": []}]
    assert "anomal" not in json.dumps(t)                                         # D3: never flagged


def test_the_figure_draws_steps_bands_and_lines():
    m = flagged()
    spec = {"fig": "profile", "version_id": 1, "kw": "PORO", "column": [2, 1], "log": False}
    fig = PR.figure(spec, m).to_plotly_json()
    tr = fig["data"][0]
    assert tr["meta"] == {"role": "profile", "kw": "PORO"}
    assert list(tr["y"]) == [1005.0, 1003.0, None] and list(tr["x"]) == [0.2, 0.2, None]   # layer 2 only
    shapes = fig["layout"]["shapes"]
    assert [s["name"] for s in shapes if s["type"] == "rect"] == ["layer 1 missing"]
    assert fig["layout"]["yaxis"]["autorange"] == "reversed" and fig["layout"]["yaxis"]["title"]["text"] == "TVD (m)"
    f = PR.figure({**spec, "column": [1, 1]}, m).to_plotly_json()
    names = [s["name"] for s in f["layout"]["shapes"]]
    assert "layer 1 pinched" in names and not [n for n in names if n.endswith("inactive")]  # no depth range: a line


def test_a_field_version_labels_depth_in_feet():
    m = flagged()
    m["header"]["unit_system"] = "FIELD"
    fig = PR.figure({"fig": "profile", "kw": "PORO", "column": [1, 1]}, m).to_plotly_json()
    assert fig["layout"]["yaxis"]["title"]["text"] == "TVD (ft)"
    m["header"].pop("unit_system")
    assert PR.figure({"fig": "profile", "kw": "PORO", "column": [1, 1]}, m).to_plotly_json()["layout"]["yaxis"][
        "title"]["text"] == "TVD (unit not recorded)"
    assert gq.depth_title({"header": {"unit_system": "FIELD"}}) == "TVD (ft)"


def test_check_spec_and_locate():
    m = flagged()
    m["arrays"]["SATNUM"] = np.ones((2, 1, 3))
    m["keywords"] = ["PORO", "SATNUM"]
    assert "profile" in views.figs(m)
    assert views.check_spec({"fig": "profile"}, m) == {"fig": "profile", "version_id": 1, "kw": "PORO", "log": False,
                                                       "column": [1, 1]}
    assert views.check_spec({"fig": "profile", "kw": "SATNUM", "log": True, "column": [3, 1]}, m)["log"] is False
    for bad, msg in (({"kw": "PERMX"}, "not in this model"), ({"column": [4, 1]}, "column i"),
                     ({"well": "W1"}, "no well")):
        with pytest.raises(Exception, match=msg):
            views.check_spec({"fig": "profile", **bad}, m)
    spec = views.check_spec({"fig": "profile", "column": [1, 1]}, m)
    assert views.locate(spec, m, "profile", {"x": 0.2, "y": 1010.0}) == {"cell": [1, 1, 2], "kw": "PORO"}
    assert views.locate(spec, m, "profile", {"x": 0.2, "y": 900.0}) == {"column": [1, 1]}
    inv = views.check_spec({"fig": "profile", "column": [2, 1]}, m)     # inverted layer 2 (1005 to 1003) overlaps 1
    assert views.locate(inv, m, "profile", {"x": 0.2, "y": 1004.0}) == {"cell": [2, 1, 1], "kw": "PORO"}  # first down


# ---------------------------------------------------------------- through the review app
def _view(app, spec):
    st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())
    return st, json.loads(raw)


def test_an_imported_grid_has_column_profiles_and_no_well(cfg):
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    try:
        m = json.loads(app.handle("GET", f"/api/meta?version_id={r['version_id']}", {"host": ""})[2])
        assert "profile" in m["views"] and m["wells"] == []
        st, res = _view(app, {"fig": "profile", "kw": "PORO", "column": [1, 1]})
        assert st == 200, res
        rows = res["stats"]["rows"]
        assert [x["state"] for x in rows] == ["value", "value", "inactive"]      # (1, 1, 3) is inactive in the sample
        assert all(a["base"] > a["top"] for a in rows) and rows[1]["top"] == pytest.approx(rows[0]["base"])
        assert res["stats"]["well"] is None and res["stats"]["unit"] == "m"
        data = app.data(r["version_id"])
        assert rows[0]["value"] == pytest.approx(float(data["arrays"]["PORO"][0, 0, 0]))
        st, res = _view(app, {"fig": "profile", "well": "W1"})
        assert st == 400
    finally:
        app.con.close()


def test_a_built_model_profile_at_a_well_matches_the_well_view(cfg, tmp_path):
    pytest.importorskip("lasio")
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    assert g["ok"], g
    app = ReviewApp(cfg, g["version_id"], token="T")
    try:
        d = app.data(g["version_id"])
        well = sorted(views.meta(d)["wells"])[0]
        st, res = _view(app, {"fig": "profile", "well": well, "kw": "PORO"})
        assert st == 200, res
        spec = res["spec"]
        assert spec["well"] == well and spec["column"]
        assert _view(app, spec)[1]["spec"] == spec                             # Core's echo, sent back, is accepted
        bad = {**spec, "column": [spec["column"][0] % d["nx"] + 1, spec["column"][1]]}
        assert _view(app, bad)[0] == 400                                       # a column that isn't the well's
        w = gq.fig_well(d, well)
        model = next(t for t in w.data if t.name == "model cell" and (t.xaxis or "x") == "x")
        steps = [v for v in res["figure"]["data"][0]["x"] if v is not None]
        assert steps == pytest.approx(list(model.x))                            # the same model column as fig_well
        assert [v for v in res["figure"]["data"][0]["y"] if v is not None] == pytest.approx(list(model.y))
        names = [t.get("name") for t in res["figure"]["data"]]
        assert "log samples" in names and "upscaled" in names
        zones = [a["text"] for a in res["figure"]["layout"].get("annotations", [])]
        assert set(d["spec"]["surfaces"]) <= set(zones)
        ld = d["layer_depths"]
        i, j = spec["column"]
        assert res["stats"]["rows"][0]["top"] == pytest.approx(float(ld[0, j - 1, i - 1]))
        loc = json.loads(app.handle("POST", "/api/locate", {"host": ""}, json.dumps(
            {"spec": spec, "role": "profile", "point": {"x": 0.2, "y": float(ld[0, j - 1, i - 1]) + 0.01}}).encode()
        )[2])
        assert loc.get("anchor", {}).get("cell") == [i, j, 1], loc
        assert w.layout.yaxis.title.text == "TVD (m)"
    finally:
        app.con.close()
