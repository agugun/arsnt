"""What ARSNT makes from the sample data (#144): typed workbooks, fitted parameters, tables and an engineer's plan.

Each function writes into the samples folder (`root`) and returns the files it wrote. Every value typed from a
report is here with its page; what is derived, not measured, says so in its workbook or file. These were the
scripts the data was first prepared with (#57-#64); `arsnt samples derive` runs them, so anyone can check how each
derived value was made.
"""
from __future__ import annotations

import math
from pathlib import Path

from .catalog import FORCE, LAS_RAW, TROLL_WELLS

# ------------------------------------------------------------------ PVT 15/12-4 (#57)
# Statoil Lab, FMT test 4B, 1984: every value copied from the report's page images (pdf pages 7, 8, 9 and 12 =
# report pages 4, 5, 6, 9), as the lab wrote it: pressures in barg, C7-C9 with the lab's MW and no SG, C10+ with MW
# and density. Nothing is filled in here; the template reader and the fluid modeler say what they assume.
PVT_15_12_4 = {
    "info": {"sample_name": "15/12-4 FMT 4B", "reservoir_temperature_c": 120.0,
             "saturation_pressure_bar": 256.1,                 # Pb, CCE at 120 C, barg
             "unit_system": "METRIC", "pressure_reference": "gauge",
             "salinity_ppm": None,                              # not in the report
             "p_min_bar": None, "p_max_bar": None,
             "measured_gor_sm3_sm3": 149.9,                     # single flash to stock tank, Sm3/Sm3 STO
             "measured_bo_fb": 1.445,                           # flash FVF of bubble point liquid
             "measured_api": round(141.5 / 0.854 - 131.5, 1)},  # STO density 0.854 g/cm3 at 15 C, converted
    # recombined liquid, mol %; MW for C7-C9 and C10+; density of C10+ 0.877 g/cm3 (p.5)
    "composition": [("N2", 0.65), ("CO2", 2.11), ("C1", 43.18), ("C2", 7.30), ("C3", 4.78), ("iC4", 0.74),
                    ("nC4", 2.10), ("iC5", 0.76), ("nC5", 1.22), ("C6", 1.78), ("C7", 3.56, 90.1),
                    ("C8", 3.96, 103.7), ("C9", 2.80, 117.4), ("C10+", 25.06, 287.8, 0.877)],
    "separator": [(1, 0.0, 15.0)],     # the lab's single flash to stock tank (0 barg, 15 C)
    "cce": [(399.3, 0.9712), (370.5, 0.9765), (340.7, 0.9818), (321.6, 0.9855), (307.1, 0.9885), (294.6, 0.9909),
            (284.8, 0.9933), (274.8, 0.9957), (265.2, 0.9980), (256.1, 1.0000), (255.8, 1.0003), (243.5, 1.0164),
            (195.5, 1.1016), (160.8, 1.2078), (123.1, 1.4135), (104.1, 1.5841), (89.4, 1.7720), (80.9, 1.9182)],
    # differential depletion at 120 C: P barg, Rsd, Bod, residual oil density (g/cm3). The 0 barg row has no Rsd
    # printed: 0 by Rsd's definition. The "0 * at 15 C" row (Bod 1.000) is not at 120 C: left out.
    "dl": [(256.0, 157.3, 1.539, 0.690), (241.2, 147.3, 1.509, 0.698), (220.6, 134.7, 1.476, 0.705),
           (202.1, 122.4, 1.440, 0.716), (156.4, 97.0, 1.375, 0.734), (109.9, 72.4, 1.286, 0.767),
           (58.4, 46.0, 1.214, 0.792), (19.7, 25.1, 1.152, 0.815), (0.0, 0.0, 1.046, 0.831)],
    "viscosity": [(379.9, 0.412), (349.3, 0.405), (322.8, 0.399), (299.6, 0.388), (275.8, 0.376), (258.5, 0.369),
                  (256.1, 0.368), (247.5, 0.368), (222.5, 0.375), (201.5, 0.384), (173.6, 0.411), (144.3, 0.452),
                  (110.8, 0.513), (73.2, 0.615), (34.7, 0.764), (21.1, 0.856), (1.9, 1.052)],
}

# ------------------------------------------------------------------ PVT 31/2-14 (#64)
# GECO for A/S Norske Shell, Troll West oil, recombined separator sample. Report pages: summary p.3, recombined-fluid
# flash p.8, composition p.9, CCE p.10, differential liberation p.11, viscosity p.14. Pressures in barg.
# The report gives C10+ MW 288 (calculated) but no C10+ density, which the template needs. Completed by hand (the
# second workbook): C10+ SG 0.911, DERIVED from the stock-tank oil's density, 888.9 kg/m3 at 15 C (p.8), by ideal
# mixing of the stock-tank oil's composition (p.9: C10+ 75.73 mol %) with the Katz-Firoozabadi single-carbon-number
# molar masses and densities for C6-C9 and liquid densities for C2-C5 (stock-tank oil MW 242.7, the lab's 244).
PVT_31_2_14 = {
    "info": {"sample_name": "31/2-14 recombined (bottles 811089 oil, A 1014 gas)", "reservoir_temperature_c": 68.3,
             "saturation_pressure_bar": 157.0,                  # Pb at 68.3 C, barg (p.3, p.10)
             "unit_system": "METRIC", "pressure_reference": "gauge", "salinity_ppm": None,
             "p_min_bar": None, "p_max_bar": None,
             "measured_gor_sm3_sm3": 67.8,                      # single-stage flash to 15 C and 1 atm (p.8)
             "measured_bo_fb": 1.202,                           # Bo at bubble point, single flash (p.8)
             "measured_api": round(141.5 / 0.8889 - 131.5, 1)},  # stock-tank oil 888.9 kg/m3 at 15 C (p.8)
    "composition": [("N2", 0.30), ("CO2", 0.60), ("C1", 36.81), ("C2", 3.96), ("C3", 1.16), ("iC4", 0.99),
                    ("nC4", 0.32), ("iC5", 0.58), ("nC5", 0.14), ("C6", 1.17), ("C7", 3.83), ("C8", 4.83),
                    ("C9", 2.93), ("C10+", 42.38, 288.0, None)],
    "c10_sg_by_hand": 0.911,
    "separator": [(1, 0.0, 15.0)],
    "cce": [(300.7, 0.9848), (275.4, 0.9872), (250.6, 0.9896), (225.9, 0.9922), (201.6, 0.9949), (177.4, 0.9976),
            (157.0, 1.0000), (148.1, 1.0144), (131.1, 1.0486), (110.8, 1.1101), (88.9, 1.2163), (71.9, 1.3529),
            (58.0, 1.5318)],
    # DL at 68.3 C from Pb (p.11): P barg, Rs, Bo, density of saturated oil kg/m3. The 0 barg row has no Rs printed:
    # 0 by Rs's definition. The rows above Pb carry no Rs: left out.
    "dl": [(157.0, 62.50, 1.190, 787.5), (133.1, 53.48, 1.172, 794.0), (111.1, 45.28, 1.156, 799.9),
           (89.1, 36.96, 1.139, 806.4), (69.3, 29.59, 1.124, 812.1), (51.2, 22.70, 1.109, 818.0),
           (33.4, 15.69, 1.096, 823.2), (15.5, 8.28, 1.080, 829.7), (0.0, 0.0, 1.053, 842.2)],
    "viscosity": [(300.0, 2.298), (275.0, 2.238), (247.9, 2.148), (227.0, 2.093), (200.6, 2.010), (177.5, 1.906),
                  (159.0, 1.850), (151.8, 1.861), (121.2, 1.978), (102.4, 2.087), (78.8, 2.259), (57.4, 2.493),
                  (30.6, 2.917), (13.4, 3.269), (0.0, 3.707)],
}

# ------------------------------------------------------------------ SCAL 31/2-5 (#58)
# Core Laboratories UK, file UKSCAL 311-81039, for A/S Norske Shell. Two plugs tested both ways, each one rock type:
#   SATNUM 1 = plug 9B: air perm 7785 mD, ko at Swi 4378 mD, porosity 38.7 %, Swi 25.0 % (water-oil p.18, gas-oil p.21)
#   SATNUM 2 = plug 5B: air perm 1004 mD, ko at Swi 821 mD, porosity 43.4 %, Swi 26.4 % (water-oil p.9, gas-oil p.6)
# Values copied from the page images. kr relative to oil permeability at Swi, as printed. Pc not measured.
SCAL_WO = {9: [(25.0, 0.000, 1.000), (38.3, 0.129, 0.398), (41.8, 0.183, 0.321), (44.6, 0.233, 0.253),
               (47.6, 0.295, 0.183), (50.5, 0.372, 0.128), (53.3, 0.445, 0.087), (57.3, 0.510, 0.039),
               (59.8, 0.558, 0.025), (62.9, 0.584, 0.011), (65.5, 0.599, 0.0042), (67.7, 0.610, 0.0000)],
           5: [(26.4, 0.000, 1.000), (40.5, 0.036, 0.402), (43.5, 0.045, 0.345), (47.5, 0.056, 0.240),
               (52.3, 0.078, 0.148), (55.6, 0.097, 0.086), (58.6, 0.117, 0.044), (61.0, 0.147, 0.026),
               (63.6, 0.177, 0.012), (66.6, 0.227, 0.0047), (67.7, 0.239, 0.0029), (68.2, 0.250, 0.0023),
               (70.3, 0.297, 0.0000)]}       # (Sw %, krw, kro)
SCAL_GO = {9: [(100, 0.000, 1.000), (97.2, 0.054, 0.354), (96.0, 0.064, 0.298), (94.9, 0.072, 0.263),
               (91.9, 0.085, 0.156), (87.8, 0.117, 0.073), (86.2, 0.131, 0.055), (84.0, 0.150, 0.038),
               (80.7, 0.174, 0.017), (79.3, 0.202, 0.0082), (76.5, 0.232, 0.0044)],
           5: [(100, 0.000, 1.000), (94.6, 0.014, 0.580), (91.9, 0.024, 0.431), (88.6, 0.035, 0.291),
               (86.7, 0.051, 0.233), (82.6, 0.094, 0.153), (79.5, 0.148, 0.108), (77.1, 0.184, 0.076),
               (74.5, 0.223, 0.051), (71.7, 0.266, 0.030), (69.6, 0.305, 0.016), (66.2, 0.339, 0.0080)]}
#                                     (liquid saturation %, krg, kro)
SCAL_ROCK = [(1, "plug 9B, 7785 mD", 9), (2, "plug 5B, 1004 mD", 5)]
SCAL_SOURCE = "Core Laboratories UK, UKSCAL 311-81039, well 31/2-5 (Sodir), plug {}"

# ------------------------------------------------------------------ 31/2-5 wellhead (#128)
# Sodir FactMaps, layer 5000 `wellbore` (NLOD): UTM zone 31, npdid 210, total depth 2532 m, water 333 m
CORE_PHOTO_WELLS = [{"Wellbore": "31/2-5", "Purpose": "APPRAISAL", "Easting": 523507.71, "Northing": 6737535.76,
                     "KB (m)": 32.0}]

# ------------------------------------------------------------------ Troll West development plan (#64)
# An engineer's PLAN, not data: Troll West's FORCE wells are exploration wells (no perforations, controls or
# production). Two horizontal oil producers in the thin oil leg: GOC 1547 m and OWC 1568 m TVDSS (Sodir's wellbore
# history of 31/2-5: gas 1536-1579 m RKB, oil to an OWC at 1600 m RKB, KB 32 m; agrees with 31/2-10's GOC 1541 m
# sub-sea and 31/2-17 B's 1543 / 1558 m). P1 near 31/2-7 heading north, P2 near 31/2-9 heading south-south-west;
# KB 25 m; vertical to 1394 m MD, built at a constant rate to 90 degrees over 300 m (radius 191 m), then 1000 m
# horizontal at 1585 m below the rig floor = 1560 m TVDSS, mid oil leg; perforated along the horizontal section.
# From 2026-01-01: ORAT 1500 Sm3/d each, minimum BHP 130 bar (the reservoir is at about 158 bar at the GOC).
PLAN_KB, PLAN_KOP, PLAN_BUILD, PLAN_HORIZONTAL = 25.0, 1394.0, 300.0, 1000.0
PLAN_WELLS = [("P1", 524700.0, 6746800.0, 10.0), ("P2", 525600.0, 6750300.0, 200.0)]   # name, x, y, azimuth

# ------------------------------------------------------------------ Troll West geo grid (#59, #62)
TROLL_SPEC = {"surfaces": ["Sognefjord Fm. Top", "Fensfjord Fm. Top", "Krossfjord Fm. Top"], "layers": [10, 10],
              "areal": {"x0": 523000.0, "y0": 6736000.0, "dx": 125.0, "dy": 125.0, "nx": 64, "ny": 200}}
TROLL_TOPS_WELLS = [w.replace("_", "/") for w in TROLL_WELLS]


def _write_template_workbook(path: Path, template, info: dict, sheets: dict):
    """The ARSNT template (fluid or SCAL) filled: Info values by key, each sheet's rows replaced."""
    from openpyxl import load_workbook
    path.parent.mkdir(parents=True, exist_ok=True)
    template(path)
    wb = load_workbook(path)
    for row in wb["Info"].iter_rows(min_row=2):
        if row[0].value in info:
            row[1].value = info[row[0].value]
    for name, rows in sheets.items():
        ws = wb[name]
        ws.delete_rows(2, ws.max_row)
        for r in rows:
            ws.append(list(r))
    wb.save(path)
    return path


def pvt_15_12_4(root: Path) -> list[Path]:
    from arsnt.fluid.excel import write_template
    d = PVT_15_12_4
    out = root / "pvt/sodir-15-12-4/PVT 15-12-4 FMT-4B.xlsx"
    _write_template_workbook(out, write_template, d["info"], {
        "Composition": d["composition"], "Separator": d["separator"], "CCE": d["cce"], "Viscosity": d["viscosity"],
        "DL": [(p, rs, bo, round(rho * 1000, 1)) for p, rs, bo, rho in d["dl"]]})
    return [out]


def pvt_31_2_14(root: Path) -> list[Path]:
    from arsnt.fluid.excel import write_template
    d = PVT_31_2_14
    folder = root / "pvt/sodir-31-2-14"
    out = []
    for name, sg in (("PVT 31-2-14 as typed.xlsx", None), ("PVT 31-2-14 C10+ SG by hand.xlsx", d["c10_sg_by_hand"])):
        comp = [list(r[:3]) + [sg] if r[0] == "C10+" else list(r) for r in d["composition"]]
        out.append(_write_template_workbook(folder / name, write_template, d["info"], {
            "Composition": comp, "Separator": d["separator"], "CCE": d["cce"], "Viscosity": d["viscosity"],
            "DL": d["dl"]}))
    return out


def _corey_fit(wo, go):
    """Corey parameters fitted to one plug's measured tables, in ARSNT's Corey form (arsnt.res.pipeline):
      water-oil: s = (Sw - Swc) / (1 - Swc - Sorw);  krw = krw_max * s**nw;  krow = (1 - s)**now
      gas-oil:   s = (Sg - Sgc) / (1 - Swc - Sorg - Sgc);  krg = krg_max * s**ng;  krog = (1 - s)**nog
    From the measured end points, not fitted: Swc = the plug's Swi; Sorw = 1 - the last Sw (kro 0 there); krw_max =
    krw there; Sgc = 0 (gas flowed from the first step). Fitted: nw, now; Sorg, ng, nog, krg_max (the gas-oil test
    stopped before residual oil, so Sorg is a fit, bounded 0.05..0.5)."""
    import numpy as np
    from scipy.optimize import least_squares
    sw = np.array([r[0] for r in wo]) / 100
    krw, kro = np.array([r[1] for r in wo]), np.array([r[2] for r in wo])
    swc, sorw, krw_max = sw[0], 1 - sw[-1], krw[-1]
    s = (sw - swc) / (1 - swc - sorw)
    inner = (s > 0) & (s < 1)
    nw = least_squares(lambda p: krw_max * s[inner] ** p[0] - krw[inner], [2.0], bounds=([0.5], [8])).x[0]
    now = least_squares(lambda p: (1 - s[inner]) ** p[0] - kro[inner], [2.0], bounds=([0.5], [8])).x[0]
    sg = 1 - np.array([r[0] for r in go]) / 100
    krg, krog = np.array([r[1] for r in go]), np.array([r[2] for r in go])

    def gas(p):
        sorg, ng, nog, krg_max = p
        sn = np.clip(sg / (1 - swc - sorg), 0, 1)
        return np.concatenate([krg_max * sn ** ng - krg, (1 - sn) ** nog - krog])
    sorg, ng, nog, krg_max = least_squares(gas, [0.2, 2.0, 2.0, 0.6],
                                           bounds=([0.05, 0.5, 0.5, 0.05], [0.5, 8, 8, 1.0])).x
    return {"swc": round(swc, 4), "sorw": round(sorw, 4), "sorg": round(sorg, 4), "sgc": 0.0, "nw": round(nw, 3),
            "now": round(now, 3), "ng": round(ng, 3), "nog": round(nog, 3), "krw_max": round(krw_max, 4),
            "krg_max": round(krg_max, 4)}


def scal_31_2_5(root: Path) -> list[Path]:
    from arsnt.res.scal_excel import write_template
    folder = root / "scal/sodir-31-2-5"
    measured = _write_template_workbook(
        folder / "SCAL 31-2-5 measured.xlsx", write_template,
        {"unit_system": "METRIC", "field": "Troll, well 31/2-5", "lab": "Core Laboratories UK (for A/S Norske Shell)",
         "date": None},
        {"RockTypes": [(n, name, "tables", SCAL_SOURCE.format(f"{plug}B")) for n, name, plug in SCAL_ROCK],
         "SWOF": [(n, round(sw / 100, 4), krw, kro, None) for n, _, plug in SCAL_ROCK for sw, krw, kro in SCAL_WO[plug]],
         "SGOF": [(n, round(1 - sl / 100, 4), krg, kro, None) for n, _, plug in SCAL_ROCK
                  for sl, krg, kro in SCAL_GO[plug]]})
    rows = []
    for n, name, plug in SCAL_ROCK:
        c = _corey_fit(SCAL_WO[plug], SCAL_GO[plug])
        rows.append((n, name, "corey", "Corey fitted to " + SCAL_SOURCE.format(f"{plug}B"), c["swc"], c["sorw"],
                     c["sorg"], c["sgc"], c["nw"], c["now"], c["ng"], c["nog"], c["krw_max"], c["krg_max"]))
    corey = _write_template_workbook(
        folder / "SCAL 31-2-5 Corey.xlsx", write_template,
        {"unit_system": "METRIC", "field": "Troll, well 31/2-5",
         "lab": "Corey fitted to Core Laboratories UK's measured tables (derived, not measured)", "date": None},
        {"RockTypes": rows, "SWOF": [], "SGOF": []})
    return [measured, corey]


def _troll_interpret(src: Path, dst: Path):
    """Troll West's FORCE 2020 logs interpreted simply, and said so. DERIVED, not measured:
      VSH  = (GR - GR_clean) / (GR_shale - GR_clean), clipped 0..1; GR_clean / GR_shale = the well's 5th / 95th
             percentile of GR between 1300 and 2600 m TVDSS (the Viking group and its seal)
      PHIE = density porosity (2.65 - RHOB) / (2.65 - 1.0) * (1 - VSH), clipped 0..0.4 (quartz matrix, fluid
             1.0 g/cm3: in the gas leg it reads high, uncorrected)
      PERM = 10 ** (-2 + 15 * PHIE) mD, a generic sandstone transform (0.30 -> 316 mD), not Troll core data
    and a survey from the LAS position curves: md, x, y, tvd = -Z_LOC (TVDSS), one station every 25 m of MD."""
    import lasio
    import numpy as np
    import pandas as pd
    note = "derived by interpret_force_31_2.py (arsnt#59), not measured"
    las = lasio.read(str(src))
    d = las.df()
    tvdss = -d["Z_LOC"]
    win = (tvdss > 1300) & (tvdss < 2600) & d["GR"].notna()
    clean, shale = np.nanpercentile(d.loc[win, "GR"], [5, 95])
    vsh = ((d["GR"] - clean) / (shale - clean)).clip(0, 1)
    phie = ((2.65 - d["RHOB"]) / (2.65 - 1.0) * (1 - vsh)).clip(0, 0.4)
    perm = 10 ** (-2 + 15 * phie)
    for name, v, unit, desc in (("VSH", vsh, "v/v", f"shale volume from GR ({clean:.0f}-{shale:.0f} gAPI), {note}"),
                                ("PHIE", phie, "v/v", f"effective porosity from RHOB and VSH, {note}"),
                                ("PERM", perm, "mD", f"permeability, 10**(-2 + 15 PHIE), {note}")):
        las.append_curve(name, v.to_numpy(), unit=unit, descr=desc)
    las.write(str(dst), version=2.0)
    s = d[["DEPTH_MD", "X_LOC", "Y_LOC", "Z_LOC"]].dropna()
    s = s.iloc[np.unique(np.searchsorted(s["DEPTH_MD"].to_numpy(),
                                         np.arange(s["DEPTH_MD"].iloc[0], s["DEPTH_MD"].iloc[-1], 25.0)))]
    return pd.DataFrame({"well": str(las.well.WELL.value).strip(), "md": s["DEPTH_MD"].round(2),
                         "x": s["X_LOC"].round(2), "y": s["Y_LOC"].round(2), "tvd": (-s["Z_LOC"]).round(2)})


def _stations(src: Path):
    import lasio
    import numpy as np
    import pandas as pd
    las = lasio.read(str(src))
    d = las.df()[["DEPTH_MD", "X_LOC", "Y_LOC", "Z_LOC"]].dropna()
    md = d["DEPTH_MD"].to_numpy()
    s = d.iloc[np.unique(np.searchsorted(md, np.arange(md[0], md[-1], 25.0)))]
    return str(las.well.WELL.value).strip(), pd.DataFrame({"md": s["DEPTH_MD"].to_numpy(), "x": s["X_LOC"].to_numpy(),
                                                           "y": s["Y_LOC"].to_numpy(), "tvd": -s["Z_LOC"].to_numpy()})


def force_2020(root: Path) -> list[Path]:
    """Troll West's six wells (#59, #60): interpreted LAS and surveys, and the well tables, all DERIVED from the LAS
    position curves (no wellhead table, perforation or control: exploration wells). wells.csv: the top station's
    position, KB = MD - TVDSS there, Purpose EXPLORATION. surveys_xyz.csv for 31/2-1, -7, -9; surveys_incazi.csv for
    31/2-8, -10, -21 S (the direction between neighbouring stations, to check minimum curvature against the real
    trajectory); trajectory.csv: every well's x, y, tvdss every 25 m, what the inc/azi survey should give back."""
    import numpy as np
    import pandas as pd
    raw = root / LAS_RAW
    interp = root / FORCE / "troll-31-2-interpreted"
    interp.mkdir(parents=True, exist_ok=True)
    out = []
    surveys = []
    for w in TROLL_WELLS:
        surveys.append(_troll_interpret(raw / f"{w}.las", interp / f"{w}.las"))
        out.append(interp / f"{w}.las")
    pd.concat(surveys).to_csv(interp / "surveys.csv", index=False)
    out.append(interp / "surveys.csv")

    tables = root / FORCE / "troll-31-2-wells"
    tables.mkdir(parents=True, exist_ok=True)
    xyz_wells = TROLL_WELLS[:2] + TROLL_WELLS[3:4]           # 31/2-1, -7, -9
    wells, xyz, ia, traj = [], [], [], []
    for w in xyz_wells + [x for x in TROLL_WELLS if x not in xyz_wells]:
        name, s = _stations(raw / f"{w}.las")
        top = s.iloc[0]
        wells.append({"Wellbore": name, "Purpose": "EXPLORATION", "Easting": round(top.x, 2),
                      "Northing": round(top.y, 2), "KB (m)": round(top.md - top.tvd, 2)})
        traj.append(s.assign(well=name))
        if w in xyz_wells:
            xyz.append(pd.DataFrame({"Wellbore": name, "MD": s["md"].round(2), "Easting": s["x"].round(2),
                                     "Northing": s["y"].round(2), "TVDSS": s["tvd"].round(2)}))
        else:
            g = {k: np.gradient(s[k].to_numpy(), s["md"].to_numpy()) for k in ("x", "y", "tvd")}
            norm = np.sqrt(g["x"] ** 2 + g["y"] ** 2 + g["tvd"] ** 2)
            inc = np.degrees(np.arccos(np.clip(g["tvd"] / norm, -1, 1)))
            azi = np.degrees(np.arctan2(g["x"], g["y"])) % 360
            ia.append(pd.DataFrame({"Wellbore": name, "MD": s["md"].round(2), "Inclination": np.round(inc, 3),
                                    "Azimuth": np.round(azi, 3)}))
    for name, df in (("wells.csv", pd.DataFrame(wells)), ("surveys_xyz.csv", pd.concat(xyz)),
                     ("surveys_incazi.csv", pd.concat(ia)), ("trajectory.csv", pd.concat(traj).round(2))):
        df.to_csv(tables / name, index=False)
        out.append(tables / name)
    return out


def troll_west_plan(root: Path) -> list[Path]:
    import numpy as np
    import pandas as pd
    folder = root / FORCE / "troll-plan"
    folder.mkdir(parents=True, exist_ok=True)
    surveys, perfs, wells, controls = [], [], [], []
    for name, x, y, azi in PLAN_WELLS:
        wells.append({"Well": name, "Type": "PRODUCER", "Phase": "OIL", "Easting": x, "Northing": y,
                      "KB (m)": PLAN_KB})
        md = np.concatenate([np.arange(0.0, PLAN_KOP, 100.0), np.arange(PLAN_KOP, PLAN_KOP + PLAN_BUILD, 25.0),
                             np.arange(PLAN_KOP + PLAN_BUILD, PLAN_KOP + PLAN_BUILD + PLAN_HORIZONTAL + 1, 100.0)])
        inc = np.clip((md - PLAN_KOP) / PLAN_BUILD, 0, 1) * 90.0
        surveys += [{"Well": name, "MD": round(m, 1), "Inclination": round(i, 3), "Azimuth": azi}
                    for m, i in zip(md, inc)]
        perfs.append({"Well": name, "Date": "2026-01-01", "MD top": PLAN_KOP + PLAN_BUILD + 20,
                      "MD bottom": PLAN_KOP + PLAN_BUILD + PLAN_HORIZONTAL - 20})
        controls.append({"Well": name, "Date": "2026-01-01", "Control": "ORAT", "Rate": 1500.0, "BHP": 130.0})
    out = []
    for f, rows in (("plan_wells.csv", wells), ("plan_surveys.csv", surveys), ("perforations.csv", perfs),
                    ("controls.csv", controls)):
        pd.DataFrame(rows).to_csv(folder / f, index=False)
        out.append(folder / f)
    assert abs(PLAN_KOP + PLAN_BUILD / (math.pi / 2) - PLAN_KB - 1560) < 1   # mid oil leg, 1560 m TVDSS
    return out


def norne_history(root: Path) -> list[Path]:
    """Norne's history as a generic monthly table (#61), from opm-tests' norne/ECL.2014.2: the Eclipse run carries the
    history vectors per well, 1997-11-06 to 2006-12-01: WOPTH, WWPTH, WGPTH (cumulative oil, water and gas produced,
    Sm3) and for injection WWIT and WGIT, the run's cumulative water and gas injected (Norne's schedule gives
    injection as WCONINJE RATE controls with the reported rates; WWIRH, WGIRH are zero in this run).
      Norne monthly production.csv  the volume in each calendar month: the difference of the cumulative history at
                                    the month's ends; Days on = the month's days with any volume (report steps)
      wells.csv                     from the deck's WELSPECS, typed by the history (INJECTOR if it only injected)
      totals.csv                    each well's cumulative totals at the end of the history"""
    import numpy as np
    import pandas as pd
    from opm.io.ecl import ESmry
    norne = root / "opm-tests/norne"
    folder = root / "production/norne"
    vec = {"WOPTH": "Oil (Sm3)", "WWPTH": "Water (Sm3)", "WGPTH": "Gas (Sm3)", "WWIT": "Water injected (Sm3)",
           "WGIT": "Gas injected (Sm3)"}
    s = ESmry(str(norne / "ECL.2014.2/NORNE_ATW2013.SMSPEC"))
    dates = pd.to_datetime(s.dates())
    wells = sorted({k.split(":", 1)[1] for k in s.keys() if k.startswith(("WOPTH:", "WWIT:", "WGIT:"))})

    def series(k, w):
        key = f"{k}:{w}"
        return np.asarray(s[key], dtype=float) if key in s.keys() else np.zeros(len(dates))
    rows, totals = [], []
    months = pd.date_range(dates[0].to_period("M").start_time, dates[-1].to_period("M").start_time, freq="MS")
    for w in wells:
        cum = pd.DataFrame({v: series(k, w) for k, v in vec.items()}, index=dates)
        totals.append({"Wellbore": w, **cum.iloc[-1].round(1).to_dict()})
        edges = [cum[cum.index <= m].iloc[-1] if (cum.index <= m).any() else cum.iloc[0] * 0 for m in months]
        edges.append(cum.iloc[-1])
        flow = cum.diff().fillna(cum.iloc[0]).abs().sum(axis=1) > 0
        for m, a, b in zip(months, edges[:-1], edges[1:]):
            vol = (b - a).clip(lower=0)
            if vol.sum() <= 0:
                continue
            nxt = m + pd.offsets.MonthBegin(1)
            steps = flow[(flow.index > m) & (flow.index <= nxt)]
            days = (min(m.days_in_month, max(1, int(round(steps.mean() * m.days_in_month)))) if len(steps)
                    else m.days_in_month)
            rows.append({"Wellbore": w, "Month": m.date().isoformat(), **vol.round(1).to_dict(), "Days on": days})
    spec = {}
    for f in sorted((norne / "INCLUDE").rglob("*.SCH")) + [norne / "NORNE_ATW2013.DATA"]:
        txt = f.read_text(errors="replace").splitlines()
        for i, line in enumerate(txt):
            if line.strip().upper().startswith("WELSPECS"):
                for r in txt[i + 1:]:
                    r = r.split("--")[0].strip()
                    if not r:
                        continue
                    if r.startswith("/"):
                        break
                    p = r.replace("'", "").split()
                    if len(p) >= 6 and p[0] in wells:
                        spec.setdefault(p[0], {"Group": p[1], "I": int(p[2]), "J": int(p[3]), "Phase": p[5]})
    t = pd.DataFrame(totals).set_index("Wellbore")
    inj = (t["Water injected (Sm3)"] + t["Gas injected (Sm3)"]) > 0
    prod = (t["Oil (Sm3)"] + t["Water (Sm3)"] + t["Gas (Sm3)"]) > 0
    # an injector's phase: WATER if it injected water at all (Norne's WAG injectors took water and gas)
    wt = pd.DataFrame([{"Well": w, **spec.get(w, {}), "Type": "INJECTOR" if inj[w] and not prod[w] else "PRODUCER",
                        "Phase": ("WATER" if t.loc[w, "Water injected (Sm3)"] > 0 else "GAS")
                        if inj[w] and not prod[w] else "OIL"} for w in wells])[["Well", "Type", "Phase", "Group", "I", "J"]]
    folder.mkdir(parents=True, exist_ok=True)
    out = [folder / "Norne monthly production.csv", folder / "wells.csv", folder / "totals.csv"]
    pd.DataFrame(rows).to_csv(out[0], index=False)
    wt.to_csv(out[1], index=False)
    t.reset_index().to_csv(out[2], index=False)
    return out


def core_photos(root: Path) -> list[Path]:
    import pandas as pd
    out = root / "files/core-photos-31-2-5/wells.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(CORE_PHOTO_WELLS).to_csv(out, index=False)
    return [out]


def troll_surfaces(root: Path) -> list[Path]:
    """Troll West's Sognefjord and Fensfjord tops as IRAP classic and ZMAP+ ASCII grids (#62), for the file catalog:
    DERIVED, the surfaces of ARSNT's geo grid of Troll West (Sodir's tops kriged on a 125 m grid over 8 x 25 km, as
    testing/geo_inputs_check.py builds it), TVDSS in metres, positive down. No real open non-Volve surface was found;
    these test the file path (stored unchanged, catalogued, found), not the surfaces."""
    import tempfile

    import numpy as np
    import pandas as pd
    from arsnt.geo.build import build_grid, read_logs
    t = pd.read_excel(root / FORCE / "NPD_Lithostratigraphy_member_formations_all_wells.xlsx")
    t = t[t["Well identifier"].isin(TROLL_TOPS_WELLS)]
    tops = pd.DataFrame({"well_name": t["Well identifier"], "surface": t["Surface"], "x": t["X"], "y": t["Y"],
                         "tvd": -t["Z"]}).drop_duplicates(["well_name", "surface"], keep="last")
    interp = root / FORCE / "troll-31-2-interpreted"
    sv = pd.read_csv(interp / "surveys.csv").rename(columns={"well": "well_name"})
    logs = read_logs([str(interp / f"{w}.las") for w in TROLL_WELLS], surveys=sv)
    with tempfile.TemporaryDirectory() as tmp:
        build_grid(tops, logs, TROLL_SPEC, Path(tmp))
        nodes = np.load(Path(tmp) / "layer_nodes.npy")
    a = TROLL_SPEC["areal"]
    x0, y0, d = a["x0"], a["y0"], a["dx"]
    folder = root / "files/troll-surfaces"
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, k in (("sognefjord", 0), ("fensfjord", TROLL_SPEC["layers"][0])):
        z = nodes[k]
        ny, nx = z.shape
        lines = [f"-996 {ny} {d:.6f} {d:.6f}", f"{x0:.6f} {x0 + d * (nx - 1):.6f} {y0:.6f} {y0 + d * (ny - 1):.6f}",
                 f"{nx} 0.000000 {x0:.6f} {y0:.6f}", "0 0 0 0 0 0 0"]
        v = z.ravel()                     # IRAP: x fastest, from the south-west corner
        lines += [" ".join(f"{x:.4f}" for x in v[i:i + 6]) for i in range(0, len(v), 6)]
        (folder / f"troll_{name}.irap").write_text("\n".join(lines) + "\n")
        null = 9999900.0
        lines = [f"! Troll West {name}, TVDSS m, derived from arsnt's geo model (#59)", f"@{name} HEADER, GRID, 5",
                 f"15, {null:.1f}, , 4, 1",
                 f"{ny}, {nx}, {x0:.4f}, {x0 + d * (nx - 1):.4f}, {y0:.4f}, {y0 + d * (ny - 1):.4f}",
                 "0.0, 0.0, 0.0", "@"]
        v = np.flipud(z).T.ravel()        # ZMAP: column by column, each from north to south
        lines += ["".join(f"{x:15.4f}" for x in v[i:i + 5]) for i in range(0, len(v), 5)]
        (folder / f"troll_{name}.zmap").write_text("\n".join(lines) + "\n")
        out += [folder / f"troll_{name}.irap", folder / f"troll_{name}.zmap"]
    return out


DERIVE = {"pvt-15-12-4": pvt_15_12_4, "pvt-31-2-14": pvt_31_2_14, "scal-31-2-5": scal_31_2_5,
          "force-2020": force_2020, "troll-west-plan": troll_west_plan, "norne-history": norne_history,
          "core-photos-31-2-5": core_photos, "troll-surfaces": troll_surfaces}
