#!/usr/bin/env python3
"""File-native data on real files: stored unchanged, catalogued, found by a modeler, opened (#62;
testing/data-management.md).

The files (arsnt samples list -v):
  seismic    USGS Open-File Report 99-449 line 4 (Gulf of Mexico, 1997): line4pro.sgy, public domain
  surfaces   Troll West's Sognefjord and Fensfjord surfaces as IRAP and ZMAP ASCII, DERIVED from arsnt's geo model of
             Sodir's tops (#59; scripts/troll_surfaces.py): no real open non-Volve surface was found
  grids      Norne's NORNE_ATW2013.EGRID and IRAP_1005.GRDECL (OPM's opm-tests, ODbL)
  documents  Sodir's 31/2-5 SCAL report and 15/12-4 PVT report (PDF, NLOD). No real open Word document was found
  images     three Sodir core photos of 31/2-5 (NLOD), in an inbox folder named after the well (31_2-5/), with
             31/2-5's wellhead from Sodir FactMaps as a one-row wells.csv, so the study knows the well (#128)

  stored:    each file in data/<category>/ byte for byte, in data_files with its sha256 (and the photos' well)
  read back: study_files by category lists each; the SEG-Y inspect output matches segyio
  consumed:  the geo modeler finds the grids and surfaces through study_files, and the stored files open: SEG-Y in
             segyio, EGRID and GRDECL in opm.io, the surfaces' headers as written, JPEG and PDF signatures (ResInsight
             and xtgeo aren't installed here)

  testing/file_data_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS file data" or exits 1.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from arsnt import samples   # where the sample data is (arsnt samples where); the env variables override

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
ARSNT = str(REPO / ".venv" / "bin" / "arsnt")
S = Path(os.environ.get("SAMPLES") or samples.env()["SAMPLES"])
NORNE = Path(os.environ.get("NORNE") or samples.env()["NORNE"])
SURF = S / "files/troll-surfaces"
PHOTOS = S / "files/core-photos-31-2-5"
# inbox path -> (source, the category it should be filed in)
FILES = {
    "seismic/line4pro.sgy": (S / "files/usgs-of99-449/line4pro.sgy", "seismic"),
    **{f"surfaces/{p.name}": (p, "surfaces") for p in sorted(SURF.glob("troll_*"))},
    "grids/NORNE_ATW2013.EGRID": (NORNE / "ECL.2014.2/NORNE_ATW2013.EGRID", "grids"),
    "grids/IRAP_1005.GRDECL": (NORNE / "INCLUDE/GRID/IRAP_1005.GRDECL", "grids"),
    "reports/210_15_Special_core_analysis_by_CORELAB.pdf":
        (S / "scal/sodir-31-2-5/210_15_Special_core_analysis_by_CORELAB.pdf", "documents"),
    "reports/438_04_15_12_4_PVT_Analysis.pdf": (S / "pvt/sodir-15-12-4/438_04_15_12_4_PVT_Analysis.pdf", "documents"),
    **{f"31_2-5/{p.name}": (p, "images") for p in sorted(PHOTOS.glob("*.jpg"))},
}

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def call(cfg, profile, tool, **kw):
    from arsnt.servers.data_server import DataService, wrap
    return wrap(DataService(profile, cfg), tool)(**kw)


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def opens(path: Path, category: str) -> tuple[bool, str]:
    """Open a stored file with what reads it here."""
    p = Path(path)
    try:
        if category == "seismic":
            import segyio
            with segyio.open(str(p), ignore_geometry=True) as f:
                return f.tracecount > 0, f"segyio: {f.tracecount} traces"
        if p.suffix.upper() == ".EGRID":
            from opm.io.ecl import EGrid
            g = EGrid(str(p))
            return g.active_cells > 0, f"opm.io EGrid: {g.dimension}, {g.active_cells} active"
        if p.suffix.upper() == ".GRDECL":
            from opm.io.parser import Parser
            d = Parser().parse_string(p.read_text(errors="replace"))
            return "COORD" in d and "ZCORN" in d, "opm.io parser: COORD, ZCORN"
        if p.suffix == ".irap":
            head = p.read_text().split()[:8]
            return head[0] == "-996" and int(head[1]) > 0, f"IRAP header ny {head[1]}"
        if p.suffix == ".zmap":
            return "GRID" in p.read_text().splitlines()[1], "ZMAP header"
        if category == "images":
            return p.read_bytes()[:3] == b"\xff\xd8\xff", "JPEG signature"
        if category == "documents":
            return p.read_bytes()[:5] == b"%PDF-", "PDF signature"
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    return False, "no reader here"


def run(cfg, con) -> None:
    name = "FILES_REAL"
    print(f"\n== {name}: SEG-Y, surfaces, grids, documents and core photos as they came")
    folder = Path(call(cfg, "deck", "init_study", name=name, requirement="#62: file-native data on real files")
                  ["study"]["folder"])
    for dst, (src, _) in FILES.items():
        p = folder / "inbox" / dst
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, p)
    shutil.copy(PHOTOS / "wells.csv", folder / "inbox" / "wells.csv")
    call(cfg, "data", "start_task", name=name)
    m = call(cfg, "data", "load_study_data", name=name)
    if m.get("unrecognised"):
        print("     not recognised: " + ", ".join(m["unrecognised"]))
    cat = {f["original"]: f for f in call(cfg, "geo", "study_files", name=name)["files"]}

    bad = [f"{dst}: {(cat.get(dst) or {}).get('category')}" for dst, (src, c) in FILES.items()
           if dst not in cat or cat[dst]["category"] != c or f"/data/{c}/" not in cat[dst]["path"]]
    check(f"{name}: stored: each file catalogued in its folder (seismic, surfaces, grids, documents, images)", not bad,
          "; ".join(bad)[:200])
    bad = [dst for dst, (src, _) in FILES.items() if dst in cat and (
        sha(cat[dst]["path"]) != sha(src) or Path(cat[dst]["path"]).read_bytes() != Path(src).read_bytes())]
    sums = {r["path"]: r["sha256"] for r in con.execute("SELECT path, sha256 FROM data_files")}
    bad += [dst for dst, (src, _) in FILES.items() if dst in cat and sums.get(cat[dst]["path"]) != sha(src)]
    check(f"{name}: stored: byte for byte, with its sha256 in data_files ({len(FILES)} files)", not bad, ", ".join(bad))
    photos = [d for d in FILES if d.startswith("31_2-5/")]
    wells = {(cat.get(d) or {}).get("well_name") for d in photos}
    check(f"{name}: stored: the core photos tied to their well, 31/2-5 (their inbox folder)", wells == {"31/2-5"},
          f"well {sorted(map(str, wells))}")
    by_well = {f["original"] for f in call(cfg, "geo", "study_files", name=name, well="31/2-5")["files"]}
    check(f"{name}: read back: study_files(well='31/2-5') finds the core photos", set(photos) <= by_well,
          f"{len(set(photos) & by_well)} of {len(photos)}")

    for c in ("seismic", "surfaces", "grids", "documents", "images"):
        listed = {f["original"] for f in call(cfg, "geo", "study_files", name=name, category=c)["files"]}
        want = {d for d, (_, cc) in FILES.items() if cc == c}
        check(f"{name}: read back: study_files('{c}') lists its files", listed == want,
              f"{len(listed)} of {len(want)}")
    sg = cat.get("seismic/line4pro.sgy") or {}
    import segyio
    with segyio.open(str(FILES["seismic/line4pro.sgy"][0]), ignore_geometry=True) as f:
        want = {"traces": f.tracecount, "samples": len(f.samples), "sample_interval_ms": segyio.tools.dt(f) / 1000}
    check(f"{name}: read back: the SEG-Y inspect output matches segyio", sg.get("meta") == want,
          f"{sg.get('meta')} vs {want}")

    found = {f["original"] for c in ("grids", "surfaces")
             for f in call(cfg, "geo", "study_files", name=name, category=c)["files"]}
    want = {d for d, (_, c) in FILES.items() if c in ("grids", "surfaces")}
    check(f"{name}: consumed: the geo modeler finds the grids and surfaces (study_files)", found == want,
          f"{len(found)} of {len(want)}")
    out = [(d, *opens(cat[d]["path"], c)) for d, (_, c) in FILES.items() if d in cat]
    check(f"{name}: consumed: every stored file opens", out and all(ok for _, ok, _ in out),
          "; ".join(f"{d}: {why}" for d, ok, why in out if not ok)[:200] or f"{len(out)} files")
    for d, ok, why in out:
        print(f"       {d}: {why}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / f"file-data-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    missing = [str(src) for src, _ in FILES.values() if not Path(src).is_file()]
    if missing or not any(SURF.glob("troll_*")):
        sys.exit("missing: " + ", ".join(missing or [str(SURF)]) + " (arsnt samples fetch core-photos-31-2-5 usgs-seismic force-2020 troll-surfaces opm-tests --derive)")
    ws = a.ws.expanduser()
    if ws.exists():
        sys.exit(f"{ws} exists: pick a new --ws")
    subprocess.run([ARSNT, "setup", str(ws)], check=True, capture_output=True)
    toml = ws / "arsnt.toml"
    toml.write_text(toml.read_text().replace("auto_approve = false", "auto_approve = true"))
    os.environ["ARSNT_CONFIG"] = str(toml)
    from arsnt.core import config, db
    cfg = config.load()
    con = db.connect(cfg.database)
    run(cfg, con)
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; workspace {ws}")
    if failed:
        print("FAIL file data:\n  " + "\n  ".join(failed))
        return 1
    if not a.keep:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS file data")
    return 0


if __name__ == "__main__":
    sys.exit(main())
