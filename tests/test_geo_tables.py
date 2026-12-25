"""Grid summary and cell property tables (#516; GT01 and GT02 of agugun/arsnt-studio#98, rules Geo.GRID, Geo.PROP).

Unit tests on #109's 2 x 2 x 2 oracle and on #514's synthetic 4 x 3 x 4 model (tests/test_geo_filters.py), then the
views through Core's review app on an imported corner-point grid (tests/grid_samples.py) and on a built model."""
import json

import numpy as np
import pytest

from arsnt.geo import review_views as views
from arsnt.geo import tables as TB
from arsnt.geo.review_app import ReviewApp
from tests.test_geo_filters import model


def oracle():
    """#109's Geo.GRID oracle: a 2 x 2 x 2 grid, one cell masked."""
    m = model()
    shape = (2, 2, 2)
    act = np.ones(shape)
    act[0, 1, 1] = 0                                                      # global 3: (i, j, k) = (1, 1, 0)
    m.update(nx=2, ny=2, nz=2, layer_depths=None, areal=None,
             arrays={"ACTNUM": act, "PORO": np.arange(8, dtype=float).reshape(shape) / 10},
             keywords=["PORO"], spec={"surfaces": [], "layers": []})
    return m


def test_the_global_and_active_index_are_rule_geo_grid():
    t = TB.cells(oracle(), 0, 200)
    by = {r["global_index"]: r for r in t["rows"]}
    assert by[5]["ijk"] == [2, 1, 2]                                      # (1, 0, 1) 0-based -> 5
    assert sum(r["active"] for r in t["rows"]) == 7 and by[3]["active_index"] is None
    assert [by[g]["active_index"] for g in (0, 2, 4, 5, 7)] == [0, 2, 3, 4, 6]
    assert by[5]["values"] == {"PORO": 0.5} and by[3]["values"] == {"PORO": 0.3}     # stored, flagged inactive
    assert by[5]["depth"] is None and t["geometry"] is False                 # no geometry: said, not 0
    assert t["global_index"] == "i + nx * (j + ny * k), 0-based (i, j, k from 0)"


def test_rows_are_the_arrays_and_a_missing_value_is_null():
    m = model()
    t = TB.cells(m, 0, 5)
    assert [r["id"] for r in t["rows"]] == [0, 1, 2, 3, 4] and t["total"] == 48
    r0, r1 = t["rows"][0], t["rows"][1]
    assert (r0["active"], r0["active_index"]) == (False, None) and r1["active_index"] == 0
    assert r1["values"]["PORO"] is None and r1["values"]["SATNUM"] == 1 and r1["values"]["FACIES"] == 1
    assert r0["values"]["PERMX"] == pytest.approx(float(m["arrays"]["PERMX"][0, 0, 0]))
    assert (r1["depth"], r1["bulk_volume"]) == (1005.0, 50000.0) and r1["pore_volume"] is None
    r2 = t["rows"][2]
    assert r2["pore_volume"] == pytest.approx(50000.0 * 0.8 * float(m["arrays"]["PORO"][0, 0, 2]))
    assert t["units"] == {"depth": "m", "bulk_volume": "m3", "pore_volume": "rm3"}


def test_paging_a_cell_s_page_limits_and_the_filter():
    m = model()
    s = views.check_spec({"fig": "cells"}, m)
    assert s == {"fig": "cells", "version_id": 1, "limit": 200, "offset": 0}
    assert views.check_spec(s, m) == s
    last = views.view_stats(views.check_spec({"fig": "cells", "offset": 45}, m), m)
    assert [r["id"] for r in last["rows"]] == [45, 46, 47]
    c = views.check_spec({"fig": "cells", "limit": 10, "cell": [4, 3, 4]}, m)        # global 47
    assert (c["offset"], c["cell"]) == (40, [4, 3, 4]) and views.check_spec(c, m) == c
    assert views.view_stats(c, m)["cell"] == [4, 3, 4]
    for bad, msg in (({"limit": 0}, r"limit 0 is outside 1..1000"), ({"limit": 1001}, "outside 1..1000"),
                     ({"offset": 48}, r"offset 48 is outside 0..47"), ({"cell": [5, 1, 1]}, "cell i 5"),
                     ({"cell": [1, 1]}, r"\[i, j, k\]"), ({"color": 1}, "unknown argument")):
        with pytest.raises(Exception, match=msg):
            views.check_spec({"fig": "cells", **bad}, m)
    f = views.check_spec({"fig": "cells", "filter": {"zone": "Lower"}, "limit": 10}, m)
    t = views.view_stats(f, m)
    assert t["total"] == 24 and t["rows"][0]["id"] == 24 and t["filter"]["text"].startswith("24 of 47 active cells")
    with pytest.raises(Exception, match=r"cell \[1, 1, 1\] is not kept by the filter"):
        views.check_spec({"fig": "cells", "filter": {"zone": "Lower"}, "cell": [1, 1, 1]}, m)
    assert "cells" in views.meta(m)["filter"]["views"] and views.figure(f, m) is None


def test_the_summary_says_what_core_does_not_record():
    m = model()
    t = views.view_stats(views.check_spec({"fig": "grid_summary"}, m), m)
    rows = {r["key"]: r for r in t["rows"]}
    assert [rows[k]["value"] for k in ("nx", "ny", "nz", "cells_total", "cells_active", "cells_inactive")] == \
        [4, 3, 4, 48, 47, 1]
    assert rows["crs"]["value"] == rows["depth_datum"]["value"] == "not recorded"
    assert rows["depth_convention"] == {"key": "depth_convention", "label": "Depth convention",
                                        "value": "positive down (true vertical depth)", "unit": "m",
                                        "source": "ZCORN and the layer depths, as Eclipse writes them"}
    assert rows["zones"]["value"] == "Upper (layers 1-2), Lower (layers 3-4)"
    assert rows["coordinates"]["value"].startswith("regular areal grid: origin (0, 0), cells 100 x 50")
    assert rows["mapaxes"]["value"] == "not recorded"                     # no grid file in this model
    assert rows["property:PORO"]["value"] == "not recorded"                # no property records in this model
    assert views.check_spec({"fig": "grid_summary"}, m) == {"fig": "grid_summary", "version_id": 1}
    assert views.summarize({"fig": "grid_summary", "version_id": 1}, m)["rows"] == t["rows"]


def test_source_texts():
    assert TB.source_text({"kind": "constant", "value": 0.8}) == "constant 0.8"
    assert TB.source_text({"kind": "imported", "file": "PORO.inc", "sha256_matches": False}) == \
        "imported file PORO.inc, changed since it was registered (sha256 differs): not read"
    assert TB.source_text({"kind": "built", "file": "ntg.npy", "sha256_matches": True}) == \
        "file written by the build ntg.npy"
    assert TB.source_text(None) == "not recorded"


# ---------------------------------------------------------------- through the review app
def _view(app, spec):
    st, _, raw = app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())
    return st, json.loads(raw)


def test_an_imported_grid_has_both_tables(cfg):
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel", mapaxes=True), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    try:
        m = json.loads(app.handle("GET", f"/api/meta?version_id={r['version_id']}", {"host": ""})[2])
        assert m["views"][-4:] == ["grid_summary", "cells", "revision_compare", "property_stats"]
        st, res = _view(app, {"fig": "grid_summary"})
        assert st == 200 and res["figure"] is None, res
        rows = {x["key"]: x for x in res["stats"]["rows"]}
        assert rows["origin"]["value"] == "imported (grdecl) from FIELD_GRID.GRDECL, FIELD_PROPS.GRDECL"
        assert rows["mapaxes"]["value"] == "0.0 1.0 0.0 0.0 1.0 0.0"      # as Core's own grid file writes it
        assert (rows["gridunit"]["value"], rows["mapunits"]["value"]) == ("METRES", "none in the grid file")
        assert rows["property:ACTNUM"]["value"] == "imported file GRID.GRDECL (grid file)"
        assert rows["coordinates"]["value"] == "grid coordinates, located on the map through MAPAXES"
        assert rows["crs"]["value"] == "not recorded" and rows["cells_total"]["value"] == 90
        src = res["stats"]["sources"]
        assert src["PORO"]["kind"] == "imported" and src["PORO"]["sha256_matches"] is True
        assert rows["property:SATNUM"]["value"].startswith("imported file ")
        st, res = _view(app, {"fig": "cells", "limit": 10, "cell": [1, 1, 3]})
        assert st == 200 and res["figure"] is None, res
        row = next(x for x in res["stats"]["rows"] if x["ijk"] == [1, 1, 3])
        d = app.data(r["version_id"])
        assert row["active"] is False and row["global_index"] == 60 and res["spec"]["offset"] == 60
        assert row["values"]["PORO"] == pytest.approx(float(d["arrays"]["PORO"][2, 0, 0]))
        assert row["depth"] is not None and row["bulk_volume"] is not None              # the corner-point geometry
        assert _view(app, res["spec"])[1]["stats"] == res["stats"]                          # Core's echo, sent back
    finally:
        app.con.close()


def test_a_built_model_says_it_was_built(cfg, tmp_path):
    pytest.importorskip("lasio")
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    assert g["ok"], g
    app = ReviewApp(cfg, g["version_id"], token="T")
    try:
        st, res = _view(app, {"fig": "grid_summary"})
        assert st == 200, res
        rows = {x["key"]: x for x in res["stats"]["rows"]}
        assert rows["origin"]["value"] == "built by ARSNT from tops and logs"
        assert rows["coordinates"]["value"].startswith("regular areal grid")
        assert {s["kind"] for s in res["stats"]["sources"].values() if s} <= {"built", "constant"}
        st, res = _view(app, {"fig": "cells", "limit": 3})
        assert st == 200 and len(res["stats"]["rows"]) == 3 and res["stats"]["rows"][0]["depth"] is not None
        assert "cells" in views.summarize(res["spec"], app.data(g["version_id"]))["shows"]
    finally:
        app.con.close()
