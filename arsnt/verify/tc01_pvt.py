"""TC-01, a PVT lab report through the data manager to the fluid modeler (#57, #68; testing/data-management.md, "PVT
lab report"). Followed by hand until #145; this is the same, scripted.

The data: Sodir's PVT report on well 15/12-4 (Statoil Lab, FMT test 4B, 1984; NLOD), typed into ARSNT's PVT template
from its page images (arsnt samples fetch pvt-15-12-4 --derive): a black oil at 120 °C, Pb 256.1 barg; composition to
C10+ (MW 287.8, density 0.877), a single flash, 18 CCE, 9 DL and 17 viscosity points; no separator tests, no salinity.

  check:     fluid ready; no required fluid gap
  stored:    data_pvt_samples 1 row (120 °C, Psat 257.11 bar absolute, GOR 149.9, Bo 1.445); the composition, 14 rows,
             C7-C9 with the lab's MW and no SG, C10+ 287.8 / 0.877; 18 CCE, 9 DL, 17 viscosity and 1 separator rows;
             the workbook filed in data/pvt/ with its source
  read back: fluid_sample gives the same numbers, C7-C9 with sg None
  consumed:  the fluid model built from it, Psat tuned within 2 %, and Bo, Rs and the oil viscosity against the lab's
             (the measured errors, each against its reference)
"""
from __future__ import annotations

import shutil
from pathlib import Path

from .. import samples
from .core import arsnt, call, check, json_out, last, measure, workspace

CASE = "TC-01"
TITLE = "PVT lab report"
SAMPLES = ["pvt-15-12-4"]
NAME = "PVT1512"
WORKBOOK = "pvt/sodir-15-12-4/PVT 15-12-4 FMT-4B.xlsx"


def run(ws: Path) -> None:
    cfg, con = workspace(ws)
    book = samples.root() / WORKBOOK
    print(f"\n== {NAME}: {book.name}")
    folder = Path(call(cfg, "deck", "init_study", name=NAME,
                       requirement="TC-01: a real PVT lab report through the data manager to the fluid modeler")
                  ["study"]["folder"])
    shutil.copy(book, folder / "inbox" / book.name)
    arsnt("study", "task", NAME, "data", "start")
    m = call(cfg, "data", "load_study_data", name=NAME)
    req = [i["message"] for i in m["issues"] if i["modeler"] == "fluid" and i["severity"] == "required"]
    check(f"{NAME}: check: fluid ready, no required fluid gap", m["ready"]["fluid"] and not req, "; ".join(req)[:160])

    sid = con.execute("SELECT id FROM studies WHERE name = ?", (NAME,)).fetchone()[0]
    s = con.execute("SELECT id, temperature_c, psat_bar, gor_sm3_sm3, bo_fb FROM data_pvt_samples WHERE study_id = ?",
                    (sid,)).fetchall()
    check(f"{NAME}: stored: one PVT sample", len(s) == 1, f"{len(s)} rows")
    if not s:
        return
    sample, temp, psat, gor, bo = tuple(s[0])
    check(f"{NAME}: stored: 120 °C, GOR 149.9, Bo 1.445", (temp, gor, bo) == (120.0, 149.9, 1.445), str((temp, gor, bo)))
    measure("stored_psat_bar", psat, "stored: the saturation pressure, absolute (256.1 barg + 1.01325)", "bar")
    comp = {r[0]: (r[1], r[2]) for r in con.execute(
        "SELECT component, mw_g_mol, sg FROM data_pvt_composition WHERE sample_id = ?", (sample,))}
    check(f"{NAME}: stored: the composition, 14 components", len(comp) == 14, f"{len(comp)} rows")
    c7_9 = [comp.get(c, (None, "missing")) for c in ("C7", "C8", "C9")]
    check(f"{NAME}: stored: C7-C9 with the lab's MW and no SG", c7_9 == [(90.1, None), (103.7, None), (117.4, None)],
          str(c7_9))
    check(f"{NAME}: stored: C10+ 287.8 / 0.877", comp.get("C10+") == (287.8, 0.877), str(comp.get("C10+")))
    tests = {k.lower(): v for k, v in con.execute(
        "SELECT test, COUNT(*) FROM data_pvt_tests WHERE sample_id = ? GROUP BY test", (sample,))}
    check(f"{NAME}: stored: 18 CCE, 9 DL, 17 viscosity and 1 separator rows",
          tests == {"cce": 18, "dl": 9, "viscosity": 17, "separator": 1}, str(tests))
    filed = [r[0] for r in con.execute("SELECT path FROM data_files WHERE study_id = ?", (sid,))]
    check(f"{NAME}: stored: the workbook filed in data/pvt/", any("/data/pvt/" in p for p in filed), str(filed)[:160])

    fs = call(cfg, "fluid", "fluid_sample", name=NAME).get("fluid_input") or {}
    fr = {c.get("name") or c.get("component"): c for c in fs.get("scn_fractions") or []}
    check(f"{NAME}: read back: fluid_sample gives C7-C9 with sg None, and the tests",
          all(fr.get(c, {}).get("sg", 0) is None for c in ("C7", "C8", "C9")) and len(fs.get("cce") or []) == 18
          and len(fs.get("dl") or []) == 9, f"{len(fs.get('cce') or [])} CCE, {len(fs.get('dl') or [])} DL")
    # only fluid has data here: the data task can't complete (geo, res and well wait for theirs), so the fluid model
    # is built as `arsnt study build fluid` builds it from the study's data, without completing a task
    r = arsnt("study", "build", "fluid", NAME, ok_codes=(0, 1, 2))
    try:
        out = json_out(r)
    except ValueError:
        out = {}
    check(f"{NAME}: consumed: the fluid model is built within every tolerance", r.returncode == 0 and out.get("ok")
          and out.get("status") != "needs_decision", out.get("status") or last(r))
    for k, label in (("psat", "Psat"), ("bo", "DL Bo"), ("rs", "DL Rs"), ("mu_o", "oil viscosity")):
        c = (out.get("checks") or {}).get(k)
        measure(f"{k}_error", None if c is None else c["error"] * 100, f"fluid: {label}'s largest error against the "
                "lab's", "%")
