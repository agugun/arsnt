"""Geo volumes by layer, zone and region, and region maps (#504; G07/G08 of agugun/arsnt-studio#98).

Unit tests on in-memory review data with hand-computed volumes, then the views through Core's review app on an
imported corner-point grid with SATNUM (tests/grid_samples.py) and on a built model, against the QC notebooks' own
volumes."""
import json

import numpy as np
import pytest

from arsnt.geo import review_views as views
from arsnt.geo import volumes as VOL
from arsnt.geo.review_app import ReviewApp
from arsnt.notebooks import geo_import_qc_lib as iq
from arsnt.notebooks import geo_qc_lib as gq


def model(unit_system="METRIC", ntg=True, extra=None):
    """3 x 2 x 2 cells of 10 x 20 m; layer 1 is 5 m thick (bulk 1,000 m3 a cell), layer 2 10 m (2,000 m3).
    ACTNUM 0 at (i 1, j 1, k 2); PORO 0.2 / 0.1 by layer, missing at (i 3, j 2, k 1); NTG 0.5 / 0.8 by layer;
    SATNUM 1 for i 1-2, 2 for i 3; zones Upper (layer 1) and Lower (layer 2)."""
    nz, ny, nx = 2, 2, 3
    k = np.arange(nz)[:, None, None] * np.ones((nz, ny, nx))
    i = np.arange(nx)[None, None, :] * np.ones((nz, ny, nx))
    act = np.ones((nz, ny, nx))
    act[1, 0, 0] = 0
    poro = np.where(k == 0, 0.2, 0.1)
    poro[0, 1, 2] = np.nan
    arrays = {"ACTNUM": act, "PORO": poro, "SATNUM": np.where(i <= 1, 1.0, 2.0), **(extra or {})}
    if ntg:
        arrays["NTG"] = np.where(k == 0, 0.5, 0.8)
    th = np.where(k == 0, 5.0, 10.0)
    ld = np.concatenate([np.zeros((1, ny, nx)), np.cumsum(th, axis=0)]) + 2000.0
    return {"model_name": "M", "version_id": 1, "version": 1, "nx": nx, "ny": ny, "nz": nz, "arrays": arrays,
            "keywords": sorted(a for a in arrays if a != "ACTNUM"), "layer_depths": ld,
            "areal": {"x0": 0.0, "y0": 0.0, "dx": 10.0, "dy": 20.0}, "header": {"unit_system": unit_system},
            "spec": {"surfaces": ["Upper", "Lower", "Base"], "layers": [1, 1]}}


def _rows(t):
    return {r["group"]: (r["active_cells"], r["bulk"], r["net"], r["pore"]) for r in t["rows"]}


def test_volumes_by_layer_zone_and_region_are_the_hand_computed_ones():
    d = model()
    by_layer = VOL.table(d, "layer", views.zones(d))
    assert _rows(by_layer) == {"1": (6, 6000.0, 3000.0, pytest.approx(500.0)),      # one cell has no PORO
                               "2": (5, 10000.0, 8000.0, pytest.approx(800.0))}     # one cell inactive
    assert by_layer["rows"][0]["missing_poro"] == 1 and by_layer["rows"][0]["mean_poro_by_cell"] == pytest.approx(0.2)
    assert by_layer["cells"] == {"inactive": 1, "no_geometry": 0}
    assert _rows(VOL.table(d, "zone", views.zones(d))) == {"Upper": (6, 6000.0, 3000.0, pytest.approx(500.0)),
                                                         "Lower": (5, 10000.0, 8000.0, pytest.approx(800.0))}
    by_region = VOL.table(d, "SATNUM")
    assert _rows(by_region) == {"1": (7, 10000.0, 6800.0, pytest.approx(880.0)),
                                "2": (4, 6000.0, 4200.0, pytest.approx(420.0))}
    assert [r["region"] for r in by_region["rows"]] == [1, 2]
    # the same cells whichever way they're grouped: the totals agree, and each grouping's rows add up to them
    for t in (by_layer, VOL.table(d, "zone", views.zones(d)), by_region):
        assert (t["totals"]["active_cells"], t["totals"]["bulk"], t["totals"]["net"]) == (11, 16000.0, 11000.0)
        assert t["totals"]["pore"] == pytest.approx(1300.0)
        for m in ("active_cells", "bulk", "net", "pore"):
            assert sum(r[m] for r in t["rows"]) == pytest.approx(t["totals"][m])
    assert by_layer["units"] == {"bulk": "m3", "net": "m3", "pore": "rm3"}
    assert "PORO taken as net porosity" in by_layer["convention"] and by_layer["notes"] == []


def test_without_ntg_net_is_bulk_and_it_is_said():
    t = VOL.table(model(ntg=False), "layer")
    assert [r["net"] for r in t["rows"]] == [r["bulk"] for r in t["rows"]]
    assert t["totals"]["pore"] == pytest.approx(5 * 1000 * 0.2 + 5 * 2000 * 0.1)
    assert any("NTG 1" in n for n in t["notes"]) and "missing_ntg" not in t["totals"]


def test_units_follow_the_version_and_an_unrecorded_one_is_said():
    assert VOL.table(model("FIELD"), "layer")["units"] == {"bulk": "ft3", "net": "ft3", "pore": "rft3"}
    t = VOL.table(model(None), "layer")
    assert t["units"] is None and any("records no unit system" in n for n in t["notes"])


def test_active_cells_without_a_region_value_are_their_own_row():
    d = model()
    d["arrays"]["SATNUM"][0, 0, 0] = np.nan
    t = VOL.table(d, "SATNUM")
    assert t["rows"][-1]["group"] == "no value" and t["rows"][-1]["active_cells"] == 1
    assert sum(r["bulk"] for r in t["rows"]) == t["totals"]["bulk"] == 16000.0


def test_volume_groups_need_geometry():
    d = model()
    assert views.volume_groups(d) == ["layer", "zone", "SATNUM"] and "volumes" in views.figs(d)
    flat = {**model(), "layer_depths": None, "areal": None}
    assert views.volume_groups(flat) == [] and "volumes" not in views.figs(flat)


def test_revisions_are_matched_by_group_never_by_position():
    this, base = model(), model()
    base["arrays"]["SATNUM"] = np.where(base["arrays"]["SATNUM"] == 2, 3.0, 1.0)     # region 2 is 3 in the base
    c = VOL.compare(VOL.table(this, "SATNUM"), VOL.table(base, "SATNUM"))
    assert [(r["group"], r["in"]) for r in c] == [("1", "both"), ("2", "this"), ("3", "base")]
    assert c[0]["bulk"] == {"this": 10000.0, "base": 10000.0, "difference": 0.0}
    assert c[1]["pore"]["base"] is None and c[1]["pore"]["difference"] is None
    assert c[2]["active_cells"] == {"this": None, "base": 4, "difference": None}


def test_the_qc_notebooks_pore_volume_is_the_shared_one():
    d = model()
    assert np.allclose(gq.cell_pore_volume(d), VOL.cell_volumes(VOL.cell_bulk(d), d["arrays"]["PORO"],
                                                                 d["arrays"]["NTG"])["pore"], equal_nan=True)


# ---------------------------------------------------------------- through the review app
def _view(app, spec):
    st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())
    return st, json.loads(raw)


def _meta(app, vid):
    return json.loads(app.handle("GET", f"/api/meta?version_id={vid}", {"host": ""})[2])


@pytest.fixture
def imported(cfg):
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    files = gs.write_grdecl(cfg.file_store / "inbox" / "petrel")
    r = gi.import_geo_model(cfg, files, name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    yield app, r, files
    app.con.close()


def test_an_imported_grid_offers_volumes_by_layer_and_region(imported, cfg):
    from tests.qc_paths import qc as qc_path
    app, r, _ = imported
    vid = r["version_id"]
    m = _meta(app, vid)
    assert "volumes" in m["views"] and m["regions"] == ["SATNUM"]
    assert m["volumes"]["by"] == ["layer", "SATNUM"] and m["volumes"]["units"]["pore"] == "rm3"
    totals = {}
    for by in m["volumes"]["by"]:
        st, res = _view(app, {"fig": "volumes", "by": by})
        assert st == 200, res
        assert res["spec"] == {"fig": "volumes", "version_id": vid, "by": by}
        totals[by] = res["stats"]["totals"]
        assert [t["type"] for t in res["figure"]["data"]] == ["bar", "bar", "bar"]
    assert totals["layer"] == totals["SATNUM"] and totals["layer"]["active_cells"] == 88
    assert round(totals["layer"]["pore"]) == r["pore_volume_rm3"]                    # the import's own number (rounded)
    st, res = _view(app, {"fig": "volumes", "by": "SATNUM"})
    assert [g["group"] for g in res["stats"]["rows"]] == ["1", "2"]
    # the import QC notebook's volumes are the same numbers
    data = iq.load(qc_path(cfg, "geo_Imported_v1") / "payload.json")
    assert iq.volumes(data)["pore_volume"].sum() == pytest.approx(totals["layer"]["pore"], rel=1e-12)
    assert iq.volumes(data)["bulk"].sum() == pytest.approx(totals["layer"]["bulk"], rel=1e-12)
    st, res = _view(app, {"fig": "volumes", "by": "FACIES"})
    assert st == 400 and "not available" in res["message"]


def test_a_region_map_has_one_colour_per_id(imported):
    app, r, _ = imported
    st, res = _view(app, {"fig": "layer_map", "kw": "SATNUM", "layer": 1, "log": True})
    assert st == 200 and res["spec"]["log"] is False                    # region IDs are never on a log scale
    hm = res["figure"]["data"][0]
    assert hm["colorbar"]["tickvals"] == [1.0, 2.0] and (hm["zmin"], hm["zmax"]) == (0.5, 2.5)
    assert len({c for _, c in hm["colorscale"]}) == 2 and "SATNUM %{z:.0f}" in hm["hovertemplate"]
    st, res = _view(app, {"fig": "section", "kw": "SATNUM", "along": "x", "cell": [1, 1]})
    assert st == 200 and res["figure"]["data"][0]["colorbar"]["tickvals"] == [1.0, 2.0]
    s = views.summarize({"fig": "layer_map", "version_id": r["version_id"], "kw": "SATNUM", "layer": 3, "log": False},
                        app.data(r["version_id"]))
    assert s["regions"] == {"1": 13, "2": 15}                          # two inactive cells in layer 3, region 1
    st, res = _view(app, {"fig": "layer_map", "kw": "PORO", "layer": 1})
    assert res["figure"]["data"][0]["colorscale"][0][1] != res["figure"]["data"][0]["colorscale"][-1][1]   # unchanged


def test_a_volume_bar_locates_its_layer_and_a_revision_compares_by_group(imported, cfg):
    from arsnt.geo import grid_import as gi
    app, r, files = imported
    loc = json.loads(app.handle("POST", "/api/locate", {"host": ""}, json.dumps(
        {"spec": {"fig": "volumes", "by": "layer"}, "role": "volumes", "point": {"x": 2.0, "y": 1.0, "text": "2"}}
    ).encode())[2])
    assert loc["anchor"] == {"layer": 2}
    r2 = gi.import_geo_model(cfg, files, name="Imported")               # the same grid again: version 2
    assert r2["ok"], r2
    st, res = _view(app, {"fig": "volumes", "version_id": r2["version_id"], "by": "SATNUM",
                          "base_version_id": r["version_id"]})
    assert st == 200, res
    assert [c["in"] for c in res["stats"]["compare"]] == ["both", "both"]
    assert all(c["bulk"]["difference"] == 0 for c in res["stats"]["compare"])
    assert "minus" in res["figure"]["layout"]["title"]["text"]


def test_a_built_model_offers_volumes_by_zone_equal_to_its_qc(cfg, tmp_path):
    pytest.importorskip("lasio")
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    assert g["ok"], g
    app = ReviewApp(cfg, g["version_id"], token="T")
    try:
        m = _meta(app, g["version_id"])
        assert m["volumes"]["by"][:2] == ["layer", "zone"]
        st, res = _view(app, {"fig": "volumes", "by": "zone"})
        assert st == 200, res
        q = gq.volumes(app.data(g["version_id"]))
        assert [r["group"] for r in res["stats"]["rows"]] == list(q["zone"])
        assert [r["bulk"] for r in res["stats"]["rows"]] == pytest.approx(list(q["bulk_rm3"]), rel=1e-12)
        assert [r["pore"] for r in res["stats"]["rows"]] == pytest.approx(list(q["pore_volume_rm3"]), rel=1e-12)
        assert "hcpv" not in json.dumps(res["stats"]).lower()             # D2: no HCPV here
    finally:
        app.con.close()
