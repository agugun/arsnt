"""Bring your own geo model (#151): a grid from other software imported as a geo version, then res, wells, a deck and
a Flow run on it as on a built grid."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from arsnt.core.errors import ToolError
from arsnt.geo import grid_import as gi
from arsnt.servers.data_server import DataService
from arsnt.validators._util import read_array
from tests import grid_samples as gs
from tests.qc_paths import qc as qc_path  # noqa: E402


def _geo(cfg, vid):
    return DataService("geo", cfg).get_model(kind="geo", version_id=vid)


def _prop(cfg, vid, kw):
    m = _geo(cfg, vid)
    fid = next(p["file_id"] for p in m["tables"]["geo_properties"] if p["keyword"] == kw)
    path = DataService("geo", cfg).con.execute("SELECT path FROM files WHERE id = ?", (fid,)).fetchone()["path"]
    return path, np.asarray(read_array(path))


def approve(cfg, kind, vid):
    rv = DataService("reviewer", cfg)
    rid = rv.get_qc_report(kind=kind, version_id=vid)["qc_report"]["id"]
    assert rv.approve(kind=kind, version_id=vid, qc_report_file_id=rid)["ok"]


# ---------------------------------------------------------------- reading and checking
def test_cells_are_found_on_a_rotated_faulted_grid(tmp_path):
    g = gi.read_grdecl(gs.write_grdecl(tmp_path))
    cg = gi.check(g)
    for k in range(1, gs.NZ + 1):
        for j in range(1, gs.NY + 1):
            for i in range(1, gs.NX + 1):
                assert cg.locate(*gs.cell_centre(i, j, k), active_only=False) == (i, j, k)
    assert cg.locate(*gs.cell_centre(1, 1, 3)) is None              # inactive
    assert cg.locate(0.0, 0.0, 2000.0) is None                        # off the grid
    np.testing.assert_allclose(cg.volumes(), gs.DX * gs.DY * gs.DZ, rtol=1e-4)


def test_mapaxes_local_coordinates_are_located_from_map_points(tmp_path):
    files = gs.write_grdecl(tmp_path, mapaxes=True)
    text = files[0].read_text().replace("MAPAXES\n 0 1 0 0 1 0 /", "MAPAXES\n 1000 2001 1000 2000 1001 2000 /")
    files[0].write_text(text)                                         # local axes: origin (1000, 2000), not rotated
    g = gi.read_grdecl(files)
    assert g.mapaxes and not g.map_coords
    cg = gi.check(g)
    x, y, z = gs.cell_centre(2, 3, 1)
    assert cg.locate(x + 1000.0, y + 2000.0, z) == (2, 3, 1)


def test_refusals(tmp_path):
    files = gs.write_grdecl(tmp_path / "a")
    files[1].write_text(files[1].read_text() + "EQUALS\n 'PORO' 0.2 1 6 1 5 1 1 /\n/\n")
    with pytest.raises(ToolError, match="EQUALS in FIELD_PROPS.GRDECL: grid edits aren't imported"):
        gi.read_grdecl(files)
    files = gs.write_grdecl(tmp_path / "b", units=None)
    g = gi.read_grdecl(files)
    with pytest.raises(ToolError, match="doesn't say its units"):
        gi.to_units(g, None)
    g = gi.read_grdecl(gs.write_grdecl(tmp_path / "c", props_apart=True)[:1])     # geometry only
    with pytest.raises(ToolError, match="no porosity"):
        gi.check(g)
    g = gi.read_grdecl(gs.write_grdecl(tmp_path / "d"))
    g.zcorn = list(-gi.values(g.zcorn))                                             # elevations
    with pytest.raises(ToolError, match="depths are negative"):
        gi.check(g)
    g = gi.read_grdecl(gs.write_grdecl(tmp_path / "e"))
    z = gi.values(g.zcorn).reshape(2 * gs.NZ, -1)
    g.zcorn = z[::-1].reshape(-1)                                                  # k upwards
    with pytest.raises(ToolError, match="layers go up"):
        gi.check(g)
    g = gi.read_grdecl(gs.write_grdecl(tmp_path / "f"))
    g.arrays["SATNUM"] = np.zeros(g.ncell, dtype=int)
    with pytest.raises(ToolError, match="SATNUM is below 1 in 88 active cells"):
        gi._fill_regions(g)
    with pytest.raises(ToolError, match="not a grid file ARSNT reads"):
        gi.read_files([tmp_path / "f" / "FIELD_GRID.GRDECL", Path(__file__)])


def test_cells_without_values_are_made_inactive(tmp_path):
    """Petrel writes -9999 where a cell has no value, RESQML leaves NaN: such cells become inactive, their values 0."""
    g = gi.read_files(gs.write_grdecl(tmp_path / "a"))
    poro = gi.values(g.arrays["PORO"]).copy()
    poro[[0, 7]] = -9999.0
    g.arrays["PORO"] = poro
    permx = gi.values(g.arrays["PERMX"]).copy()
    permx[12] = np.nan
    g.arrays["PERMX"] = permx
    active_before = int(g.actnum.sum())
    gi._undefined(g)
    assert g.actnum[[0, 7, 12]].tolist() == [0, 0, 0] and int(g.actnum.sum()) == active_before - 3
    assert gi.values(g.arrays["PORO"])[[0, 7]].tolist() == [0.0, 0.0] and gi.values(g.arrays["PERMX"])[12] == 0.0
    assert any("3 cells with no PORO or PERMX" in n for n in g.notes)
    gi.check(g)                                          # still a usable grid


def test_feet_are_converted_to_the_study_units(tmp_path):
    g = gi.read_grdecl(gs.write_grdecl(tmp_path, units="FEET"))
    z0 = gi.values(g.zcorn).copy()
    assert gi.to_units(g, "METRIC") == "METRIC"
    np.testing.assert_allclose(gi.values(g.zcorn), z0 * 0.3048)
    assert g.length_unit == "METRES" and any("from feet to metres" in n for n in g.notes)
    g = gi.read_grdecl(gs.write_grdecl(tmp_path / "f", units="FEET"))
    assert gi.to_units(g, None) == "FIELD"                                          # kept as it is


# ---------------------------------------------------------------- the three formats
@pytest.mark.qc
def test_export_with_undefined_values_and_no_fault_multipliers(cfg):
    """As RMS and Petrel export: faults without MULTFLT, and -9999 where a cell has no value (#151, Volve and the
    CompStrat sample): the cells go inactive and the QC report is made."""
    files = gs.write_grdecl(cfg.file_store / "inbox" / "rms", multflt=False)
    text = files[1].read_text()
    head, rest = text.split("PORO\n", 1)
    first = rest.split("\n", 1)
    toks = first[0].split()
    toks[0] = toks[1] = "-9999"                              # cells (1,1,1) and (2,1,1)
    files[1].write_text(head + "PORO\n " + " ".join(toks) + "\n" + first[1])
    r = gi.import_geo_model(cfg, files, name="Undefined")
    assert r["ok"], r
    assert r["active_cells"] == 86 and r["faults"] == 1
    assert any("2 cells with no PORO or PERMX" in a for a in r["assumptions"])
    assert r["qc_findings"]["fail"] == 0, r["qc_findings"]
    poro = _prop(cfg, r["version_id"], "PORO")[1]
    assert poro[0] == 0.0 and poro[1] == 0.0


@pytest.mark.qc
def test_grdecl_import_makes_a_reviewed_geo_version(cfg):
    files = gs.write_grdecl(cfg.file_store / "inbox" / "petrel")
    r = gi.import_geo_model(cfg, files, name="Imported")
    assert r["ok"], r
    assert r["grid"] == "6 x 5 x 3" and r["active_cells"] == 88 and r["faults"] == 1
    assert r["regions"] == ["SATNUM"] and r["static_view"]
    assert r["pore_volume_rm3"] == pytest.approx(88 * gs.DX * gs.DY * gs.DZ * 0.18, rel=0.02)
    m = _geo(cfg, r["version_id"])
    h, t = m["header"], m["tables"]
    assert h["grid_type"] == "corner_point" and h["unit_system"] == "METRIC" and h["status"] == "qc_ready"
    assert h["origin"] == "built" and not h["source_deck_file_id"]
    assert {p["keyword"] for p in t["geo_properties"]} == {"PORO", "PERMX", "PERMY", "PERMZ"}
    assert {(f["fault_name"], f["face"]) for f in t["faults"]} == {("F1", "X")}
    assert t["fault_multipliers"][0]["mult"] == 0.1
    spec = h["spec_json"]["grid_import"]
    assert spec["format"] == "grdecl" and spec["left_out"] == ["FACIES"] and set(spec["regions"]) == {"SATNUM"}
    assert any("PERMZ = 0.1 x PERMX" in a for a in h["assumptions_json"])
    # the file's own number tokens are written back unchanged
    src = files[1].read_text().split("PERMX")[1].split("/")[0].split()
    out = Path(_prop(cfg, r["version_id"], "PERMX")[0]).read_text().split("/")[0].split()[1:]
    assert out == src
    summary = json.loads((qc_path(cfg, "geo_Imported_v1") / "qc_summary.json").read_text())
    assert summary["overall"] == "pass", summary["findings"]
    checks = {f["check"]: f for f in summary["findings"]}
    assert checks["Layers increase with depth (k down)"]["status"] == "pass"
    assert checks["Fault segments inside the grid"]["status"] == "pass"
    assert "88 of 90" in checks["Active cells"]["detail"]


def test_egrid_and_init_from_a_run_import_the_same_grid(cfg):
    a = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "g"), name="FromGrdecl")
    assert a["ok"] and a["static_view"], a
    sv = Path(a["static_view"])
    b = gi.import_geo_model(cfg, [sv, sv.with_suffix(".INIT")], name="FromEgrid")
    assert b["ok"], b
    assert b["active_cells"] == a["active_cells"] and b["grid"] == a["grid"]
    # the EGRID's coordinates are single precision: x, y to 0.5 m at these northings
    assert b["pore_volume_rm3"] == pytest.approx(a["pore_volume_rm3"], rel=1e-3)
    for kw in ("PORO", "PERMX"):
        act = gs.arrays()[2] > 0                    # a run's INIT holds the active cells only
        np.testing.assert_allclose(_prop(cfg, b["version_id"], kw)[1][act], _prop(cfg, a["version_id"], kw)[1][act],
                                   rtol=1e-6)
    h = _geo(cfg, b["version_id"])["header"]
    assert h["spec_json"]["grid_import"]["format"] == "egrid"
    assert any("single-precision COORD" in x for x in h["assumptions_json"])


def test_resqml_package_imports_in_map_coordinates(cfg):
    pytest.importorskip("resqpy")
    epc = gs.write_resqml(cfg.file_store / "inbox" / "resqml", z_up=True)
    r = gi.import_geo_model(cfg, [epc], name="FromResqml")
    assert r["ok"], r
    assert r["grid"] == "6 x 5 x 3" and r["active_cells"] == 88 and r["regions"] == ["SATNUM"]
    g = gi.read_files([epc])
    np.testing.assert_allclose(gi.check(g).corners(), gs.corner_points(), atol=1e-6)
    np.testing.assert_allclose(_prop(cfg, r["version_id"], "PERMX")[1], gs.arrays()[4])
    h = _geo(cfg, r["version_id"])["header"]
    assert any("local CRS" in x and "z up" in x for x in h["assumptions_json"])


def test_resqml_without_resqpy_says_how_to_add_it(tmp_path, monkeypatch):
    import builtins
    real = builtins.__import__

    def no_resqpy(name, *a, **k):
        if name.startswith("resqpy"):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_resqpy)
    (tmp_path / "x.epc").write_bytes(b"PK")
    with pytest.raises(ToolError, match=r"pip install 'arsnt\[resqml\]'"):
        gi.read_files([tmp_path / "x.epc"])


# ---------------------------------------------------------------- res, wells, deck and a run on the imported grid
def test_imported_grid_runs_with_regions_from_the_grid_and_wells_by_md(cfg, tmp_path):
    pytest.importorskip("opm.simulators")
    from arsnt.deck.build import build_deck
    from tests import spe1_models as hm
    from arsnt.res.pipeline import build_res_model
    from arsnt.sim.runner import run_deck, summary_values
    from arsnt.well.pipeline import build_well_model
    g = gi.import_geo_model(cfg, gs.write_grdecl(tmp_path / "in"), name="Field_Geo")
    assert g["ok"], g
    approve(cfg, "geo", g["version_id"])
    contacts = {"datum_depth": 2000.0, "datum_pressure": 200.0, "owc_depth": 2045.0}
    r = build_res_model(cfg, spec={"scal": [{"satnum": 1, "swc": 0.2}, {"satnum": 2, "swc": 0.25}],
                                   "contacts": contacts, "regions": {"SATNUM": {"from": "grid"}}},
                        name="Field_Res", geo_version_id=g["version_id"])
    assert r["ok"], r
    sat = DataService("res", cfg).get_model(kind="res", version_id=r["version_id"])["tables"]["res_properties"]
    path = DataService("res", cfg).con.execute("SELECT path FROM files WHERE id = ?",
                                               (sat[0]["file_id"],)).fetchone()["path"]
    np.testing.assert_array_equal(read_array(path), gs.arrays()[5])
    approve(cfg, "res", r["version_id"])
    f = hm.build_fluid(cfg, origin="built", name="Field_Oil")
    approve(cfg, "fluid", f["version_id"])
    # vertical wells through the centres of two columns, perforated by MD (MD = TVD)
    p1, i1 = gs.cell_centre(5, 4, 1), gs.cell_centre(2, 2, 1)
    pd.DataFrame([{"well_name": "P1", "type": "PRODUCER", "phase": "OIL", "x": p1[0], "y": p1[1], "ref_depth": 2000},
                  {"well_name": "I1", "type": "INJECTOR", "phase": "WATER", "x": i1[0], "y": i1[1], "ref_depth": 2000}]
                 ).to_csv(tmp_path / "wells.csv", index=False)
    # the pillars lean: a vertical well drifts across the column, so its path follows the cell centres instead
    sv = []
    for w, (i, j) in (("P1", (5, 4)), ("I1", (2, 2))):
        for k in (1, 2, 3):
            x, y, z = gs.cell_centre(i, j, k)
            sv.append({"well_name": w, "md": z, "x": x, "y": y, "tvd": z})
        sv.insert(len(sv) - 3, {**sv[-3], "md": 0.0, "tvd": 0.0})
    pd.DataFrame(sv).sort_values(["well_name", "md"]).to_csv(tmp_path / "surveys.csv", index=False)
    top_p1, bot_p1 = gs.cell_centre(5, 4, 1)[2], gs.cell_centre(5, 4, 2)[2]
    pd.DataFrame([{"well_name": "P1", "date": "2026-01-01", "top_md": top_p1, "bottom_md": bot_p1},
                  {"well_name": "I1", "date": "2026-01-01", "top_md": gs.cell_centre(2, 2, 2)[2],
                   "bottom_md": gs.cell_centre(2, 2, 3)[2]}]).to_csv(tmp_path / "perfs.csv", index=False)
    pd.DataFrame([{"well_name": "P1", "date": "2026-01-01", "control": "ORAT", "rate": 50, "bhp": 100},
                  {"well_name": "I1", "date": "2026-01-01", "control": "RATE", "rate": 60, "bhp": 350}]
                 ).to_csv(tmp_path / "ctl.csv", index=False)
    w = build_well_model(cfg, {"wells": str(tmp_path / "wells.csv"), "surveys": str(tmp_path / "surveys.csv"),
                               "perforations": str(tmp_path / "perfs.csv"), "controls": str(tmp_path / "ctl.csv")},
                         "Field_Wells", start_date="2026-01-01", geo_version_id=g["version_id"])
    assert w["ok"], w
    approve(cfg, "well", w["version_id"])
    d = build_deck({"name": "FieldImp", "fluid": "Field_Oil", "geo": "Field_Geo", "res": "Field_Res",
                    "well": "Field_Wells", "start_date": "2026-01-01", "years": 1, "report": "quarterly"}, cfg)
    assert d["ok"], d.get("validation_log")
    text = Path(d["path"]).read_text()
    assert "'P1' 5 4 1 2 " in text and "'I1' 2 2 2 3 " in text      # MD perforations -> cells on the rotated grid
    run = run_deck(d["path"], tmp_path / "run", cfg.flow_bin)
    assert run["ok"], run["log_tail"]
    v = summary_values(run["smspec"], ["FOPR"])
    assert v["FOPR"]["last"] == pytest.approx(50, rel=0.05)


# ---------------------------------------------------------------- in a study
@pytest.mark.qc
def test_study_imports_the_filed_grid_and_places_its_wells(cfg):
    from arsnt.cli import _study_build
    from arsnt.core import studies
    from arsnt.data.load import load
    con = DataService("data", cfg).con
    studies.init_study(con, cfg.studies_dir, "imp", "Does the imported grid hold the wells?", years=1)
    inbox = Path(studies._study(con, "imp")["folder"]) / "inbox"
    gs.write_grdecl(inbox / "petrel")
    sv = []
    for w, (i, j) in (("A-1", (5, 4)), ("A-2", (1, 5))):
        x, y, z = gs.cell_centre(i, j, 2)
        sv += [{"WELL": w, "MD": 0.0, "X": x, "Y": y, "TVD": 0.0}, {"WELL": w, "MD": z, "X": x, "Y": y, "TVD": z}]
    sv += [{"WELL": "FAR", "MD": md, "X": 0.0, "Y": 0.0, "TVD": md} for md in (0.0, 2100.0)]
    with pd.ExcelWriter(inbox / "well data.xlsx") as x:
        pd.DataFrame([{"WELL": w, "Type": "PRODUCER", "Phase": "OIL"} for w in ("A-1", "A-2", "FAR")]
                     ).to_excel(x, sheet_name="Wells", index=False)
        pd.DataFrame(sv).to_excel(x, sheet_name="Deviation", index=False)
    load(con, "imp")
    r = _study_build(cfg, con, "geo", "imp", grid_import={"files": [], "units": None, "grid_title": None})
    assert r["ok"], r
    h = _geo(cfg, r["version_id"])["header"]
    assert h["spec_json"]["data_source"] == {"study": "imp"} and h["unit_system"] == "METRIC"
    summary = json.loads((Path(r["qc_report"]).parent / "qc_summary.json").read_text())
    wells = next(f for f in summary["findings"] if f["check"] == "Well paths pass through the grid")
    assert wells["status"] == "warn" and "1 of 3 wells miss the grid (FAR)" in wells["detail"]
    with pytest.raises(ToolError, match="no grid file 'nope.grdecl'"):
        _study_build(cfg, con, "geo", "imp", grid_import={"files": ["nope.grdecl"]})
