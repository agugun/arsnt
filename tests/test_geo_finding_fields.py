"""Geo QC findings carry the value they judged, the limits they applied and where those are set (#529; GT05 of
agugun/arsnt-studio#98).

Every value and limit comes from what the check already compares: its status is unchanged, and the observed value
against the limits gives that same status. A check that compares nothing, or an "n/a" finding, has none of them.
Other domains' findings are unchanged."""
import json

import numpy as np
import pandas as pd
import pytest

from arsnt.notebooks import geo_import_qc_lib as gi
from arsnt.notebooks import geo_qc_lib as gq
from arsnt.notebooks import qc_lib
from tests.test_geo_finding_identity import by_check, imported

ORDER = {"pass": 0, "warn": 1, "fail": 2}


def _breaks(value, lim):
    v, x = value, lim["value"]
    return {"above": v > x, "below": v < x, "at or below": v <= x}[lim["when"]]


def implied(f):
    """The status the finding's own observed value and limits give: the worst limit it breaks, else pass."""
    o, worst = f["observed"], "pass"
    for lim in f["limits"]:
        vals = [o["min"], o["max"]] if "min" in o else [o["value"]]
        if any(_breaks(v, lim) for v in vals) and ORDER[lim["status"]] > ORDER[worst]:
            worst = lim["status"]
    return worst


def assert_consistent(findings, descriptive=()):
    for f in findings:
        if f["status"] == "n/a" or f["check"] in descriptive or f["check"] == "check could run":
            assert not {"observed", "limits", "evidence"} & set(f), f
            continue
        assert {"observed", "limits", "evidence"} <= set(f), f
        assert implied(f) == f["status"], f
        assert f["evidence"]["source"] and f["evidence"]["basis"], f
        json.dumps(f, allow_nan=False)                                   # JSON numbers, no numpy, no NaN


# ---------------------------------------------------------------- the record
def test_the_fields_are_optional_and_json_numbers():
    assert qc_lib.finding("a", "b", "pass", "c") == {"area": "a", "check": "b", "status": "pass", "detail": "c"}
    f = qc_lib.finding("a", "b", "warn", "c", observed=qc_lib.observed_value(np.float64(0.52), "largest PORO"),
                       limits=[qc_lib.limit("warn", "above", np.float32(0.4))],
                       evidence=qc_lib.evidence_of("m.X", "why the check says"))
    assert f["observed"] == {"value": 0.52, "unit": None, "what": "largest PORO"}
    assert f["limits"] == [{"status": "warn", "when": "above", "value": pytest.approx(0.4), "unit": None}]
    assert type(qc_lib.observed_value(np.int64(3), "n")["value"]) is int
    assert qc_lib.observed_value(float("nan"), "n")["value"] is None
    assert list(qc_lib.findings_frame([f]).columns) == ["area", "check", "status", "detail"]


# ---------------------------------------------------------------- imported grids
def test_imported_grid_checks_carry_their_constants_and_values():
    top = np.array([np.full((2, 3), 2000.0), np.full((2, 3), 2010.0)])
    bottom = top + 10.0
    bottom[1, 0, 0] = top[1, 0, 0] + 0.004                         # collapsed
    poro = np.full((2, 2, 3), 0.2)
    poro[0, 0, 1] = 0.52
    permx = np.full((2, 2, 3), 100.0)
    permx[1, 0, 2] = 25000.0
    permz = permx * 0.1
    permz[0, 1, 0] = 150.0
    ntg = np.full((2, 2, 3), 0.8)
    ntg[0, 1, 1] = 1.2
    d = imported(top, bottom, PORO=poro, PERMX=permx, PERMZ=permz, NTG=ntg)
    g, p = by_check(gi.grid_checks(d)), by_check(gi.property_checks(d))
    thin = g["No collapsed active cells"]
    assert thin["observed"] == {"value": pytest.approx(0.004), "unit": "m", "what": "thinnest active cell"}
    assert thin["limits"] == [{"status": "warn", "when": "below", "value": gi.THIN_M, "unit": "m"}]
    assert thin["evidence"]["source"] == "geo_import_qc_lib.THIN_M"
    hi = p["Porosity within 0-0.4"]
    assert hi["observed"]["value"] == pytest.approx(0.52) and hi["limits"][0]["value"] == gi.PORO_HIGH
    assert hi["evidence"] == {"source": "geo_import_qc_lib.PORO_HIGH",
                              "basis": "porosity above this is unusual for reservoir rock"}
    k = p["Permeability up to 20,000 mD"]
    assert k["observed"] == {"value": 25000.0, "unit": "mD", "what": "largest PERMX of an active cell"}
    assert k["limits"] == [{"status": "warn", "when": "above", "value": gi.PERM_HIGH, "unit": "mD"}]
    assert p["kv/kh at most 1"]["observed"]["value"] == pytest.approx(1.5)
    n = p["Net to gross within 0-1"]
    assert (n["observed"]["min"], n["observed"]["max"]) == (pytest.approx(0.8), pytest.approx(1.2))
    assert [x["when"] for x in n["limits"]] == ["below", "above"] and n["status"] == "fail"
    assert_consistent(gi.grid_checks(d) + gi.property_checks(d), descriptive=("Grid orientation", "Cell sizes"))


def test_passing_imported_checks_carry_them_too_and_status_is_unchanged():
    d = imported(PORO=np.full((2, 2, 3), 0.2), PERMX=np.full((2, 2, 3), 50.0))
    f = gi.grid_checks(d) + gi.property_checks(d) + gi.volume_checks(d)
    assert_consistent(f, descriptive=("Grid orientation", "Cell sizes"))
    by = by_check(f)
    assert by["Porosity within 0-0.4"]["status"] == "pass" and by["Porosity within 0-0.4"]["observed"]["value"] == 0.2
    assert by["Net to gross"]["status"] == "n/a" and "observed" not in by["Net to gross"]
    pv = by["Pore volume"]
    assert pv["observed"]["unit"] == "rm3" and pv["observed"]["value"] == pytest.approx(gi.volumes(d).pore_volume.sum())


def test_faults_wells_layers_and_files():
    act = np.ones((2, 2, 3), dtype=int)
    act[1] = 0
    d = imported(actnum=act, PORO=np.full((2, 2, 3), 0.2))
    d["faults"] = [{"fault_name": "F1", "i1": 1, "i2": 1, "j1": 1, "j2": 2, "k1": 1, "k2": 2, "face": "X"},
                   {"fault_name": "F2", "i1": 4, "i2": 4, "j1": 1, "j2": 1, "k1": 1, "k2": 1, "face": "X"}]
    d["multipliers"] = [{"fault_name": "F9", "value": 0.1}]
    d["files"] = [{"keyword": "PORO", "same": False}, {"keyword": "GRID", "same": True}]
    d["well_paths"] = pd.DataFrame([{"well_name": "OFF", "md": 0.0, "x": 9000.0, "y": 9000.0, "tvd": 2000.0},
                                    {"well_name": "OFF", "md": 10.0, "x": 9000.0, "y": 9000.0, "tvd": 2010.0}])
    d["wells"] = gi.place_wells(d)
    f = gi.fault_checks(d) + gi.well_checks(d) + gi.volume_checks(d) + gi.file_checks(d)
    assert_consistent(f)
    by = by_check(f)
    assert by["Fault segments inside the grid"]["observed"]["value"] == 1
    assert by["MULTFLT on known faults"]["observed"]["value"] == 1
    assert by["Well paths pass through the grid"]["observed"]["value"] == 1
    assert by["Every layer has active cells"]["observed"]["value"] == 1
    assert by["Grid and arrays are the registered files"]["observed"]["value"] == 1
    assert by_check(gi.fault_checks({**d, "faults": []}))["Faults"]["status"] == "n/a"
    assert "observed" not in by_check(gi.fault_checks({**d, "faults": []}))["Faults"]


# ---------------------------------------------------------------- built models (QC notebook payload)
@pytest.mark.qc
def test_built_model_checks_carry_their_constants_and_values(tmp_path, cfg):
    from tests.qc_paths import qc as qc_path
    from tests.test_geo_qc_notebook import build
    g = build(cfg, tmp_path)
    data = gq.load(qc_path(cfg, "geo_FieldG_Geo_v1") / "payload.json", cfg.database, g["version_id"])
    f = gq.run_all_checks(data)
    assert_consistent(f, descriptive=("PERMY = PERMX", "PERMZ / PERMX = kv/kh"))
    by = by_check(f)
    s = by["Surfaces honour the well tops"]
    mf = gq.tops_misfit(data)
    assert s["observed"]["value"] == pytest.approx(mf["misfit"].abs().max()) and s["observed"]["unit"] == "m"
    assert [(x["status"], x["value"]) for x in s["limits"]] == [("warn", gq.TOP_WARN), ("fail", gq.TOP_FAIL)]
    w = by["Model phi matches the upscaled logs at the wells"]
    assert [x["value"] for x in w["limits"]] == list(gq.WELL_TOL["phi"])
    assert w["evidence"]["source"] == "geo_qc_lib.WELL_TOL['phi']"
    assert w["observed"]["value"] == pytest.approx(gq.at_wells(data)["d_phi"].abs().max())
    c = by["PORO not held at the build's clip limits"]
    assert c["limits"][0]["value"] == gq.CLIP_WARN and "PHI_CLIP" in c["evidence"]["source"]
    m = by["Model mean porosity close to the log mean"]
    assert m["limits"][0]["value"] == gq.MEAN_PHI_WARN
    for name in ("PERMY = PERMX", "PERMZ / PERMX = kv/kh"):         # np.allclose: no single value compared
        assert "observed" not in by[name]
    stored = by_check(json.loads((qc_path(cfg, "geo_FieldG_Geo_v1") / "qc_summary.json").read_text())["findings"])
    assert stored["Surfaces honour the well tops"]["limits"] == s["limits"]      # in the report the notebook wrote


@pytest.mark.qc
def test_served_findings_carry_them(cfg):
    from arsnt.geo import grid_import as gim
    from arsnt.geo.review_app import ReviewApp
    from tests import grid_samples as gs
    r = gim.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "petrel"), name="Imported")
    assert r["ok"], r
    app = ReviewApp(cfg, r["version_id"], token="T")
    try:
        st, _, out = app.handle("GET", "/api/meta", {"host": "", "x-review-token": "T"}, b"")
        served = by_check(json.loads(out)["findings"])
        poro = served["Porosity within 0-0.4"]
        assert poro["limits"] == [{"status": "warn", "when": "above", "value": 0.4, "unit": None}]
        assert poro["evidence"]["source"] == "geo_import_qc_lib.PORO_HIGH"
    finally:
        app.con.close()


def test_other_domains_are_unchanged():
    from arsnt.notebooks import res_qc_lib, well_qc_lib  # noqa: F401  (their findings use the same helper)
    import inspect
    for mod in (res_qc_lib, well_qc_lib):
        assert "observed=" not in inspect.getsource(mod) and "evidence_of" not in inspect.getsource(mod)
