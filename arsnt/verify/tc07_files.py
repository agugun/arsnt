"""File-native data on real files: stored unchanged, catalogued, found by a modeler, opened (#62, #267;
testing/data-management.md).

The files, all with clear terms (arsnt samples list -v):
  seismic    a VSP of well 15/9-F-15 A, SEG-Y as recorded (Volve data village, Equinor Open Data Licence)
  surfaces   Volve's Hugin top and the Seabed, OpenWorks depth horizons (the Seabed export holds two horizons,
             depth and time)
  grids      Norne's NORNE_ATW2013.EGRID and IRAP_1005.GRDECL (OPM's opm-tests, ODbL)
  documents  Volve's plan for development and operation, the PUD (PDF)
  No open image with clear terms is in the library: the image path stays on the unit tests (#267).

  stored:    each file in data/<category>/ byte for byte, in data_files with its sha256
  read back: study_files by category lists each; the SEG-Y inspect output matches segyio
  consumed:  the geo modeler finds the grids and surfaces through study_files, and the stored files open: SEG-Y in
             segyio, EGRID and GRDECL in opm.io, the horizons in ARSNT's horizon reader, the PDF's signature
             (ResInsight and xtgeo aren't installed here)

  testing/file_data_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS file data" or exits 1.
"""
from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

from .. import samples   # where the sample data is (arsnt samples where); the env variables override
from .core import call, check, init_study, workspace

NORNE = Path(os.environ.get("NORNE") or samples.env()["NORNE"])
RAW = Path(os.environ.get("VOLVE_RAW") or samples.env()["VOLVE_RAW"]).expanduser()
HZ = "Geophysical_Interpretations/Horizons/Horizons_DEPTH"
VSP = "Seismic/VSP/15_9_F_15A_VSP/VSPNI_RAW_2009-01-05/VSPNI_RAW_1.SEGY"
# inbox path -> (source, the category it should be filed in)
FILES = {
    "seismic/VSPNI_RAW_1.SEGY": (RAW / VSP, "seismic"),
    "surfaces/Hugin_Fm_Top.dat": (RAW / HZ / "Official_Horizons/Hugin_Fm_Top+ST10010ZC11_Near_190314_adj2_2760_EasyDC+"
                                  "STAT+DEPTH.dat", "surfaces"),
    "surfaces/Seabed.dat": (RAW / HZ / "Other_Horizons/Seabed+VelBuild_04_08+PUB+DEPTH.dat", "surfaces"),
    "grids/NORNE_ATW2013.EGRID": (NORNE / "ECL.2014.2/NORNE_ATW2013.EGRID", "grids"),
    "grids/IRAP_1005.GRDECL": (NORNE / "INCLUDE/GRID/IRAP_1005.GRDECL", "grids"),
    "reports/Volve PUD.pdf": (RAW / "Reports/Volve PUD .pdf", "documents"),
}
CATEGORIES = ("seismic", "surfaces", "grids", "documents")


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
        if category == "surfaces":
            from arsnt.data.horizons import read_horizons
            hz = read_horizons(p)
            return bool(hz) and all(len(h) for h in hz), f"horizons: {len(hz)}, {sum(len(h) for h in hz):,} points"
        if category == "documents":
            return p.read_bytes()[:5] == b"%PDF-", "PDF signature"
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    return False, "no reader here"


def _run(cfg, con) -> None:
    name = "FILES_REAL"
    print(f"\n== {name}: SEG-Y, surfaces, grids and a document as they came")
    folder = init_study(cfg, name, "#62: file-native data on real files")
    for dst, (src, _) in FILES.items():
        p = folder / "inbox" / dst
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, p)
    call(cfg, "data", "start_task", name=name)
    m = call(cfg, "data", "load_study_data", name=name)
    if m.get("unrecognised"):
        print("     not recognised: " + ", ".join(m["unrecognised"]))
    cat = {f["original"]: f for f in call(cfg, "geo", "study_files", name=name)["files"]}

    bad = [f"{dst}: {(cat.get(dst) or {}).get('category')}" for dst, (src, c) in FILES.items()
           if dst not in cat or cat[dst]["category"] != c or f"/data/{c}/" not in cat[dst]["path"]]
    check(f"{name}: stored: each file catalogued in its folder (seismic, surfaces, grids, documents)", not bad,
          "; ".join(bad)[:200])
    bad = [dst for dst, (src, _) in FILES.items() if dst in cat and (
        sha(cat[dst]["path"]) != sha(src) or Path(cat[dst]["path"]).read_bytes() != Path(src).read_bytes())]
    sums = {r["path"]: r["sha256"] for r in con.execute("SELECT path, sha256 FROM data_files")}
    bad += [dst for dst, (src, _) in FILES.items() if dst in cat and sums.get(cat[dst]["path"]) != sha(src)]
    check(f"{name}: stored: byte for byte, with its sha256 in data_files ({len(FILES)} files)", not bad, ", ".join(bad))
    for c in CATEGORIES:
        listed = {f["original"] for f in call(cfg, "geo", "study_files", name=name, category=c)["files"]}
        want = {d for d, (_, cc) in FILES.items() if cc == c}
        check(f"{name}: read back: study_files('{c}') lists its files", listed == want,
              f"{len(listed)} of {len(want)}")
    sg = cat.get("seismic/VSPNI_RAW_1.SEGY") or {}
    import segyio
    with segyio.open(str(FILES["seismic/VSPNI_RAW_1.SEGY"][0]), ignore_geometry=True) as f:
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


CASE = "TC-07"
TITLE = "File data: SEG-Y, surfaces, grids, documents"
SAMPLES = ['volve-raw', 'opm-tests']


def run(ws: Path) -> None:
    cfg, con = workspace(ws)
    _run(cfg, con)
