#!/usr/bin/env python3
"""Bring your own geo model on real grids (#151): Norne's (opm-tests) and Volve's grid files imported as geo models.

For each field, two studies from its deck (the reverse process, #63):
  <F>_D  every model rebuilt from the deck, the geo model too
  <F>_G  the same, but its geo model imported with `arsnt geo import` from the grid files the deck includes (the
         geometry, ACTNUM, faults and the property files, as Petrel or RMS export them), with the deck's MINPV and
         PINCH
Checks:
  - the import passes: grid size, active cells, faults, QC findings (none failing)
  - both decks are built and validated
  - the initial state is the same: Flow's initialisation of both decks (arsnt's init view) gives the same active
    cells, pore volumes, depths, pressure, saturations and fluids in place per region
What differs on purpose: arrays the deck makes with edits (Norne's PERMY and PERMZ by COPY and MULTIPLY, MULTZ by
EQUALS, MULTREGT; Volve's PERMX by MULTIPLY and EQUALS) aren't in its grid files; they change flow, not the initial
state. A deck that moves the exported corners (Volve's ADDZCORN files) puts some cells at another depth: then the
active cells, PORV, DZ and regions must still be the same, and the moved cells and what follows from them (pressure,
RS, fluids in place) are printed as NOTE lines, not counted.

  testing/grid_import_check.py [--ws DIR] [--fields norne,volve] [--keep]

Norne from `arsnt samples fetch opm-tests`; Volve from VOLVE_DECK (the data library: source arsnt-data.env), skipped
when missing. The workspace (default a new folder under ~/arsnt-testing) gets auto_approve = true. The decks' initial states are
compared from Flow's initialisation (the init view) and aren't accepted: that's a person's decision. Prints PASS or
FAIL per check; ends with "PASS grid import" or exits 1.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from arsnt import samples

REPO = Path(__file__).resolve().parent.parent
ARSNT = str(REPO / ".venv" / "bin" / "arsnt")
OPM_TESTS = Path(os.environ.get("OPM_TESTS_DIR") or samples.env()["OPM_TESTS_DIR"])
VOLVE = Path(os.environ.get("VOLVE_DECK") or samples.env()["VOLVE_DECK"])
DECKS = {"norne": OPM_TESTS / "norne" / "NORNE_ATW2013.DATA", "volve": VOLVE}
KINDS = ("fluid", "geo", "res", "well")
GRID_KWS = {"SPECGRID", "COORD", "ZCORN", "ACTNUM", "PORO", "PERMX", "PERMY", "PERMZ", "NTG", "FAULTS", "MULTFLT",
            "MULTX", "MULTY", "MULTZ", "MULTPV", "EQLNUM", "FIPNUM", "SATNUM", "PVTNUM", "ROCKNUM", "MAPAXES",
            "MAPUNITS", "GRIDUNIT", "DIMENS"}
CORNER_EDITS = {"ADDZCORN"}  # a deck's own moves of the exported corners: not in the export, so not in the import
TOL = 1e-5            # relative, on single-precision INIT / UNRST / summary values

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def note(name: str, detail: str = "") -> None:
    """A difference the check explains (printed, not counted)."""
    print(f"  NOTE  {name}{('  (' + detail + ')') if detail else ''}", flush=True)


def arsnt(*args, ok_codes=(0,)) -> subprocess.CompletedProcess:
    r = subprocess.run([ARSNT, *args], capture_output=True, text=True)
    if r.returncode not in ok_codes:
        print(f"    arsnt {' '.join(args)} -> exit {r.returncode}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r


def json_out(r: subprocess.CompletedProcess) -> dict:
    t = r.stdout
    i = t.find("{")
    try:
        return json.loads(t[i:]) if i >= 0 else {}
    except ValueError:
        return {}


def grid_files(deck: Path) -> tuple[list[Path], dict]:
    """The files the deck's GRID and REGIONS sections INCLUDE that are grid exports (their first keyword one a grid
    file holds), and the deck's MINPV and PINCH threshold."""
    text = deck.read_text(errors="replace")
    lines = [ln.split("--", 1)[0] for ln in text.splitlines()]
    sec, files, opts, i = None, [], {}, 0
    while i < len(lines):
        w = lines[i].strip().split()[0] if lines[i].strip() else ""
        if w in ("RUNSPEC", "GRID", "EDIT", "PROPS", "REGIONS", "SOLUTION", "SUMMARY", "SCHEDULE"):
            sec = w
        elif w == "INCLUDE" and sec in ("GRID", "REGIONS"):
            j = i + 1
            while not lines[j].strip():
                j += 1
            m = re.search(r"['\"]?([^'\"\s]+)['\"]?", lines[j])
            p = (deck.parent / m.group(1)).resolve()
            first = _first_keyword(p)
            if first in GRID_KWS:
                files.append(p)
            elif first in CORNER_EDITS:
                opts.setdefault("corner_edits", []).append(p.name)
        elif w in CORNER_EDITS and sec in ("GRID", "EDIT"):
            opts.setdefault("corner_edits", []).append(f"{w} in the deck")
        elif w in ("MINPV", "PINCH") and sec == "GRID":
            j = i + 1
            while not lines[j].strip():
                j += 1
            opts[w.lower()] = float(lines[j].split()[0])
        i += 1
    return files, opts


def _first_keyword(p: Path) -> str:
    try:
        with open(p, errors="replace") as f:
            for ln in f:
                ln = ln.split("--", 1)[0].strip()
                if ln and ln.split()[0].upper() not in ("ECHO", "NOECHO"):
                    return ln.split()[0].upper()
    except OSError:
        pass
    return ""


def study_from_deck(name: str, deck: Path, req: str) -> bool:
    arsnt("study", "init", name, "--requirement", req)
    arsnt("study", "task", name, "data", "start")
    r = arsnt("data", "from-deck", name, str(deck), ok_codes=(0, 1, 2))
    arsnt("study", "task", name, "data", "complete", ok_codes=(0, 1, 2))
    return check(f"{name}: read from {deck.name}", r.returncode == 0,
                 r.stdout.strip().splitlines()[0][:140] if r.stdout.strip() else r.stderr[-140:])


def build(name: str, kind: str) -> dict:
    r = arsnt("study", "build", kind, name, "--complete", ok_codes=(0, 1, 2))
    out = json_out(r)
    check(f"{name}: {kind} built", r.returncode == 0 and out.get("ok") is not False,
          (out.get("status") or out.get("message") or "")[:120])
    return out


def initial(con, deck_id: int) -> dict:
    from arsnt.core import config
    from arsnt.deck import init_view
    cfg = config.load()
    r = init_view.build_init_view(cfg, con, deck_id)
    if not r.get("ok", True):
        raise RuntimeError(r.get("spoken_summary") or r)
    return init_view.initial_state(init_view.folder_of(cfg, con, deck_id))


def rel(a, b) -> float:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if a.shape != b.shape:
        return float("inf")
    return float(np.abs(a - b).max() / max(np.abs(a).max(initial=0.0), 1e-30)) if a.size else 0.0


def one_field(con, key: str, deck: Path) -> None:
    print(f"\n== {key}: {deck}")
    t0 = time.time()
    files, opts = grid_files(deck)
    check(f"{key}: grid files found in the deck's GRID and REGIONS", files, ", ".join(p.name for p in files))
    d, g = f"{key.upper()}_D", f"{key.upper()}_G"
    # D: the whole deck rebuilt
    if not study_from_deck(d, deck, f"#151: {key}, every model from the deck"):
        return
    for kind in KINDS:
        build(d, kind)
    dd = build(d, "deck")
    # G: the geo model imported from the grid files
    if not study_from_deck(g, deck, f"#151: {key}, the geo model imported from its grid files"):
        return
    build(g, "fluid")
    spec = json.loads((Path(con.execute("SELECT folder FROM studies WHERE name = ?", (g,)).fetchone()[0]) /
                       "study.json").read_text())
    args = ["geo", "import", *map(str, files), "--name", spec["models"]["geo"], "--units", "METRIC"]
    for k in ("minpv", "pinch"):
        if k in opts:
            args += [f"--{k}", f"{opts[k]:g}"]
    r = arsnt(*args, ok_codes=(0, 2))
    imp = json_out(r)
    if not check(f"{g}: grid imported", r.returncode == 0 and imp.get("ok"),
                 imp.get("spoken_summary", imp.get("message", ""))[:200]):
        return
    check(f"{g}: the import's QC has no failing finding", (imp.get("qc_findings") or {}).get("fail") == 0,
          json.dumps(imp.get("qc_findings")))
    arsnt("study", "task", g, "geo", "start", ok_codes=(0, 1, 2))
    r = arsnt("study", "task", g, "geo", "complete", "--result", json.dumps({"version_id": imp["version_id"]}),
              ok_codes=(0, 1, 2))
    check(f"{g}: the imported geo version completes the geo task", r.returncode == 0,
          "" if r.returncode == 0 else (r.stdout + r.stderr).strip()[-120:])
    for kind in ("res", "well"):
        build(g, kind)
    gd = build(g, "deck")
    if not (dd.get("deck_id") and gd.get("deck_id")):
        check(f"{key}: both decks built", False)
        return
    a, b = initial(con, int(dd["deck_id"])), initial(con, int(gd["deck_id"]))
    na, nb = a["state"]["PRESSURE"].size, b["state"]["PRESSURE"].size
    if not check(f"{key}: the same active cells", na == nb, f"{na} from the deck's geo, {nb} imported"):
        return
    moved = opts.get("corner_edits")
    for k in ("PORV", "DZ", "EQLNUM", "FIPNUM"):
        if k in a["static"] and k in b["static"]:
            e = rel(a["static"][k], b["static"][k])
            check(f"{key}: {k} the same", e <= TOL, f"largest difference {e:.2g} of the largest value")
    shift = np.asarray(a["static"]["DEPTH"]) - np.asarray(b["static"]["DEPTH"])
    n_moved = int((np.abs(shift) > 1e-3).sum())
    if moved:
        # the deck moves corners after the export (ADDZCORN): the same cells and volumes, some at another depth, so
        # pressure, RS and fluids in place differ a little where they are; said, not failed
        note(f"{key}: {n_moved:,} of {shift.size:,} cells at another depth, moved by the deck's "
             f"{', '.join(moved)} (not in the exported grid)",
             f"{shift.min():+.2f} to {shift.max():+.2f} m; their PORV and DZ are the same")
    else:
        check(f"{key}: DEPTH the same", n_moved == 0, f"{n_moved} cells differ, by up to {np.abs(shift).max():.3g}")

    def same(name, e, detail):
        if moved:
            note(name, f"{detail}; {'the same' if e <= TOL else 'differs'} (the moved cells)")
        else:
            check(name, e <= TOL, detail)
    for k in ("PRESSURE", "SWAT", "SGAS", "RS"):
        if k in a["state"] and k in b["state"]:
            e = rel(a["state"][k], b["state"][k])
            same(f"{key}: initial {k} the same", e, f"largest difference {e:.2g}")
    for k in ("FOIP", "FGIP", "FWIP", "FPR"):
        if k in a["in_place"]:
            e = rel([a["in_place"][k]], [b["in_place"].get(k, np.nan)])
            same(f"{key}: {k} the same", e, f"{a['in_place'][k]:,.6g} and {b['in_place'].get(k, 0):,.6g}")
    worst = max((rel([v.get(x, 0) for x in ("ROIP", "RGIP", "RWIP")],
                     [b["regions"].get(r, {}).get(x, 0) for x in ("ROIP", "RGIP", "RWIP")])
                 for r, v in a["regions"].items()), default=0.0)
    same(f"{key}: fluids in place the same in every region", worst,
         f"{len(a['regions'])} regions, largest difference {worst:.2g}")
    print(f"  ({time.time() - t0:.0f} s)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, help="workspace (default: a new folder under ~/arsnt-testing)")
    ap.add_argument("--fields", default="norne,volve")
    ap.add_argument("--keep", action="store_true", help="keep the workspace")
    a = ap.parse_args()
    ws = (a.ws or Path.home() / "arsnt-testing" / f"grid-import-{time.strftime('%Y%m%d-%H%M%S')}").expanduser()
    toml = ws / "arsnt.toml"
    if not toml.is_file():
        subprocess.run([ARSNT, "setup", str(ws)], check=True, capture_output=True)
        toml.write_text(toml.read_text().replace("auto_approve = false", "auto_approve = true"))
    os.environ["ARSNT_CONFIG"] = str(toml)
    from arsnt.core import config, db
    con = db.connect(config.load().database)
    for key in a.fields.split(","):
        deck = DECKS.get(key)
        if deck is None or not deck.is_file():
            print(f"\n== {key}: skipped ({deck or 'unknown field'} not found)")
            continue
        one_field(con, key, deck)
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; workspace {ws}")
    if not a.keep and not failed and a.ws is None:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS grid import" if not failed else "FAIL grid import")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
