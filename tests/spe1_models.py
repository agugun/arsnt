"""Models on SPE1's numbers, built through the modelers as the tests need them: new versions with names of their own,
several versions of one model, drafts not yet approved. The SPE1 study (tests/spe1_template.py) reads its models from
the deck; these are made the way an engineer's are. In METRIC units: the fluid modeler makes METRIC models only, and
a deck takes its units from its fluid model, so the other three are METRIC too. SPE1's numbers, converted:

- geo: SPE1's 10 x 10 x 3 grid, 1000 x 1000 ft (304.8 m) cells from 8325 ft, porosity 0.3 and permeability 500,
  50 and 200 mD by layer, its layers 20, 30 and 50 ft thick: a DZ array, as SPE1's deck gives it (wells placed by
  measured depth find their layers in it since #369);
- res: Corey SCAL, SPE1's rock (3e-6 1/psi at 14.7 psia) and contacts (4800 psia at 8400 ft, the OWC at 8450 ft,
  below the grid);
- well: SPE1's producer PROD (10,10, layer 3, 20000 stb/d, 1000 psia) and gas injector INJ (1,1, layer 1,
  100000 Mscf/d), in group G1. The injector's BHP limit, 9014 psia (621 bar), is above the example oil's PVT table
  (20-400 bar): it is 400 bar;
- fluid: ARSNT's example oil from its lab report template, not SPE1's PVT tables.

Each is validated, given a QC report and submitted for review; a reviewer approves it.
"""
from __future__ import annotations

from pathlib import Path

from arsnt.fluid.excel import read_lab_report, write_template
from arsnt.fluid.pipeline import build_fluid_model
from arsnt.reports.simple_report import geo_report, well_report
from arsnt.servers.data_server import DataService
from arsnt.servers.data_server import wrap as dwrap
from arsnt.servers.pvt_server import PVTService

FLUID, GEO, RES, WELLS = "SPE1M_FLUID", "SPE1M_GEO", "SPE1M_RES", "SPE1M_WELLS"
FT, PSI, STB, MSCF = 0.3048, 0.0689475729, 0.158987294928, 28.316846592   # m, bar, sm3, sm3
GRID = dict(nx=10, ny=10, nz=3, dx=1000 * FT, dy=1000 * FT, dz=None, tops=8325 * FT)
DZ = tuple(t * FT for t in (20, 30, 50))
LAYERS = {"DZ": DZ, "PERMX": (500.0, 50.0, 200.0), "PERMY": (500.0, 50.0, 200.0), "PERMZ": (500.0, 50.0, 200.0)}
PORO = 0.3
DATUM_DEPTH, DATUM_P, OWC = 8400 * FT, 4800 * PSI, 8450 * FT
START = "2015-01-01"


def _ok(r):
    if not r.get("ok"):
        raise RuntimeError(r.get("message") or r.get("spoken_summary") or str(r))
    return r


def build_fluid(cfg, pvt: PVTService | None = None, origin: str = "built", name: str = FLUID,
                unit_system: str = "METRIC") -> dict:
    """ARSNT's example oil, from its lab report template in unit_system (the model is METRIC either way)."""
    path = cfg.inbox / f"{name}_lab_report.xlsx"
    write_template(path, example=True, unit_system=unit_system)
    fi, gaps = read_lab_report(path)
    r = build_fluid_model(fi, name, data=DataService("fluid", cfg), pvt=pvt or PVTService(cfg), origin=origin,
                          user_description="ARSNT's example oil", gaps=gaps)
    return _ok(r)


def _layer_file(folder: Path, kw: str, values) -> Path:
    n = GRID["nx"] * GRID["ny"]
    p = folder / f"{kw}.INC"
    p.write_text(f"{kw}\n " + " ".join(f"{n}*{v:g}" for v in values) + " /\n")
    return p


def build_geo(cfg, origin: str = "built", name: str = GEO) -> dict:
    svc = DataService("geo", cfg)
    D = lambda n, **k: _ok(dwrap(svc, n)(**k))  # noqa: E731
    v = D("create_version", kind="geo", model_name=name, origin=origin,
          header={"unit_system": "METRIC", "grid_type": "cartesian", **GRID, "user_description": "SPE1's grid",
                  "assumptions_json": ["SPE1's layers: thickness and permeability by layer"]})
    vid = v["version_id"]
    folder = cfg.file_store / "models" / "geo" / f"{name}_v{v['version']}"
    folder.mkdir(parents=True, exist_ok=True)
    rows = [dict(keyword="PORO", const_value=PORO), dict(keyword="NTG", const_value=1.0)]
    for kw, values in LAYERS.items():
        fid = D("register_file", path=str(_layer_file(folder, kw, values)), kind="property")["file_id"]
        rows.append(dict(keyword=kw, file_id=fid))
    D("write_tables", kind="geo", version_id=vid, table="geo_properties", rows=rows)
    val = D("run_validator", kind="geo", version_id=vid)
    m = svc.get_model(kind="geo", version_id=vid)
    pv = GRID["nx"] * GRID["ny"] * GRID["dx"] * GRID["dy"] * sum(DZ) * PORO
    metrics = {"grid": "10 x 10 x 3 cartesian, 304.8 x 304.8 m, layers 6.1, 9.1 and 15.2 m", "active cells": 300,
               "pore volume (rm3)": f"{pv:,.0f}"}
    rep = geo_report(cfg.file_store / "qc" / f"geo_{name}_v{v['version']}.html", model=m["header"], metrics=metrics,
                     assumptions=m["header"]["assumptions_json"], warnings=val["warnings"], swof=[], sgof=[])
    rid = D("register_file", path=str(rep), kind="qc_report")["file_id"]
    D("submit_for_review", kind="geo", version_id=vid, qc_report_file_id=rid, metrics=metrics)
    return {"version_id": vid, "version": v["version"], "qc_report": str(rep)}


def build_res(cfg, geo_version_id: int, origin: str = "built", name: str = RES) -> dict:
    """Corey SCAL (Swc 0.12, Sorw 0.2, Sorg 0.1), SPE1's rock and contacts, on geo_version_id."""
    from arsnt.res.pipeline import build_res_model
    return build_res_model(cfg, name=name, geo_version_id=geo_version_id, origin=origin,
                           description="Corey SCAL, SPE1's rock and contacts",
                           spec={"scal": {"swc": 0.12, "sorw": 0.2, "sorg": 0.1, "sgc": 0.05, "nw": 2.0, "now": 2.0,
                                          "ng": 2.0, "nog": 2.0, "krw_max": 0.4, "krg_max": 0.8,
                                          "source": "Corey, for the tests"},
                                 "rock": {"p_ref": 14.7 * PSI, "cr": 3e-6 / PSI},
                                 "contacts": {"datum_depth": DATUM_DEPTH, "datum_pressure": DATUM_P, "owc_depth": OWC}})


def build_res_model_with(cfg, geo_version_id: int, name: str = "SPE1M_RES_ROCK", **spec) -> int:
    """build_res's model with spec entries replaced (for example rock as a list), submitted for review; its id."""
    from arsnt.res.pipeline import build_res_model
    base = {"scal": {"swc": 0.12, "sorw": 0.2, "sorg": 0.1, "sgc": 0.05}, "rock": {"p_ref": 14.7 * PSI, "cr": 3e-6 / PSI},
            "contacts": {"datum_depth": DATUM_DEPTH, "datum_pressure": DATUM_P, "owc_depth": OWC}}
    return _ok(build_res_model(cfg, name=name, geo_version_id=geo_version_id, description="build_res, varied",
                               spec=base | spec))["version_id"]


def build_wells(cfg, geo_version_id: int, name: str = WELLS) -> dict:
    svc = DataService("well", cfg)
    D = lambda n, **k: _ok(dwrap(svc, n)(**k))  # noqa: E731
    v = D("create_version", kind="well", model_name=name, origin="built",
          header={"unit_system": "METRIC", "geo_version_id": geo_version_id, "start_date": START,
                  "user_description": "SPE1's wells",
                  "assumptions_json": ["IJK completions on SPE1's grid", "prediction only, no history"]})
    vid = v["version_id"]
    D("write_tables", kind="well", version_id=vid, table="well_groups", rows=[
        dict(group_name="G1", parent_group="FIELD")])
    D("write_tables", kind="well", version_id=vid, table="wells", rows=[
        dict(well_name="PROD", well_type="PRODUCER", preferred_phase="OIL", group_name="G1", head_i=10, head_j=10,
             ref_depth=DATUM_DEPTH),
        dict(well_name="INJ", well_type="INJECTOR", preferred_phase="GAS", group_name="G1", head_i=1, head_j=1,
             ref_depth=8335 * FT)])
    D("write_tables", kind="well", version_id=vid, table="well_completions", rows=[
        dict(well_name="PROD", event_date=START, i=10, j=10, k1=3, k2=3, diameter=0.5 * FT),
        dict(well_name="INJ", event_date=START, i=1, j=1, k1=1, k2=1, diameter=0.5 * FT)])
    D("write_tables", kind="well", version_id=vid, table="well_events", rows=[
        dict(well_name="PROD", event_date=START, mode="PREDICTION", control="ORAT", oil_rate=20000 * STB,
             bhp=1000 * PSI),
        dict(well_name="INJ", event_date=START, mode="PREDICTION", control="RATE", inj_rate=100000 * MSCF,
             bhp=400.0)])
    val = D("run_validator", kind="well", version_id=vid)
    m = svc.get_model(kind="well", version_id=vid)
    t = m["tables"]
    rep = well_report(cfg.file_store / "qc" / f"well_{name}_v{v['version']}.html", model=m["header"],
                      wells=t["wells"], completions=t["well_completions"], events=t["well_events"],
                      assumptions=m["header"]["assumptions_json"], warnings=val["warnings"])
    rid = D("register_file", path=str(rep), kind="qc_report")["file_id"]
    D("submit_for_review", kind="well", version_id=vid, qc_report_file_id=rid, metrics={"wells": 2})
    return {"version_id": vid, "version": v["version"], "qc_report": str(rep)}


# ---------------------------------------------------------------- the deck from these models, built once per run
DECK_NAME = "SPE1M"


def build(cfg) -> dict:
    """The four models in cfg's workspace, each approved by a person (the reviewer) on its QC report, and their deck:
    three years, monthly. Its initial state waits for acceptance. Returns the deck build's result with "models"."""
    from arsnt.deck.build import build_deck
    rv = DataService("reviewer", cfg)
    models = {"fluid": build_fluid(cfg)["version_id"]}
    models["geo"] = build_geo(cfg)["version_id"]
    models["res"] = _ok(build_res(cfg, models["geo"]))["version_id"]
    models["well"] = build_wells(cfg, models["geo"])["version_id"]
    for kind, vid in models.items():
        if rv.get_model(kind=kind, version_id=vid)["header"]["status"] != "approved":
            rid = rv.get_qc_report(kind=kind, version_id=vid)["qc_report"]["id"]
            _ok(rv.approve(kind=kind, version_id=vid, qc_report_file_id=rid))
    rv.con.close()
    d = _ok(build_deck({"name": DECK_NAME, "fluid": FLUID, "geo": GEO, "res": RES, "well": WELLS, "years": 3,
                        "report": "monthly", "requirement": "the history-matching tests' deck"}, cfg))
    return {**d, "models": models}


def _build(folder: Path) -> dict:
    from arsnt.core import db
    from arsnt.core.config import Config
    cfg = Config(database=folder / "opm.db", file_store=folder / "files")
    db.init_db(cfg.database)
    for sub in ("inbox", "qc"):
        (cfg.file_store / sub).mkdir(parents=True, exist_ok=True)
    return build(cfg)


def clone(cfg) -> dict:
    """The four models approved and their deck built, its initial state waiting for acceptance, in cfg's workspace
    (a copy of the run's template, built once)."""
    from tests import template as T
    return T.clone(cfg, "spe1m", _build)
