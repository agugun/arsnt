"""A Remaster's copyable datasets (#355, #387): what a deck holds that a Study's inbox reads on its own, each in its own
folder under raw/datasets/ with a PROVENANCE.json.

    grid      <DECK>.EGRID (Flow's reading of the deck: geometry and active cells) + <DECK>_PROPS.GRDECL (the cell
              arrays the deck gives: porosity, permeability, net-to-gross, multipliers, regions); needs Flow
    wells     wells.csv: name, type, phase, group, wellhead cell (i, j), reference depth
    controls  well controls under prediction (WCONPROD, WCONINJE): controls.csv, or in FIELD controls_liquid.csv and
              controls_gas.csv (a column has one unit, and the deck's liquid and gas rates have two)
    history   history-controlled rates (WCONHIST, WCONINJH) as monthly volumes: history.csv

Every number is the deck's, in the deck's units, which each CSV header says ("oil (stb)"); the loader converts them.
PVT, SCAL and completions by cell have no inbox form that wouldn't invent measurements (a lab report, logs,
perforations by measured depth): they are only in the whole package. Nothing here is a measurement: each
PROVENANCE.json says the dataset was reconstructed from a deck.
"""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import tempfile
from datetime import date
from pathlib import Path

NOT_COPYABLE = {
    "pvt": "PVT tables have no inbox form but a lab report, which they aren't: whole package only",
    "scal": "saturation tables have no inbox form but SCAL measurements, which they aren't: whole package only",
    "completions": "completions by grid cell have no inbox form (the inbox takes perforations by measured depth, "
                   "with surveys): whole package only",
}
DERIVED = "reconstructed from a simulation deck: not an original measurement"
UNITS = {"FIELD": {"length": "ft", "liquid": "stb", "gas": "mscf", "pressure": "psia"},
         "METRIC": {"length": "m", "liquid": "sm3", "gas": "sm3", "pressure": "bar"}}
RATE_KEY = {"ORAT": "oil_rate", "WRAT": "water_rate", "GRAT": "gas_rate", "LRAT": "liquid_rate",
            "RESV": "resv_rate"}


def _csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows([["" if v is None else v for v in r] for r in rows])


def _provenance(folder: Path, kind: str, source: dict, unit_system: str, derivation: str, depends_on: list[str],
                notes: list[str]) -> None:
    from .core import files as filesmod
    files = {p.name: {"sha256": filesmod.sha256_of(p), "size_bytes": p.stat().st_size}
             for p in sorted(folder.iterdir()) if p.is_file() and p.name != "PROVENANCE.json"}
    (folder / "PROVENANCE.json").write_text(json.dumps({
        "dataset": kind, "status": DERIVED, "source": {k: source.get(k) for k in ("name", "sha256")},
        "unit_system": unit_system, "derivation": derivation, "depends_on": depends_on, "notes": [x for x in notes if x],
        "files": files}, indent=2) + "\n")


def build(cfg, con, study: str, pkg: Path, out: Path, source: dict) -> list[dict]:
    """Write the datasets under out (raw/datasets/) from the private study's extraction; one entry per kind, also
    for those not written (copyable false, and why)."""
    from .data.deck_source import deck_info, deck_tables
    info = deck_info(con, study)
    unit = (info["headers"]["geo"].get("unit_system") or "METRIC").upper()
    tabs = deck_tables(con, study).get("well", {})
    end = (info.get("coverage") or {}).get("end_date") or info["spec"].get("end_date")
    out.mkdir(parents=True, exist_ok=True)
    found = []
    for kind, fn in (("grid", _grid), ("wells", _wells), ("controls", _controls), ("history", _history)):
        folder = out / kind
        try:
            r = fn(cfg=cfg, con=con, study=study, info=info, tabs=tabs, unit=unit, pkg=pkg, folder=folder, end=end)
        except Exception as e:  # noqa: BLE001 - one dataset's failure is said, the others still written
            shutil.rmtree(folder, ignore_errors=True)
            r = {"copyable": False, "reason": f"not written: {type(e).__name__}: {e}"}
        if r.get("copyable"):
            _provenance(folder, kind, source, unit, r.pop("derivation"), r["depends_on"], r.pop("notes", []))
            r["path"] = str(folder)
            r["files"] = sorted(p.name for p in folder.iterdir())
        found.append({"kind": kind, "path": None, "depends_on": [], **r})
    found += [{"kind": k, "path": None, "copyable": False, "depends_on": [], "reason": why}
              for k, why in NOT_COPYABLE.items()]
    return found


# ---------------------------------------------------------------- grid
def _flow(cfg) -> str | None:
    return shutil.which(cfg.flow_bin) or (cfg.flow_bin if Path(cfg.flow_bin).is_file() else None)


def _grid(*, cfg, con, info, pkg, folder, unit, **_) -> dict:
    """The grid as Flow reads the deck (a dry run writes the EGRID, nothing is simulated), and the cell arrays the
    deck gives, both as a Study's geo import reads them (EGRID + GRDECL property files)."""
    from .data.deck_source import _arrays
    from .geo.grid_import import GEO_ARRAYS, INT_ARRAYS, REGION_ARRAYS, _compress, _tokens, _write_kw
    flow = _flow(cfg)
    if flow is None:
        return {"copyable": False, "reason": f"Flow not found ({cfg.flow_bin}): the grid file is Flow's reading of "
                                             f"the deck"}
    deck = pkg / "source" / Path(info["source_path"]).name
    with tempfile.TemporaryDirectory(prefix="remaster-grid-") as tmp:
        r = subprocess.run([flow, "--enable-dry-run=true", f"--output-dir={tmp}", str(deck)], capture_output=True,
                           text=True, timeout=600)
        egrid = Path(tmp) / f"{deck.stem}.EGRID"
        if r.returncode != 0 or not egrid.is_file():
            tail = (r.stdout + r.stderr).strip().splitlines()[-3:]
            return {"copyable": False, "reason": f"Flow's dry run wrote no EGRID: {' '.join(tail)}"}
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(egrid, folder / egrid.name)
    want = set(GEO_ARRAYS) | set(REGION_ARRAYS)
    arrays = _arrays(con, info, only=want)
    props = folder / f"{deck.stem}_PROPS.GRDECL"
    with open(props, "w") as f:
        f.write(f"-- cell arrays of {Path(info['source_path']).name}, every cell, as the deck gives them: {DERIVED}\n")
        for k in sorted(arrays):
            _write_kw(f, k, _compress(_tokens(arrays[k], k in INT_ARRAYS)) + ["/"])
    left = sorted(x["keyword"] for x in info["props"] if x["keyword"] not in want)
    return {"copyable": True, "depends_on": [],
            "derivation": "the geometry and active cells from Flow's dry run of the deck (EGRID, in the deck's "
                          "length unit); the cell arrays from the deck, constants filled for every cell",
            "notes": [f"geometry, read by Flow, not copied: {', '.join(left)}" if left else "",
                      "Flow applies the deck's MINPV and PINCH to the active cells; the import keeps them"]}


# ---------------------------------------------------------------- wells, controls, history
def _wells(*, tabs, unit, folder, **_) -> dict:
    rows = tabs.get("wells") or []
    if not rows:
        return {"copyable": False, "reason": "the deck defines no wells"}
    u = UNITS[unit]
    _csv(folder / "wells.csv", ["well_name", "type", "phase", "group", "i", "j", f"ref_depth ({u['length']})"],
         [[w["well_name"], w.get("well_type"), w.get("preferred_phase"), w.get("group_name"), w.get("head_i"),
           w.get("head_j"), w.get("ref_depth")] for w in rows])
    return {"copyable": True, "depends_on": [],
            "derivation": "WELSPECS: the wellhead cell (i, j, 1-based) and the BHP reference depth; type from the "
                          "well's controls", "notes": ["no wellhead x, y or survey: the deck places wells by cell"]}


def _controls(*, tabs, unit, folder, **_) -> dict:
    wells = {w["well_name"]: w for w in tabs.get("wells") or []}
    ev = [e for e in tabs.get("well_events") or [] if e.get("mode") == "PREDICTION"]
    if not ev:
        return {"copyable": False, "reason": "the deck has no prediction controls (WCONPROD, WCONINJE)"}
    u, notes = UNITS[unit], []
    liquid, gas = [], []
    for e in ev:
        if e.get("status") != "OPEN":
            notes.append(f"{e['well_name']} {e['event_date']}: {e.get('status')}, not a control: left out")
            continue
        ctl = (e.get("control") or "").upper()
        if "inj_rate" in e:
            phase = (wells.get(e["well_name"], {}).get("preferred_phase") or "").upper()
            rate, is_gas = (e["inj_rate"] if ctl == "RATE" else None), phase == "GAS"
        else:
            rate, is_gas = e.get(RATE_KEY.get(ctl, "")), ctl == "GRAT"
            if ctl not in RATE_KEY and ctl != "BHP":
                notes.append(f"{e['well_name']} {e['event_date']}: control {ctl}, carried without a rate")
        (gas if is_gas else liquid).append([e["well_name"], e["event_date"], ctl, rate, e.get("bhp")])
    if unit == "FIELD":
        for name, rows, ru in (("controls_liquid.csv", liquid, "stb/d"), ("controls_gas.csv", gas, "mscf/d")):
            if rows:
                _csv(folder / name, ["well_name", "date", "control", f"rate ({ru})", f"bhp ({u['pressure']})"], rows)
    else:
        _csv(folder / "controls.csv", ["well_name", "date", "control", "rate (sm3/d)", f"bhp ({u['pressure']})"],
             liquid + gas)
    return {"copyable": True, "depends_on": ["wells"],
            "derivation": "WCONPROD and WCONINJE as dated controls: the target rate of the control (the injected "
                          "phase's for RATE), and the BHP limit", "notes": notes}


def _months(d0: date, d1: date):
    """(first of month, days in [d0, d1) in that month) for each month the interval touches."""
    d = d0
    while d < d1:
        nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        yield date(d.year, d.month, 1), (min(nxt, d1) - d).days
        d = nxt


def _history(*, tabs, unit, folder, end, **_) -> dict:
    wells = {w["well_name"]: w for w in tabs.get("wells") or []}
    ev = [e for e in tabs.get("well_events") or [] if e.get("mode") == "HISTORY"]
    if not ev:
        return {"copyable": False, "reason": "the deck has no history (WCONHIST, WCONINJH)"}
    if not end:
        return {"copyable": False, "reason": "the deck's end date isn't known, so its last history rates have no "
                                             "period"}
    last = date.fromisoformat(str(end)[:10])
    u = UNITS[unit]
    vol: dict = {}
    by_well: dict = {}
    for e in sorted(ev, key=lambda e: (e["well_name"], e["event_date"])):
        by_well.setdefault(e["well_name"], []).append(e)
    for w, es in by_well.items():
        for n, e in enumerate(es):
            d0 = date.fromisoformat(e["event_date"][:10])
            d1 = date.fromisoformat(es[n + 1]["event_date"][:10]) if n + 1 < len(es) else last
            if e.get("status") != "OPEN":
                continue
            if "inj_rate" in e:
                phase = (wells.get(w, {}).get("preferred_phase") or "").upper()
                q = {"gas_inj" if phase == "GAS" else "water_inj": e.get("inj_rate")}
            else:
                q = {"oil": e.get("oil_rate"), "water": e.get("water_rate"), "gas": e.get("gas_rate")}
            for m, days in _months(d0, d1):
                row = vol.setdefault((w, m), {})
                for k, rate in q.items():
                    if rate is not None:
                        row[k] = row.get(k, 0.0) + rate * days
                if e.get("bhp") is not None:
                    row.setdefault("_bhp", []).append(e["bhp"])
    cols = ["oil", "water", "gas", "water_inj", "gas_inj"]
    unit_of = {"oil": u["liquid"], "water": u["liquid"], "water_inj": u["liquid"], "gas": u["gas"],
               "gas_inj": u["gas"]}
    used = [c for c in cols if any(c in r for r in vol.values())]
    has_bhp = any("_bhp" in r for r in vol.values())
    header = ["well_name", "date"] + [f"{c} ({unit_of[c]})" for c in used] + ([f"bhp ({u['pressure']})"]
                                                                            if has_bhp else [])
    rows = []
    for (w, m), r in sorted(vol.items()):
        rows.append([w, m.isoformat()] + [r.get(c) for c in used]
                    + ([sum(r["_bhp"]) / len(r["_bhp"])] if has_bhp and "_bhp" in r else [None] if has_bhp else []))
    _csv(folder / "history.csv", header, rows)
    return {"copyable": True, "depends_on": ["wells"],
            "derivation": "WCONHIST and WCONINJH rates, each held from its date to the next record (the last to the "
                          f"deck's end, {last.isoformat()}), as volumes per calendar month dated the month's first day",
            "notes": ["a month the history only partly covers holds that part's volume",
                      "BHP is the mean of the observed BHPs given in the month" if has_bhp else ""]}
