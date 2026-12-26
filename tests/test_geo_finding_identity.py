"""Geo QC findings record the cells, layers, wells and zones they are about (#497).

The checks, thresholds, statuses and detail text are unchanged: a finding gains "affects" only where its check
already determines what it is about, and only when it warns or fails. Cells are 1-based [i, j, k] in global order
(i fastest, then j, then k), at most qc_lib.CELL_LIMIT per finding with the exact count.
"""
import json

import numpy as np
import pandas as pd
import pytest

from arsnt.geo.cells import CornerGrid
from arsnt.notebooks import geo_import_qc_lib as gi
from arsnt.notebooks import geo_qc_lib as gq
from arsnt.notebooks import qc_lib


# ---------------------------------------------------------------- the record
def test_cells_are_listed_one_based_in_global_order_with_the_exact_count():
    mask = np.zeros((2, 2, 3), dtype=bool)                     # [k, j, i]
    mask[1, 0, 1] = mask[0, 1, 0] = mask[0, 0, 2] = True
    assert qc_lib.cells_affected(mask) == {"count": 3, "ijk": [[3, 1, 1], [1, 2, 1], [2, 1, 2]],
                                           "truncated": False}
    assert qc_lib.cells_affected(np.zeros((1, 1, 1), dtype=bool)) is None


def test_the_cell_list_is_bounded_and_the_count_is_not():
    mask = np.ones((3, 20, 20), dtype=bool)                    # 1,200 cells
    c = qc_lib.cells_affected(mask)
    assert qc_lib.CELL_LIMIT == 1000
    assert c["count"] == 1200 and c["truncated"] is True and len(c["ijk"]) == 1000
    assert c["ijk"][0] == [1, 1, 1] and c["ijk"][1] == [2, 1, 1] and c["ijk"][20] == [1, 2, 1]
    assert c["ijk"][-1] == [20, 10, 3]                         # the 1,000th in global order


def test_a_finding_without_identity_is_as_before():
    assert qc_lib.finding("grid", "Active cells", "pass", "8 of 8") == \
        {"area": "grid", "check": "Active cells", "status": "pass", "detail": "8 of 8"}
    assert "affects" not in qc_lib.finding("a", "b", "warn", "c", {"cells": None, "wells": []})
    f = qc_lib.finding("a", "b", "warn", "c", {"wells": ["W1"], "layers": []})
    assert f["affects"] == {"wells": ["W1"]}
    assert list(qc_lib.findings_frame([f]).columns) == ["area", "check", "status", "detail"]


# ---------------------------------------------------------------- imported grid checks
def corner_grid(top, bottom, actnum=None, dx=100.0):
    """A corner-point grid with vertical pillars; top and bottom are per cell [k, j, i]."""
    nz, ny, nx = top.shape
    coord = [v for j in range(ny + 1) for i in range(nx + 1) for v in (i * dx, j * dx, 0.0, i * dx, j * dx, 5000.0)]
    zc = np.zeros((2 * nz, 2 * ny, 2 * nx))
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                zc[2 * k, 2 * j:2 * j + 2, 2 * i:2 * i + 2] = top[k, j, i]
                zc[2 * k + 1, 2 * j:2 * j + 2, 2 * i:2 * i + 2] = bottom[k, j, i]
    return CornerGrid(nx, ny, nz, coord, zc.ravel(), None if actnum is None else np.asarray(actnum).ravel())


def imported(top=None, bottom=None, actnum=None, **arrays):
    shape = (2, 2, 3)
    top = np.array([np.full(shape[1:], 2000.0), np.full(shape[1:], 2010.0)]) if top is None else top
    bottom = top + 10.0 if bottom is None else bottom
    return {"grid": corner_grid(top, bottom, actnum), "arrays": arrays, "nx": 3, "ny": 2, "nz": 2,
            "unit_system": "METRIC", "well_paths": pd.DataFrame(columns=["well_name", "md", "x", "y", "tvd"])}


def by_check(findings):
    return {f["check"]: f for f in findings}


def test_inverted_and_collapsed_active_cells_are_named():
    top = np.array([np.full((2, 3), 2000.0), np.full((2, 3), 2010.0)])
    bottom = top + 10.0
    bottom[0, 1, 2] = top[0, 1, 2] - 2.0                        # cell (3, 2, 1) upside down
    bottom[1, 0, 0] = top[1, 0, 0] + 0.001                      # cell (1, 1, 2) collapsed
    bottom[1, 1, 1] = top[1, 1, 1] + 0.001                      # cell (2, 2, 2) collapsed but inactive
    act = np.ones((2, 2, 3), dtype=int)
    act[1, 1, 1] = 0
    f = by_check(gi.grid_checks(imported(top, bottom, act)))
    inv = f["Layers increase with depth (k down)"]
    assert inv["status"] == "fail" and inv["detail"] == "1 active cells have their bottom above their top"
    assert inv["affects"] == {"cells": {"count": 1, "ijk": [[3, 2, 1]], "truncated": False}}
    thin = f["No collapsed active cells"]
    assert thin["status"] == "warn" and thin["detail"].startswith("1 active cells thinner than")
    assert thin["affects"]["cells"]["ijk"] == [[1, 1, 2]]       # the inactive one is not at fault
    for name in ("Active cells", "Grid orientation", "Depth range", "Cell sizes"):
        assert "affects" not in f[name]


def test_property_cells_outside_the_checked_ranges_are_named():
    poro = np.full((2, 2, 3), 0.2)
    poro[0, 0, 1], poro[1, 1, 2], poro[1, 0, 0] = 0.45, 0.0, 0.5   # (2,1,1) high, (3,2,2) zero, (1,1,2) inactive
    permx = np.full((2, 2, 3), 100.0)
    permx[1, 0, 2] = 25000.0
    permz = permx * 0.1
    permz[0, 1, 0] = 150.0                                      # kv/kh 1.5 at (1, 2, 1)
    ntg = np.full((2, 2, 3), 0.8)
    ntg[0, 1, 1] = 1.2
    act = np.ones((2, 2, 3), dtype=int)
    act[1, 0, 0] = 0
    f = by_check(gi.property_checks(imported(actnum=act, PORO=poro, PERMX=permx, PERMZ=permz, NTG=ntg)))
    assert f["Porosity within 0-0.4"]["detail"] == "1 active cells above 0.4 (max 0.450)"
    assert f["Porosity within 0-0.4"]["affects"]["cells"]["ijk"] == [[2, 1, 1]]
    assert f["Active cells have porosity"]["affects"]["cells"]["ijk"] == [[3, 2, 2]]
    assert f["Permeability up to 20,000 mD"]["affects"]["cells"]["ijk"] == [[3, 1, 2]]
    assert f["kv/kh at most 1"]["status"] == "warn" and f["kv/kh at most 1"]["affects"]["cells"]["ijk"] == [[1, 2, 1]]
    ntg_f = f["Net to gross within 0-1"]
    assert ntg_f["status"] == "fail" and ntg_f["affects"]["cells"] == {"count": 1, "ijk": [[2, 2, 1]],
                                                                        "truncated": False}


def test_passing_property_checks_record_nothing():
    f = gi.property_checks(imported(PORO=np.full((2, 2, 3), 0.2), PERMX=np.full((2, 2, 3), 50.0)))
    assert all("affects" not in x for x in f)
    assert {x["status"] for x in f} == {"pass", "n/a"}


def test_layers_without_active_cells_and_wells_off_the_grid_are_named():
    act = np.ones((2, 2, 3), dtype=int)
    act[1] = 0                                                  # layer 2 all inactive
    d = imported(actnum=act, PORO=np.full((2, 2, 3), 0.2))
    v = by_check(gi.volume_checks(d))
    assert v["Every layer has active cells"]["affects"] == {"layers": [2]}
    assert "affects" not in v["Pore volume"]
    d["well_paths"] = pd.DataFrame([
        {"well_name": "IN", "md": 0.0, "x": 150.0, "y": 50.0, "tvd": 2000.0},
        {"well_name": "IN", "md": 20.0, "x": 150.0, "y": 50.0, "tvd": 2009.0},     # layer 1: active
        {"well_name": "DEEP", "md": 0.0, "x": 50.0, "y": 150.0, "tvd": 2012.0},
        {"well_name": "DEEP", "md": 5.0, "x": 50.0, "y": 150.0, "tvd": 2018.0},    # layer 2: inactive only
        {"well_name": "OFF", "md": 0.0, "x": 9000.0, "y": 9000.0, "tvd": 2000.0},
        {"well_name": "OFF", "md": 10.0, "x": 9000.0, "y": 9000.0, "tvd": 2010.0}])
    d["wells"] = gi.place_wells(d)
    w = by_check(gi.well_checks(d))
    assert w["Well paths pass through the grid"]["affects"] == {"wells": ["OFF"]}
    assert w["Well paths reach active cells"]["affects"] == {"wells": ["DEEP"]}


def test_statuses_and_details_match_the_checks_without_identity():
    """The same findings as before once affects is set aside (a regression guard on every import check)."""
    top = np.array([np.full((2, 3), 2000.0), np.full((2, 3), 2010.0)])
    bottom = top + 10.0
    bottom[0, 0, 0] = top[0, 0, 0] - 1.0
    poro = np.full((2, 2, 3), 0.2)
    poro[1, 1, 1] = 0.0
    d = imported(top, bottom, PORO=poro, PERMX=np.full((2, 2, 3), 30000.0))
    extra = ("affects", "observed", "limits", "evidence")             # #497, #529: fields beside the finding
    got = [{k: v for k, v in f.items() if k not in extra} for f in gi.grid_checks(d) + gi.property_checks(d)]
    assert [(f["check"], f["status"]) for f in got] == [
        ("Active cells", "pass"), ("Layers increase with depth (k down)", "fail"), ("No collapsed active cells", "pass"),
        ("Grid orientation", "pass"), ("Depth range", "pass"), ("Cell sizes", "pass"),
        ("Porosity within 0-0.4", "pass"), ("Active cells have porosity", "warn"),
        ("Permeability up to 20,000 mD", "warn"), ("Net to gross", "n/a")]
    assert all(set(f) == {"area", "check", "status", "detail"} for f in got)


# ---------------------------------------------------------------- built models, as stored and served (QC notebook)
@pytest.mark.qc
def test_build_checks_name_clipped_and_out_of_range_cells_layers_and_wells(tmp_path, cfg):
    from tests.qc_paths import qc as qc_path
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    data = gq.load(qc_path(cfg, "geo_FieldG_Geo_v1") / "payload.json", cfg.database, g["version_id"])
    arr = data["arrays"]
    nz, ny, nx = arr["PORO"].shape
    poro = np.full(arr["PORO"].shape, 0.2)                    # inside the clip range everywhere ...
    held = np.zeros_like(poro, dtype=bool)
    held.flat[: max(2, int(0.02 * poro.size))] = True          # ... but 2 % on the upper limit: above CLIP_WARN
    poro[held] = gq.PHI_CLIP[1]
    ntg = np.full_like(poro, 0.7)
    ntg[nz - 1, ny - 1, nx - 1] = 1.3
    data["arrays"] = {**arr, "PORO": poro, "NTG": ntg}
    f = by_check(gq.property_checks(data))
    clip = f["PORO not held at the build's clip limits"]
    assert clip["status"] == "warn" and clip["affects"]["cells"]["count"] == int(held.sum())
    assert clip["affects"]["cells"]["ijk"][0] == [1, 1, 1]
    assert f["NTG within 0-1"]["status"] == "fail"
    assert f["NTG within 0-1"]["affects"]["cells"]["ijk"] == [[nx, ny, nz]]

    data["upscaled"] = data["upscaled"][data["upscaled"]["layer"] != 5]
    w = by_check(gq.well_checks(data))
    assert w["Every layer has log data"]["affects"] == {"layers": [5]}


@pytest.mark.qc
def test_a_pinched_zone_is_named_in_the_stored_report_and_served_unchanged(tmp_path, cfg):
    from arsnt.core import db
    from arsnt.geo import review_views as V
    from arsnt.geo.pipeline import build_geo_model
    from tests.qc_paths import qc as qc_path
    from tests.test_geo_modeler import SPEC, write_inputs
    tops, logs = write_inputs(tmp_path)
    t = pd.read_csv(tops)
    t.loc[(t["well_name"] == "D") & (t["surface"] == "MidRes"), "tvd"] = 2010.0   # above TopRes at D
    t.to_csv(tops, index=False)
    g = build_geo_model(cfg, tops=tops, logs=logs, spec=SPEC, name="FieldX_Geo")
    assert g["ok"], g
    summary = qc_path(cfg, "geo_FieldX_Geo_v1") / "qc_summary.json"
    st = by_check(json.loads(summary.read_text())["findings"])
    zone = st["Zone TopRes is not pinched to the minimum thickness"]
    assert zone["status"] == "warn" and zone["affects"] == {"zones": ["TopRes"]}

    con = db.connect(cfg.database)
    try:
        data = V.load_version(cfg, con, g["version_id"])
        served = by_check(V.meta(data)["findings"])
        assert served["Zone TopRes is not pinched to the minimum thickness"]["affects"] == {"zones": ["TopRes"]}
        key = "surfaces: Zone TopRes is not pinched to the minimum thickness"
        assert V.describe({"finding": key}, data)["finding"]["affects"] == {"zones": ["TopRes"]}

        # a report written before #497: no affects, read as before (identity not recorded)
        old = json.loads(summary.read_text())
        old["findings"] = [{k: v for k, v in f.items() if k != "affects"} for f in old["findings"]]
        summary.write_text(json.dumps(old))
        data = V.load_version(cfg, con, g["version_id"])
        assert all("affects" not in f for f in V.meta(data)["findings"])
        assert V.describe({"finding": key}, data)["finding"]["status"] == "warn"
    finally:
        con.close()
