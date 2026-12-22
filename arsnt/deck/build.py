"""Deck builder: spec + approved models -> rendered deck -> OPM parse checks -> registered deck."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from ..core.errors import INVALID_INPUT, ToolError
from ..servers.data_server import DataService
from ..servers.data_server import wrap as dwrap
from .render import RenderError, combine, pvt_regions, render, sat_regions


def _ok(r: dict) -> dict:
    if not r.get("ok"):
        raise ToolError(r.get("code", "ERROR"), r.get("message", "failed"), r.get("details"))
    return r


def _pick(svc: DataService, kind: str, ref) -> int:
    """ref: version id (int) or a model name ('latest approved' of that model)."""
    if isinstance(ref, int):
        return ref
    rows = [m for m in svc.list_models(kind=kind)["models"] if m["model_name"] == ref]
    if not rows:
        raise ToolError(INVALID_INPUT, f"no approved {kind} model named '{ref}'")
    return max(rows, key=lambda m: m["version"])["version_id"]


def unit_system(fluid: dict, geo: dict, res: dict, well: dict) -> str:
    """The deck's unit system: its geo model's (#368). The res and well models must use it, as the database also
    insists; the fluid model may use another, and is converted (deck.units)."""
    want = geo["header"]["unit_system"]
    off = [m for m in (res, well) if m["header"]["unit_system"] != want]
    if off:
        say = lambda k, m: f"{k} {m['header']['model_name']} v{m['header']['version']} is {m['header']['unit_system']}"  # noqa: E731
        raise ToolError("CROSS_CHECK_FAILED",
                        f"{say('geo', geo)}, but " + " and ".join(say(k, m) for k, m in (("res", res), ("well", well))
                                                                 if m in off)
                        + f": a deck takes its unit system from its geo model, and its res and well models use the "
                          f"same one; build them again in {want}. The fluid model may be in either: it is converted")
    from .units import SYSTEMS
    if want not in SYSTEMS or fluid["header"]["unit_system"] not in SYSTEMS + (want,):
        raise ToolError("CROSS_CHECK_FAILED", f"the fluid model is {fluid['header']['unit_system']} and the geo model "
                                              f"{want}: ARSNT converts a fluid between METRIC and FIELD only")
    return want


def _max_region(prop: dict, paths: dict[int, str]) -> int | None:
    """A region array's highest value: its constant, or the largest in its file (None when the file isn't given)."""
    if prop.get("const_value") is not None:
        return int(prop["const_value"])
    path = prop.get("path") or paths.get(prop.get("file_id"))
    if not path:
        return None
    from ..validators._util import read_array
    return int(max(read_array(path)))


def cross_checks(fluid: dict, geo: dict, well: dict, passthrough: dict | None = None,
                 paths: dict[int, str] | None = None) -> list[str]:
    """Checks no single modeler can make. Returns a list of problems. The fluid in the deck's unit system (#368).
    passthrough: the spec's passthrough keywords by section (a deck read back from its data may carry ROCKOPTS).
    paths: registered file paths by file id, for region arrays stored as files."""
    from .units import convert_fluid, labels
    fluid = convert_fluid(fluid, geo["header"]["unit_system"])
    bar = labels(geo["header"]["unit_system"])["pressure"]
    probs = []
    ft = fluid["tables"]
    p_max = max([r["pressure"] for r in ft["pvto"] + ft["pvdo"] + ft["pvdg"]] or [0])
    p_min = min([r["pressure"] for r in ft["pvto"] + ft["pvdo"] + ft["pvdg"]] or [0])
    for c in geo["tables"]["contacts"]:
        if not p_min <= c["datum_pressure"] <= p_max:
            probs.append(f"initial pressure {c['datum_pressure']:g} {bar} is outside the PVT range {p_min:g}-{p_max:g} "
                         f"{bar}")
    for e in well["tables"]["well_events"]:
        if e["bhp"] is not None and not p_min <= e["bhp"] <= p_max:
            probs.append(f"{e['well_name']} BHP {e['bhp']:g} {bar} is outside the PVT range {p_min:g}-{p_max:g} {bar}")
    nsat = sat_regions(geo["tables"])
    npvt = max([1] + [r["pvtnum"] for r in ft["pvto"] + ft["pvdg"]])
    for kw, n in (("SATNUM", nsat), ("PVTNUM", npvt)):
        p = next((p for p in geo["tables"]["geo_properties"] if p["keyword"] == kw and p["const_value"] is not None), None)
        if p and int(p["const_value"]) > n:
            probs.append(f"{kw} uses region {int(p['const_value'])} but only {n} table set(s) exist")
    # the deck writes one ROCK record per res rock row and no ROCKOPTS: OPM then reads exactly NTPVT records and
    # selects them by PVTNUM (opm-common keyword ROCK, RockConfig.cpp), so the counts must agree (#482)
    nrock = len(geo["tables"].get("rock") or [])
    ntpvt = pvt_regions(ft)
    rockopts = any(str(item.get("raw_text", "")).lstrip().upper().startswith("ROCKOPTS")
                   for item in (passthrough or {}).get("PROPS", []))
    if (geo.get("res_header") or {}).get("rock_selector") == "ROCKNUM" and not rockopts:
        # ROCKNUM selection (#485): the deck writes ROCKOPTS and TABDIMS NTROCC = the record count, so the records
        # must be 1..n and every ROCKNUM value must have one
        numbers = sorted(r["region"] for r in geo["tables"]["rock"])
        if numbers != list(range(1, nrock + 1)):
            probs.append(f"ROCK records selected by ROCKNUM must be numbered 1..{nrock} without gaps or repeats "
                         f"(OPM reads them in order), got {numbers}")
        arr = next((p for p in geo["tables"]["geo_properties"] if p["keyword"] == "ROCKNUM"), None)
        if arr is None:
            probs.append("the res model selects ROCK records by ROCKNUM but has no ROCKNUM array")
        else:
            used = _max_region(arr, paths or {})
            if used is not None and used > nrock:
                probs.append(f"ROCKNUM uses region {used} but the res model has {nrock} ROCK record(s): every "
                             f"ROCKNUM value needs one")
    elif nrock and nrock != ntpvt and not rockopts:
        probs.append(f"ROCK has {nrock} record(s) but the fluid has {ntpvt} PVT region(s): without ROCKOPTS, Flow "
                     f"reads one ROCK record per PVTNUM region, so the res model's rock regions are PVTNUM regions; "
                     f"give the res model {ntpvt} rock record(s), or use a fluid with {nrock} PVT region(s), or "
                     f"select them by ROCKNUM (rock_regions \"rocknum\")")
    wv = well["header"].get("geo_version_id")
    if wv and wv != geo["header"]["id"]:
        probs.append(f"well model was built for a different geo version ({wv}, the deck's is {geo['header']['id']}): "
                     "rebuild the well model on the deck's geo version")
    return probs


_PARSE = r"""
import json, sys
from opm.io.parser import Parser, ParseContext
from opm.io.ecl_state import EclipseState
from opm.io.schedule import Schedule
from opm.io.summary import SummaryConfig
deck = Parser().parse(sys.argv[1], ParseContext())
st = EclipseState(deck)
sch = Schedule(deck, st)
SummaryConfig(deck, st, sch)
g = st.grid()
print(json.dumps({"active_cells": g.nactive, "wells": [w.name for w in sch.get_wells(len(sch.reports) - 1)] if hasattr(sch, "reports") else None}))
"""


def opm_parse_check(deck_path: Path) -> tuple[bool, str]:
    """Parse with OPM in a separate process (EclipseState, Schedule, SummaryConfig)."""
    try:
        import opm.io  # noqa: F401
    except ImportError:
        return False, "OPM Python bindings not installed (pip install opm); deck not parsed"
    r = subprocess.run([sys.executable, "-c", _PARSE, str(deck_path)], capture_output=True, text=True, timeout=300)
    log = (r.stdout + r.stderr).strip()
    return r.returncode == 0, log[-4000:]


def build_deck(spec: dict, cfg, *, origin: str | None = None, carry: bool = False) -> dict:
    """spec: name, requirement, fluid, geo, res, well (version id or model name), start_date, end_date|years,
    report, summary. carry: a forecast scenario's deck (#269): its initial state is carried over from a deck with the
    same fluid, geo and res where the fluids in place agree, before [study] auto_approve is tried."""
    svc = DataService("deck", cfg)
    D = lambda n, **k: _ok(dwrap(svc, n)(**k))  # noqa: E731
    name = spec.get("name")
    if not name or not re.fullmatch(r"[A-Za-z0-9_\-]+", name):
        raise ToolError(INVALID_INPUT, "spec.name must be letters, digits, _ or -")
    if not spec.get("res"):
        raise ToolError(INVALID_INPUT, "spec.res is missing: a deck needs the res model (SCAL, rock, contacts, regions) "
                                       "built on its geo version")
    ids = {k: _pick(svc, k, spec[k]) for k in ("fluid", "geo", "res", "well")}
    fluid, geo_only, res, well = (D("get_model", kind=k, version_id=ids[k]) for k in ("fluid", "geo", "res", "well"))
    unit_system(fluid, geo_only, res, well)            # named, before anything is checked or written (#368)
    try:
        geo = combine(geo_only, res)
    except RenderError as e:
        raise ToolError("CROSS_CHECK_FAILED", str(e)) from e
    origins = {m["header"]["origin"] for m in (fluid, geo_only, res, well)}
    origin = origin or ("demo" if origins == {"demo"} else "built")
    spec = dict(spec)
    spec.setdefault("start_date", well["header"].get("start_date") or "2026-01-01")
    if "end_date" not in spec:
        s = date.fromisoformat(spec["start_date"])
        spec["end_date"] = s.replace(year=s.year + int(spec.get("years", 1))).isoformat()
    file_ids = [p["file_id"] for p in geo["tables"]["geo_properties"] if p["file_id"]]
    if geo["header"].get("grid_file_id"):
        file_ids.append(geo["header"]["grid_file_id"])
    paths = {fid: svc.con.execute("SELECT path FROM files WHERE id=?", (fid,)).fetchone()["path"] for fid in file_ids}
    probs = cross_checks(fluid, geo, well, spec.get("passthrough"), paths)
    # imported, or rebuilt from a deck's data (a study's reverse process): the data ran in OPM as it is
    imported = any(m["header"]["origin"] == "imported" or m["header"].get("source_deck_file_id")
                   for m in (fluid, geo_only, res, well))
    if probs and not imported:
        raise ToolError("CROSS_CHECK_FAILED", "; ".join(probs), probs)

    try:
        text = render(spec, fluid, geo, well, paths)
    except RenderError as e:
        raise ToolError("RENDER_FAILED", str(e)) from e

    deck = D("create_deck", name=name, requirement_text=spec.get("requirement", ""), spec=spec,
             fluid_version_id=ids["fluid"], geo_version_id=ids["geo"], well_version_id=ids["well"],
             res_version_id=ids["res"], origin=origin)["deck"]
    # one folder per deck (#245): a rebuild never writes over an earlier deck's file, and the file name (so Flow's
    # output names) stays the deck's
    out = cfg.file_store / "decks" / name / str(deck["id"])
    out.mkdir(parents=True, exist_ok=True)
    deck_path = out / f"{name.upper()}.DATA"
    deck_path.write_text(text)
    D("add_deck_file", deck_id=deck["id"], path=str(deck_path), role="DATA", main=True)
    ok, log = opm_parse_check(deck_path)
    status = "validated" if ok else "failed"
    D("set_deck_status", deck_id=deck["id"], status=status, validation_log=log)
    say = (f"Deck {name} is built and passed the OPM parser." if ok else
           f"Deck {name} was written but failed the OPM check: {log.splitlines()[-1] if log else 'no output'}")
    iv = {}
    if ok:   # the dynamic model at time zero: initial state and fluids in place, for ResInsight (never fails the build)
        from .init_view import after_build
        iv = after_build(cfg, svc.con, deck["id"])
        say += iv.pop("init_view_say")
        from .init_review import auto_accept, carry_over, state
        auto = carried = None
        if "init_view" in iv:
            carried = carry_over(cfg, svc.con, deck["id"]) if carry else None
            if not (carried and carried["carried"]):
                auto = auto_accept(cfg, svc.con, deck["id"], iv.get("init_view"))
        iv["init_review"] = state(svc.con, deck["id"])
        if carried and carried["carried"]:
            say += " " + carried["say"]
        elif iv["init_review"] == "accepted":
            say += " Initial state accepted automatically (every check passes): it can run."
        elif carried:
            say += " " + carried["say"]
        elif "init_view" in iv:
            say += (f" Before the full run, a person accepts the initial state: arsnt review accept-init "
                    f"{deck['id']}" + (f" (not automatic: {auto['reason']})" if auto and not auto["auto"] else "")
                    + ".")
        else:
            say += " The initial state couldn't be made, so the deck can't run until it initialises."
    return {"ok": ok, "deck_id": deck["id"], "path": str(deck_path), "status": status, "validation_log": log, **iv,
            "cross_check_warnings": probs if imported else [],
            "models": {k: f"{m['header']['model_name']} v{m['header']['version']}" for k, m in
                       (("fluid", fluid), ("geo", geo_only), ("res", res), ("well", well))}, "spoken_summary": say}
