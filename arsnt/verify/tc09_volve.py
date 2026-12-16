"""Volve's raw data through the data manager: one real field with every type together, stored, read back and
consumed (#95; testing/data-management.md).

The data (Equinor's Volve data village, catalog equinor_asa_volve_data_village, volume volve; Equinor's licence based
on CC BY 4.0), an extract of 102 files, 845 MB (arsnt samples fetch volve-raw --databricks <profile>, or --from
<folder>; $VOLVE_RAW overrides):
  Production_data/           the daily production workbook
  Geophysical_Interpretations/
    Wells/                   OpenWorks well picks and perforations
    Horizons/, Faults/, Fault_polygons/   OpenWorks horizons (depth and time), fault sticks and polygons
  Well_logs_pr_WELL/         petrophysical LAS of 15/9-F-1 C, F-11, F-12, F-14
  Well_technical_data/       EDM.XML (wells, definitive surveys); Compass is empty
  Seismic/VSP/               the 15/9-F-15 A VSP and the checkshots
  Reports/                   the PUD (PDF)

This module is TC-09, and the Volve parts the other cases run (#267): TC-04 the geo study (geo), TC-05 the wells
(wells), TC-07 the files, TC-08 the whole study (whole, after_accept). The studies:
  VOLVE_RAW  (TC-09) the whole extract, as it came. Stored: production, tops, perforations, wells and surveys, logs and files,
             each as its source gives it; read back the way the modelers read them; the gaps the data has said. The
             well modeler reads its inputs (consumed).
  VOLVE_GEO  (TC-04) what a geo model of the Hugin reservoir needs: the picks, EDM (the surveys place the logs in TVD), the
             LAS of the two wells whose extract holds an interpretation (F-1 C, F-12), the Hugin horizons, and a
             geo.json (the engineer's: Hugin top to base, the top from its depth horizon). The geo modeler builds it.
  VOLVE_WHOLE (TC-08) the whole study to a run (the raw data, and its deck where the raw data stops). From the raw
             data: wells, surveys, tops, logs, the BCU and Hugin horizons, perforations and history. EDM's surveys are
             tied to the picks in depth (tied_surveys: EDM sits up to 45 m above OpenWorks, whose grid it is). From the Volve deck as
             ARSNT reads it ($VOLVE_DECK, study VOLVE_DECK), filled in by hand as an engineer would: the fluid (the
             deck's PVT tables of the region with the most pore volume), SCAL (its SWFN, SGFN, SOF3 as SWOF, SGOF),
             contacts and rock of that region, the type of the perforated wells with no production (F-1 B, F-11 B),
             and the perforations of the wells that produce with none in the export (F-1 C, F-15 D: the deck's
             connections as MD along the tied survey). The workbook's "15/9-F-11" is F-11 B (its perforations and the
             deck's P-F-11B agree), so its copy here names it so. Left out: F-11's and F-14's logs (no porosity) and
             the perforations of three wells of other platforms (no survey). The fluid comes from the deck, so the
             study's task chain (its data task waits for a lab report) is gone around: the models are built from the
             study's data as `arsnt study build` builds them, and the deck from them. The deck initialises and waits
             for the engineer: phase 2 (--after-accept) runs it once a person has accepted its initial state.

Reported, not a pass mark: how far each OpenWorks pick is from its well's EDM survey at the pick's MD.

  testing/volve_raw_check.py [--ws DIR] [--keep]            # phase 1: up to the whole study's initial state
  arsnt review accept-init <deck>                          # you, at a terminal (ARSNT_CONFIG=<ws>/arsnt.toml)
  testing/volve_raw_check.py --ws DIR --after-accept       # phase 2: Flow runs the whole study's deck

Prints PASS or FAIL per check; ends with "PASS volve raw" or exits 1.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .. import samples
from ..notebooks import runner
from .core import arsnt, call, check, init_study, workspace

RAW = Path(os.environ.get("VOLVE_RAW") or samples.env()["VOLVE_RAW"]).expanduser()
GI = "Geophysical_Interpretations"
PRODUCTION = "Production_data/Volve production data.xlsx"
PICKS = f"{GI}/Wells/Well_picks_Volve_v1.dat"
PERFS = f"{GI}/Wells/Well_perforations_Volve.dat"
EDM = "Well_technical_data/EDM.XML/Volve F.edm.xml"
HUGIN_TOP = f"{GI}/Horizons/Horizons_DEPTH/Official_Horizons/Hugin_Fm_Top+ST10010ZC11_Near_190314_adj2_2760_EasyDC+STAT+DEPTH.dat"
HUGIN_BASE = f"{GI}/Horizons/Horizons_DEPTH/Official_Horizons/Hugin_Fm_Base+ST10010ZC11_Near_190314_adj_2999_EasyDC+STAT+DEPTH.dat"
SEABED = f"{GI}/Horizons/Horizons_DEPTH/Other_Horizons/Seabed+VelBuild_04_08+PUB+DEPTH.dat"
LOGS_WITH_PHI = ["Well_logs_pr_WELL/15_9-F-1 C/05.PETROPHYSICAL INTERPRETATION/WLC_PETRO_COMPUTED_OUTPUT_1.LAS",
                 "Well_logs_pr_WELL/15_9-F-12/05.PETROPHYSICAL INTERPRETATION/WLC_PETRO_COMPUTED_OUTPUT_1.LAS",
                 "Well_logs_pr_WELL/15_9-F-12/05.PETROPHYSICAL INTERPRETATION/geomod09/NO_15_9-F-12_KLOGH_NEW.las"]
TOP, BASE = "Hugin Fm. VOLVE Top", "Hugin Fm. VOLVE Base"
GEO_FILES = [PICKS, EDM, HUGIN_TOP, HUGIN_BASE, *LOGS_WITH_PHI]     # VOLVE_GEO's inbox (TC-04), with its geo.json
BCU = f"{GI}/Horizons/Horizons_DEPTH/Official_Horizons/BCU+ST10010ZC11_NoF10_160913_adjVolve_EasyDC+STAT+DEPTH.dat"
DRAUPNE = "Draupne Fm. Top"                      # the BCU, the top of the Draupne
DECK = Path(os.environ.get("VOLVE_DECK") or samples.env()["VOLVE_DECK"]).expanduser()
WHOLE = "VOLVE_WHOLE"
WAITING: dict = {}


def need_raw() -> None:
    """Stop, naming what's missing, when the raw extract isn't there."""
    missing = [r for r in (PRODUCTION, PICKS, PERFS, EDM, HUGIN_TOP, SEABED, *LOGS_WITH_PHI) if not (RAW / r).is_file()]
    if missing:
        raise SystemExit(f"VOLVE_RAW={RAW}: missing {', '.join(missing[:3])} (Volve's data village extract: "
                         "arsnt samples fetch volve-raw --databricks <profile>, or --from <folder>)")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def new_study(cfg, name: str, requirement: str, files: list[str] | None) -> Path:
    folder = init_study(cfg, name, requirement)
    inbox = folder / "inbox"
    if files is None:
        shutil.copytree(RAW, inbox, dirs_exist_ok=True)
    for rel in files or []:
        (inbox / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RAW / rel, inbox / rel)
    return inbox


def messages(m: dict, modeler: str | None = None, severity: tuple = ()) -> list[str]:
    return [i["message"] for i in m["issues"]
            if (modeler is None or i["modeler"] == modeler) and (not severity or i["severity"] in severity)]


def production(cfg, con, name: str, m: dict) -> None:
    from arsnt.data import store
    from arsnt.data.load import well_name
    from arsnt.well.ingest import read_inputs, volve_history
    want = volve_history(RAW / PRODUCTION)
    want["well_name"] = want["well_name"].map(well_name)
    want["date"] = pd.to_datetime(want["date"]).dt.strftime("%Y-%m-%d")
    got = store.well_inputs(con, name)["history"]
    check(f"{name}: production: stored, a row per well and day",
          len(got) == len(want) and got["well_name"].nunique() == want["well_name"].nunique(),
          f"{len(got):,} rows, {got['well_name'].nunique()} wells; the workbook {len(want):,}, "
          f"{want['well_name'].nunique()}")
    bad = []
    for col in ("oil", "gas", "water", "water_inj", "bhp", "thp", "hours"):
        a = want.groupby("well_name")[col].sum(min_count=1)
        b = got.groupby("well_name")[col].sum(min_count=1)
        diff = (a - b.reindex(a.index)).abs()
        if (diff > 1e-6 * a.abs().clip(lower=1)).any():
            bad.append(f"{col}: {', '.join(diff[diff > 1e-6].index[:3])}")
    check(f"{name}: production: read back, each well's volumes, pressures and hours as in the workbook", not bad,
          "; ".join(bad))
    r = read_inputs(store.well_inputs(con, name))
    ev = [e for e in r["well_events"] if e["mode"] == "HISTORY"]
    dn = r.get("deck_names") or {}            # the deck's names for the long ones (#209)
    check(f"{name}: production: consumed, the well modeler replays it as history",
          {e["well_name"] for e in ev} >= {dn.get(w, w) for w in want["well_name"]} - {None},
          f"{len(ev):,} history events, {len({e['well_name'] for e in ev})} wells")


def tops(cfg, con, name: str, m: dict) -> None:
    from arsnt.data import openworks, store
    from arsnt.data.load import well_name
    want = openworks.read_picks(RAW / PICKS)
    want["well_name"] = want["well_name"].map(well_name)
    got = store.tops(con, name)
    j = want.merge(got, on=["well_name", "surface"], suffixes=("", "_db"), how="left")
    off = (j[["x", "y", "tvd"]].to_numpy() - j[["x_db", "y_db", "tvd_db"]].to_numpy())
    check(f"{name}: tops: stored and read back, each pick's x, y and TVDSS as in the export",
          len(got) == len(want) and np.nanmax(np.abs(off)) < 1e-6 and not j["tvd_db"].isna().any(),
          f"{len(got)} picks, {got['well_name'].nunique()} wells, {got['surface'].nunique()} surfaces; "
          f"{len(want.attrs['notes'])} left out and said")
    said = [x for x in messages(m, "geo") + messages(m, "data") + messages(m, "well")
            if "Well_picks_Volve_v1.dat" in x and "left out or changed" in x]
    check(f"{name}: tops: the picks left out (eroded, faulted out, not reached, crossed again) are said",
          said or not want.attrs["notes"], (said or ["-"])[0][:150])


def wells(cfg, con, name: str, m: dict) -> dict:
    from arsnt.data import edm, store
    from arsnt.well.ingest import read_inputs
    r = edm.read_edm(RAW / EDM)
    w = store.wells(con, name)
    check(f"{name}: wells: stored from EDM, every named wellbore with its wellhead and KB",
          set(r["wells"]["well_name"]) <= set(w["well_name"]) and w["kb"].notna().all(),
          f"{len(w)} wells; EDM {len(r['wells'])}, {len(r['notes'])} wellbores left out and said")
    sv = store.surveys(con, name)
    s = r["surveys"]
    j = s.merge(sv, on=["well_name", "md"], suffixes=("", "_db"))
    off = np.abs(j[["x", "y", "tvd"]].to_numpy() - j[["x_db", "y_db", "tvd_db"]].to_numpy())
    check(f"{name}: wells: the definitive surveys stored and read back as EDM gives them (metres, TVDSS)",
          len(sv) == len(s) and len(j) == len(s) and off.max() < 1e-6,
          f"{len(sv):,} stations, {sv['well_name'].nunique()} wells")
    t = w.set_index("well_name")
    typed = {k: (t.loc[k, "type"] if "type" in t else None) for k in ("15/9-F-12", "15/9-F-4", "15/9-F-5")}
    check(f"{name}: wells: type and phase from the production workbook (#203)",
          typed == {"15/9-F-12": "PRODUCER", "15/9-F-4": "INJECTOR", "15/9-F-5": "INJECTOR"},
          ", ".join(f"{k} {v}" for k, v in typed.items()))
    perf = store.well_inputs(con, name).get("perforations")
    check(f"{name}: perforations: stored, the undated ones from the well's first production (#190)",
          perf is not None and len(perf) and perf["date"].notna().all(),
          f"{0 if perf is None else len(perf)} intervals, {0 if perf is None else perf['well_name'].nunique()} wells")
    ri = read_inputs(store.well_inputs(con, name))
    traj = {t["well_name"] for t in ri.get("well_trajectory") or []}
    comp = {c["well_name"] for c in ri.get("well_completions") or []}
    surveyed = comp & set(s["well_name"])
    check(f"{name}: wells: consumed, the well modeler reads them: a trajectory for each completed well with a survey",
          ri.get("wells") and surveyed and traj >= surveyed,
          f"{len(ri['wells'])} wells, {len(traj)} trajectories; {len(comp)} wells completed, {len(surveyed)} with a "
          f"survey (no survey: {', '.join(sorted(comp - surveyed)) or 'none'})")
    hist = set(store.well_inputs(con, name)["history"]["well_name"])
    print(f"     produced or injected, no perforations: {', '.join(sorted(hist - comp)) or 'none'}; "
          f"perforated, no production: {', '.join(sorted(comp - hist)) or 'none'}")
    return r


def logs(cfg, con, name: str, m: dict) -> None:
    from arsnt.data import store
    las = [p for p in RAW.rglob("*") if p.suffix.lower() == ".las" and "Well_logs_pr_WELL" in p.parts]
    got = {f["original"]: f for f in store.files(con, name, category="logs")}
    rel = {str(p.relative_to(RAW)) for p in las}
    check(f"{name}: logs: each LAS stored byte for byte, tied to its well",
          rel <= set(got) and all(sha(got[r]["path"]) == sha(RAW / r) and got[r]["well_name"] for r in rel),
          f"{len(rel)} files; wells {sorted({got[r]['well_name'] for r in rel if r in got})}")
    gaps = messages(m, "geo", ("required",))
    no_phi = sorted({x.split(" (")[0] for x in gaps if "no porosity curve" in x})
    check(f"{name}: logs: porosity looked for per well (#188): F-1 C and F-12 have it (PHIF, #186); the extract "
          f"has none for F-11 and F-14, and that is said", no_phi == ["15/9-F-11", "15/9-F-14"], ", ".join(no_phi))


def files(cfg, con, name: str, m: dict) -> None:
    from arsnt.data import store
    cat = {f["original"]: f for f in store.files(con, name)}
    hz = [str(p.relative_to(RAW)) for p in (RAW / GI / "Horizons").rglob("*.dat")]
    ft = [str(p.relative_to(RAW)) for p in (RAW / GI).glob("Fault*/*.dat")]
    vsp = [str(p.relative_to(RAW)) for p in (RAW / "Seismic/VSP").rglob("*") if p.suffix.lower() == ".las"]
    want = {**{r: "surfaces" for r in hz}, **{r: "faults" for r in ft}, **{r: "seismic" for r in vsp},
            "Reports/Volve PUD .pdf": "documents"}
    bad = [f"{r}: {(cat.get(r) or {}).get('category')}" for r, c in want.items() if (cat.get(r) or {}).get("category") != c]
    check(f"{name}: files: horizons as surfaces, faults, VSP as seismic, the PUD as a document", not bad,
          "; ".join(bad)[:200] or f"{len(hz)} horizons, {len(ft)} fault files, {len(vsp)} VSP LAS, 1 report")
    two = (cat.get(SEABED) or {}).get("meta") or {}
    check(f"{name}: files: the two-horizon Seabed export inspected with both horizons (#202)",
          [h["domain"] for h in two.get("horizons", [])] == ["DEPTH", "TIME"],
          ", ".join(f"{h['name']} {h['domain']}" for h in two.get("horizons", [])))
    domains = {(cat.get(r) or {}).get("meta", {}).get("domain") for r in hz}
    check(f"{name}: files: each horizon with its domain and CRS", domains <= {"DEPTH", "TIME"} and all(
        (cat.get(r) or {}).get("meta", {}).get("crs") for r in hz), f"domains {sorted(map(str, domains))}")
    by_well = {f["original"] for f in store.files(con, name, well="15/9-F-15 A")}
    check(f"{name}: files: the F-15 A VSP folder's files are that well's (#193)", set(vsp) <= by_well,
          f"{len(set(vsp) & by_well)} of {len(vsp)}")
    unread = m.get("unreadable") or []
    check(f"{name}: nothing unreadable", not unread, "; ".join(unread)[:200])
    print("     not recognised: " + (", ".join(m.get("unrecognised") or []) or "none"))


def picks_vs_edm(con, name: str) -> list[dict]:
    """How far each OpenWorks pick is from its well's EDM survey at the pick's MD (reported)."""
    from arsnt.data import openworks, store
    from arsnt.data.load import well_name
    p = openworks.read_picks(RAW / PICKS)
    p["well_name"] = p["well_name"].map(well_name)
    sv = store.surveys(con, name)
    out = []
    for w, g in p.groupby("well_name"):
        s = sv[sv["well_name"] == w].sort_values("md")
        g = g[g["md"].between(s["md"].min(), s["md"].max())] if len(s) else g.iloc[0:0]
        if not len(g):
            continue
        at = {c: np.interp(g["md"], s["md"], s[c]) for c in ("x", "y", "tvd")}
        dh = np.hypot(g["x"] - at["x"], g["y"] - at["y"])
        dz = g["tvd"] - at["tvd"]
        out.append({"well": w, "picks": len(g), "horizontal_m": float(np.median(dh)), "horizontal_max_m": float(dh.max()),
                    "tvd_m": float(np.median(dz)), "tvd_max_m": float(dz.abs().max())})
    return out


def tied_surveys(sv: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """EDM's surveys tied to the OpenWorks picks in depth, for a study whose grid comes from the picks and horizons:
    each wellbore shifted in TVDSS by the median of its reservoir picks' offsets (Hugin and Heather sand, else all its
    picks) from the survey at their MD. A rigid shift keeps every station step as EDM gives it; x and y are kept
    (their offsets, 12-61 m, are under a cell or so). EDM puts the F wells' reservoir up to 45 m above OpenWorks (the
    two disagree, not the reader: it gives EDM's own bottom holes); a wellbore with no pick is left as EDM gives it."""
    from arsnt.data import openworks
    from arsnt.data.load import well_name
    p = openworks.read_picks(RAW / PICKS)
    p["well_name"] = p["well_name"].map(well_name)
    out, said = [], []
    for w, s in sv.groupby("well_name", sort=False):
        s = s.sort_values("md").copy()
        g = p[(p["well_name"] == w) & p["md"].between(s["md"].min(), s["md"].max())]
        r = g[g["surface"].str.contains("Hugin|Heather Fm. Sand")]
        g = r if len(r) else g
        if len(g):
            dz = float(np.median(g["tvd"] - np.interp(g["md"], s["md"], s["tvd"])))
            s["tvd"] = s["tvd"] + dz
            if abs(dz) >= 5:
                said.append(f"{w} {dz:+.0f} m")
        out.append(s)
    return pd.concat(out, ignore_index=True), said


def hugin_spec(dx: float = 100.0) -> dict:
    """The engineer's geo.json for the Hugin: top to base, 10 layers, dx-metre cells around the F wells' Hugin picks (a
    kilometre beyond), the top from its depth horizon."""
    from arsnt.data import openworks
    from arsnt.data.load import well_name
    p = openworks.read_picks(RAW / PICKS)
    p["well_name"] = p["well_name"].map(well_name)
    f = p[p["well_name"].str.startswith("15/9-F-") & p["surface"].isin([TOP, BASE])]
    x0, y0 = np.floor((f["x"].min() - 1000) / dx) * dx, np.floor((f["y"].min() - 1000) / dx) * dx
    return {"surfaces": [TOP, BASE], "layers": [10],
            "areal": {"x0": x0, "y0": y0, "dx": dx, "dy": dx, "nx": int(np.ceil((f["x"].max() + 1000 - x0) / dx)),
                      "ny": int(np.ceil((f["y"].max() + 1000 - y0) / dx))},
            "horizons": {TOP: Path(HUGIN_TOP).name}}


def geo(cfg, con) -> None:
    from arsnt.cli import _study_build
    from arsnt.data import store
    name = "VOLVE_GEO"
    print(f"\n== {name}: the Hugin reservoir's geo model from the picks, EDM, two wells' logs and its depth horizons")
    inbox = new_study(cfg, name, "#95: Volve's geo model from raw data", GEO_FILES)
    spec = hugin_spec()
    (inbox / "geo.json").write_text(json.dumps(spec, indent=1))
    call(cfg, "data", "start_task", name=name)
    m = call(cfg, "data", "load_study_data", name=name)
    req = messages(m, "geo", ("required", "decision"))
    check(f"{name}: geo is ready", m["ready"]["geo"] and not req, "; ".join(req)[:200])
    try:
        r = _study_build(cfg, con, "geo", name)
    except Exception as e:                      # noqa: BLE001  a refusal or crash is a FAIL
        r = {"ok": False, "message": f"{type(e).__name__}: {e}"}
    if not check(f"{name}: geo model built", r.get("ok"),
                 (r.get("spoken_summary") or r.get("message") or r.get("status") or "")[:200]):
        return
    said = [a for a in r.get("assumptions", []) if "from depth horizon" in a]
    check(f"{name}: consumed: the Hugin top from its depth horizon, and how far it is from the tops said (#191)", said,
          said[0][said[0].find(TOP + " from"):][:200] if said else "")
    lg = store.logs(con, name)
    sv = store.survey_xyz(con, name)
    ok = []
    for w in ("15/9-F-1 C", "15/9-F-12"):
        one, s = lg[lg["well_name"] == w], sv[sv["well_name"] == w]
        ok.append((w, len(one) > 0 and one["tvd"].max() <= s["tvd"].max() + 1, f"{w}: log TVD "
                   f"{one['tvd'].min():.0f}-{one['tvd'].max():.0f} m, survey to {s['tvd'].max():.0f} m" if len(one) else f"{w}: no log rows"))
    check(f"{name}: consumed: logs in MD placed in TVD with the EDM surveys, porosity from PHIF",
          all(o for _, o, _ in ok) and lg["phi"].notna().any(), "; ".join(d for _, _, d in ok))
    print(f"     QC: {r.get('qc_overall')} {r.get('qc_findings')}")


# ------------------------------------------------------------------------------------------------ the whole study
def _values(text: str, kw: str) -> np.ndarray:
    """A keyword's numbers in a deck file (n*v expanded)."""
    body = re.sub(r"--.*", "", "\n" + text).split("\n" + kw, 1)[1].split("/", 1)[0].split()
    return np.concatenate([np.full(int(x.split("*")[0]), float(x.split("*")[1])) if "*" in x else np.array([float(x)])
                           for x in body])


def _mapaxes(deck: Path) -> np.ndarray | None:
    for p in sorted(deck.parent.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".grdecl", ".inc", ".data"):
            t = p.read_text(errors="replace")
            if "\nMAPAXES" in t:
                return _values(t, "MAPAXES")[:6]
    return None


def _cell_centres(grdecl: Path, cells: set, axes) -> dict:
    """Corner-point cell centres (COORD, ZCORN), in map coordinates by the deck's MAPAXES."""
    t = grdecl.read_text()
    nx, ny, nz = (int(v) for v in re.sub(r"--.*", "", "\n" + t).split("\nSPECGRID", 1)[1].split()[:3])
    coord = _values(t, "COORD").reshape(ny + 1, nx + 1, 6)
    z = _values(t, "ZCORN").reshape(nz, 2, ny, 2, nx, 2)
    if axes is not None:          # a point on the y axis, the origin, a point on the x axis
        yx, yy, ox, oy, xx, xy = axes
        ex = np.array([xx - ox, xy - oy]) / np.hypot(xx - ox, xy - oy)
        ey = np.array([yx - ox, yy - oy]) / np.hypot(yx - ox, yy - oy)
    out = {}
    for (i, j, k) in cells:
        pts = []
        for a in (0, 1):
            for b in (0, 1):
                c = coord[j - 1 + b, i - 1 + a]
                for kk in (0, 1):
                    zz = z[k - 1, kk, j - 1, b, i - 1, a]
                    f = 0.0 if c[5] == c[2] else (zz - c[2]) / (c[5] - c[2])
                    pts.append((c[0] + f * (c[3] - c[0]), c[1] + f * (c[4] - c[1]), zz))
        x, y, zc = np.mean(pts, axis=0)
        if axes is not None:
            x, y = ox + x * ex[0] + y * ey[0], oy + x * ex[1] + y * ey[1]
        out[(i, j, k)] = (x, y, zc)
    return out


def _deck_perforations(conns: pd.DataFrame, survey: pd.DataFrame, centres: dict) -> tuple[float, float, float]:
    """A deck well's open connections as one MD interval along a survey: the stations nearest its connected cells'
    centres; and the median distance to them."""
    s = survey.sort_values("md")
    xyz = s[["x", "y", "tvd"]].to_numpy()
    mds, dist = [], []
    for r in conns.itertuples():
        for k in range(r.k1, r.k2 + 1):
            d = np.linalg.norm(xyz - np.array(centres[(r.i, r.j, k)]), axis=1)
            mds.append(float(s["md"].iloc[int(d.argmin())]))
            dist.append(float(d.min()))
    return min(mds), max(mds), float(np.median(dist))


def _pore_volume_region(folder: Path, kw: str) -> int:
    pv, r = (_values((folder / f"{k}.INC").read_text(), k) for k in ("PORV", kw))
    return int(max(np.unique(r), key=lambda v: pv[r == v].sum()))


def deck_fluid(cfg, con, info: dict, tables: dict, pvtnum: int, eqlnum: int) -> int:
    """The deck's PVT tables of one region as a fluid version, through the fluid modeler's profile (validated,
    submitted): the raw data has no lab report."""
    from arsnt.data import deck_source
    from arsnt.servers.data_server import DataService, wrap
    ft = {}
    for t, rows in tables["fluid"].items():
        key = next((k for k in ("pvtnum", "eqlnum") if rows and k in rows[0]), None)
        ft[t] = [dict(r, **{key: 1}) for r in rows if r[key] == (pvtnum if key == "pvtnum" else eqlnum)] if key else rows
    svc = DataService("fluid", cfg)

    def D(n, **k):
        r = wrap(svc, n)(**k)
        if not r.get("ok"):
            raise RuntimeError(r.get("message"))
        return r
    name = f"{WHOLE}_Fluid"
    said = [f"the PVT tables of {Path(info['source_path']).name}'s PVTNUM {pvtnum} (the most pore volume) and its "
            f"RSVD (EQLNUM {eqlnum}), as the one region: Volve's raw data has no PVT report"]
    v = D("create_version", kind="fluid", model_name=name, source_file_ids=[info["source_file_id"]],
          header={**info["headers"]["fluid"], "source_deck_file_id": info["source_file_id"], "assumptions_json": said,
                  "user_description": f"study {WHOLE}: the Volve deck's PVT",
                  "spec_json": {"data_source": {"study": "VOLVE_DECK", "deck": info["source_path"], "pvtnum": pvtnum}}})
    for t, rows in ft.items():
        if rows:
            D("write_tables", kind="fluid", version_id=v["version_id"], table=t, rows=rows)
    val = D("run_validator", kind="fluid", version_id=v["version_id"])
    if not val["passed"]:
        raise RuntimeError(val["spoken_summary"])
    rep = deck_source._qc_report(con, runner.qc_report_path(cfg.file_store, "fluid", name, v["version"], v["version_id"]), "fluid", name,
                                 v["version"], info, ft, [str(w) for w in val["warnings"]], said)
    rid = D("register_file", path=str(rep), kind="qc_report")["file_id"]
    sub = D("submit_for_review", kind="fluid", version_id=v["version_id"], qc_report_file_id=rid,
            metrics={"from_deck": Path(info["source_path"]).name})
    return v["version_id"] if sub["header"]["status"] == "approved" else -1


def whole_inbox(cfg, con, inbox: Path) -> dict:
    """VOLVE_WHOLE's inbox (TC-08, and its case folder: arsnt samples cases build): the raw extract less what is left
    out, two files corrected, and what the raw data lacks REVERSE-ENGINEERED from Volve's deck (read into a study
    VOLVE_DECK). Returns the deck's tables and regions (the fluid is built from them: no inbox file carries it), and
    `made`: each inbox file that isn't a raw file as it came, {path: (provenance, how)}."""
    from arsnt.data import deck_source, edm, store
    from arsnt.well.names import deck_names
    init_study(cfg, "VOLVE_DECK", "#95: what Volve's raw data lacks, from its deck")
    m = deck_source.load_deck(con, "VOLVE_DECK", DECK)
    if not m.get("deck"):
        raise RuntimeError(f"VOLVE_DECK: the deck wasn't read: {m.get('spoken_summary', '')[:200]}")
    info = deck_source.deck_info(con, "VOLVE_DECK")
    T = deck_source.deck_tables(con, "VOLVE_DECK")
    folder = Path(store.verified_path(con, next(x["data_file_id"] for x in info["props"] if x["keyword"] == "PORO"))).parent
    R, S, P = (_pore_volume_region(folder, k) for k in ("EQLNUM", "SATNUM", "PVTNUM"))
    rev = f"reverse-engineered from Volve's deck {DECK.name}"
    made: dict[str, tuple[str, str]] = {}

    # SCAL: the deck's family II tables as SWOF and SGOF rows; the contacts and rock of EQLNUM R
    sw, sg, so = (pd.DataFrame([r for r in T["res"][k] if r["satnum"] == S]).sort_values(c)
                  for k, c in (("swfn", "sw"), ("sgfn", "sg"), ("sof3", "so")))
    swc = float(sw["sw"].min())
    swof = [{"sw": a, "krw": b, "krow": float(np.interp(1 - a, so["so"], so["krow"])), "pcow": c}
            for a, b, c in zip(sw["sw"], sw["krw"], sw["pcow"])]
    sgof = [{"sg": a, "krg": b, "krog": float(np.interp(1 - a - swc, so["so"], so["krog"])), "pcog": c}
            for a, b, c in zip(sg["sg"], sg["krg"], sg["pcog"]) if a <= 1 - swc + 1e-9]
    c = next(r for r in T["res"]["contacts"] if r["eqlnum"] == R)
    rock = next(r for r in T["res"]["rock"] if r["region"] == R)
    contacts = {k: c[k] for k in ("datum_depth", "datum_pressure", "owc_depth")}
    if c["goc_depth"] > c["datum_depth"] - 1000:        # Volve's GOC at 500 m: no gas cap
        contacts["goc_depth"] = c["goc_depth"]
    # the engineer's grid for the whole study: from the BCU (the Draupne's top) to the Hugin's base, 3 layers over the
    # Draupne and Heather and 10 over the Hugin, each surface from its depth horizon, 50 m cells. Not the Hugin alone:
    # F-11 B's Hugin perforations (the export's own TVDSS) are 10-45 m above the Hugin top horizon and above the
    # picks' surface (F-11 B runs a kilometre in the Hugin past its one pick); F-5 is perforated in the base's last
    # metres, where it dips 30 m in 100
    sp = hugin_spec(50.0)
    spec = {**sp, "surfaces": [DRAUPNE, TOP, BASE], "layers": [3, 10],
            "horizons": {DRAUPNE: Path(BCU).name, TOP: Path(HUGIN_TOP).name, BASE: Path(HUGIN_BASE).name}, "contacts": contacts, "rock": {"p_ref": rock["p_ref"], "cr": rock["cr"]},
            "scal": [{"satnum": 1, "swof": swof, "sgof": sgof,
                      "source": f"{DECK.name} SATNUM {S} (SWFN, SGFN, SOF3 as SWOF, SGOF)"}]}

    shutil.copytree(RAW, inbox, dirs_exist_ok=True)
    for rel in ("Well_logs_pr_WELL/15_9-F-11", "Well_logs_pr_WELL/15_9-F-14"):   # no porosity in the extract
        shutil.rmtree(inbox / rel)
    perf = inbox / PERFS                                  # the F wells' only: the others are of other platforms
    lines = perf.read_text(encoding="latin-1").splitlines(True)
    perf.write_text("".join([lines[0]] + [x for x in lines[1:] if "15/9-F-" in x]), encoding="latin-1")
    made[PERFS] = ("derived", "the raw file's lines of the F wells only (the others are of other platforms, with no "
                              "survey in the extract)")
    wb = pd.read_excel(RAW / PRODUCTION, sheet_name=0)     # the workbook's F-11 is F-11 B
    wb["NPD_WELL_BORE_NAME"] = wb["NPD_WELL_BORE_NAME"].replace({"15/9-F-11": "15/9-F-11 B"})
    wb.to_excel(inbox / PRODUCTION, index=False)
    made[PRODUCTION] = ("derived", "the raw workbook's first sheet, its well 15/9-F-11 named 15/9-F-11 B (its "
                                   "perforations and the deck's P-F-11B agree)")
    (inbox / "geo.json").write_text(json.dumps(spec, indent=1))
    made["geo.json"] = ("reverse-engineered", f"the grid is the engineer's (BCU to Hugin base, 3 + 10 layers, 50 m "
                        f"cells); the contacts, rock and SCAL are {rev} (EQLNUM {R}, SATNUM {S}: the regions with "
                        f"the most pore volume)")
    # from the deck: the types of the perforated wells with no production, and the perforations of the producers
    # with none in the export (its connections as MD along EDM's survey); in files named so
    ew = edm.read_edm(RAW / EDM)
    heads, (sv, said) = ew["wells"].set_index("well_name"), tied_surveys(ew["surveys"])
    dwell = {re.sub(r"^[A-Z]+-", "", w["well_name"]): w for w in T["well"]["wells"]}
    rows = [{"well_name": w, "x": heads.loc[w, "x"], "y": heads.loc[w, "y"], "kb": heads.loc[w, "kb"],
             "type": dwell[n]["well_type"], "phase": "WATER" if dwell[n]["well_type"] == "INJECTOR" else "OIL"}
            for w in ("15/9-F-1 B", "15/9-F-11 B") for n in [deck_names([w]).get(w, w)]]
    pd.DataFrame(rows).to_csv(inbox / "wells from the deck.csv", index=False)
    made["wells from the deck.csv"] = ("reverse-engineered", f"the type and phase of F-1 B and F-11 B (perforated, "
                                       f"with no production in the raw data), {rev}; their wellheads from EDM")
    comp = pd.DataFrame(T["well"]["well_completions"])
    grd = folder / "GRID.GRDECL"
    axes = _mapaxes(DECK)
    perfs, far = [], []
    for w in ("15/9-F-1 C", "15/9-F-15 D"):
        dn = "P-" + deck_names([w])[w]
        g = comp[(comp["well_name"] == dn) & (comp["state"] == "OPEN")]
        cells = {(r.i, r.j, k) for r in g.itertuples() for k in range(r.k1, r.k2 + 1)}
        top, bot, d = _deck_perforations(g.drop_duplicates(["i", "j", "k1", "k2"]), sv[sv["well_name"] == w],
                                         _cell_centres(grd, cells, axes))
        perfs.append({"well_name": w, "date": str(g["event_date"].min())[:10], "top_md": top, "bottom_md": bot})
        far.append(f"{w} {top:.0f}-{bot:.0f} m MD ({dn}, its cells {d:.0f} m from the tied survey)")
    pd.DataFrame(perfs).to_csv(inbox / "perforations from the deck.csv", index=False)
    made["perforations from the deck.csv"] = ("reverse-engineered", f"the perforations of F-1 C and F-15 D (they "
                                              f"produce, with none in the raw data): {rev}, its connections as MD "
                                              f"along EDM's survey tied to the picks")
    print("     from the deck: " + "; ".join(far) + "; " + ", ".join(f"{r['well_name']} {r['type']}" for r in rows))
    # EDM's wellbores and its surveys tied to the picks, in place of the EDM export: the grid comes from OpenWorks
    shutil.rmtree(inbox / Path(EDM).parent)
    ew["wells"].to_csv(inbox / "wells from EDM.csv", index=False)
    sv.to_csv(inbox / "surveys from EDM tied to the picks.csv", index=False)
    made["wells from EDM.csv"] = ("derived", f"the wellbores of the raw {Path(EDM).name}, as a table")
    made["surveys from EDM tied to the picks.csv"] = ("derived", f"the definitive surveys of the raw {Path(EDM).name},"
                                                      f" shifted in depth to the OpenWorks picks (EDM sits up to 45 m "
                                                      f"above them)")
    print(f"     EDM's surveys tied to the picks, TVDSS shift: {', '.join(said)}")
    return {"loaded": m, "info": info, "T": T, "R": R, "S": S, "P": P, "made": made}


def whole(cfg, con) -> None:
    from arsnt.cli import _study_build
    from arsnt.core import studies
    from arsnt.data import store
    from arsnt.deck.build import build_deck
    from arsnt.res.pipeline import build_res_model
    from arsnt.well.pipeline import build_well_model
    print(f"\n== {WHOLE}: Volve's raw data to a run, the gaps from its deck ({DECK.name})")
    arsnt("study", "init", WHOLE, "--requirement", "#95: Volve, the whole study from raw data",
          "--start-date", "2007-09-01", "--end-date", "2016-10-01", "--report", "yearly")
    st = studies.status(con, WHOLE)["study"]
    try:
        w = whole_inbox(cfg, con, Path(st["folder"]) / "inbox")
    except RuntimeError as e:
        check("VOLVE_DECK: the deck read (fluid, SCAL, contacts, wells)", False, str(e)[:150])
        return
    check("VOLVE_DECK: the deck read (fluid, SCAL, contacts, wells)", True,
          w["loaded"].get("spoken_summary", "")[:150])
    print(f"     the deck's regions with the most pore volume: EQLNUM {w['R']}, SATNUM {w['S']}, PVTNUM {w['P']}")
    try:
        fluid = deck_fluid(cfg, con, w["info"], w["T"], w["P"], w["R"])
    except RuntimeError as e:
        fluid = -1
        print(f"     {e}")
    if not check(f"{WHOLE}: fluid: the deck's PVT of PVTNUM {w['P']}, validated and approved", fluid > 0):
        return

    arsnt("study", "task", WHOLE, "data", "start")
    m = call(cfg, "data", "load_study_data", name=WHOLE)
    req = [f"{i['modeler']}: {i['message']}" for i in m["issues"] if i["severity"] in ("required", "decision")
           and i["modeler"] != "fluid"]
    check(f"{WHOLE}: geo, res and well ready from the raw data and the deck's part", all(
        m["ready"][k] for k in ("geo", "res", "well")) and not req, "; ".join(req)[:250])
    said = [i["message"] for i in m["issues"] if "but has no perforation" in i["message"]]
    check(f"{WHOLE}: no well produces without a perforation (#207)", not said, "; ".join(said)[:200])
    spec_ = st["spec"]
    ids, src = {"fluid": fluid}, {"study": WHOLE}
    builders = {
        "geo": lambda: _study_build(cfg, con, "geo", WHOLE),
        "res": lambda: build_res_model(cfg, spec=store.res_spec(con, WHOLE), name=spec_["models"]["res"],
                                       geo_version_id=ids["geo"], description=f"study {WHOLE}", data_source=src,
                                       source_file_ids=store.source_file_ids(con, WHOLE, store.FOR["res"])),
        "well": lambda: build_well_model(cfg, store.well_inputs(con, WHOLE), spec_["models"]["well"],
                                         start_date=spec_["start_date"], geo_version_id=ids["geo"],
                                         description=f"study {WHOLE}", data_source=src,
                                         source_file_ids=store.source_file_ids(con, WHOLE, store.FOR["well"]))}
    for kind, build in builders.items():
        t0 = time.time()
        try:
            r = build()
        except Exception as e:                  # noqa: BLE001  a refusal or crash is a FAIL
            r = {"ok": False, "message": f"{type(e).__name__}: {e}"}
        if not check(f"{WHOLE}: {kind} built and approved ({time.time() - t0:.0f} s)",
                     r.get("ok") and r.get("status") == "approved",
                     (r.get("spoken_summary") or r.get("message") or "")[:200]):
            return
        ids[kind] = r["version_id"]
        if kind == "well":
            named = [a for a in r.get("assumptions", []) if "deck names" in a]
            check(f"{WHOLE}: the wells get deck names (#209)", named, named[0][:200] if named else "")
    ds = {"name": spec_["deck"], "requirement": spec_["requirement"], "start_date": spec_["start_date"],
          "report": spec_["report"], **ids, **{k: spec_[k] for k in ("years", "end_date", "summary") if spec_.get(k)}}
    t0 = time.time()
    try:
        d = build_deck(ds, dataclasses.replace(cfg, auto_approve=False))   # a person accepts the initial state
    except Exception as e:                      # noqa: BLE001
        d = {"ok": False, "spoken_summary": f"{type(e).__name__}: {e}"}
    if not check(f"{WHOLE}: the deck built and validated ({time.time() - t0:.0f} s)", d.get("ok"),
                 (d.get("spoken_summary") or "")[:250]):
        return
    check(f"{WHOLE}: the deck initialises and waits for its initial state to be accepted",
          d.get("init_review") == "waiting", (d.get("spoken_summary") or "")[:250])
    WAITING.update(deck_id=d["deck_id"], deck=ds["name"],
                   warnings=[c["check"] for c in (d.get("init_view") or {}).get("checks", []) if c["status"] != "pass"])


def after_accept(cfg) -> None:
    """Phase 2: once a person has accepted the whole study's initial state, Flow runs its deck."""
    from arsnt.core import db
    con = db.connect(cfg.database)
    print(f"\n== {WHOLE}: after its initial state was accepted")
    row = con.execute("SELECT d.id, d.name, r.decision, r.reviewer FROM init_reviews r JOIN decks d ON d.id = "
                      "r.deck_id ORDER BY r.id DESC LIMIT 1").fetchone()
    if not check(f"{WHOLE}: the initial state was accepted (not automatically)",
                 row and row[2] == "accepted" and not str(row[3]).startswith("auto"),
                 f"deck {row[0]}: {row[2]} by {row[3]}" if row else "no decision recorded"):
        return
    t0 = time.time()
    r = arsnt("run", "--deck", row[1], ok_codes=(0, 1, 2))
    try:
        out = json.loads(r.stdout[r.stdout.index("{"):])
    except ValueError:
        out = {}
    if not check(f"{WHOLE}: OPM Flow runs the deck to its end ({time.time() - t0:.0f} s)", out.get("ok"),
                 (r.stderr.strip().splitlines() or [""])[-1][:200]):
        return
    from opm.io.ecl import ESmry
    sm = ESmry(out["smspec"])
    keys = set(sm.keys())
    days = np.asarray(sm["TIME"], dtype=float)
    oil = {k.split(":")[1]: float(np.trapezoid(np.asarray(sm[k], dtype=float), days)) for k in keys
           if k.startswith("WOPR:")}
    hist = {k.split(":")[1]: float(np.trapezoid(np.asarray(sm[k], dtype=float), days)) for k in keys
            if k.startswith("WOPRH:")}
    check(f"{WHOLE}: the producers produce oil", oil and any(v > 0 for v in oil.values()),
          ", ".join(f"{w} {v / 1e6:.2f}" for w, v in sorted(oil.items()) if v > 0) + " million Sm3")
    print("     oil, simulated against the history the deck gave Flow (million Sm3): "
          + ", ".join(f"{w} {oil.get(w, 0) / 1e6:.2f} / {hist[w] / 1e6:.2f}" for w in sorted(hist) if hist[w] > 0))


def _run(cfg, con) -> None:
    from arsnt.data import store
    name = "VOLVE_RAW"
    print(f"\n== {name}: Volve's raw extract as it came ({sum(1 for p in RAW.rglob('*') if p.is_file())} files)")
    new_study(cfg, name, "#95: Volve's raw data through the data manager", None)
    call(cfg, "data", "start_task", name=name)
    t0 = time.time()
    m = call(cfg, "data", "load_study_data", name=name)
    print(f"     loaded in {time.time() - t0:.0f} s; {len(m['issues'])} issues")
    production(cfg, con, name, m)
    tops(cfg, con, name, m)
    wells(cfg, con, name, m)
    logs(cfg, con, name, m)
    files(cfg, con, name, m)
    filed = {f["original"] for f in store.files(con, name)}
    gone = [str(p.relative_to(RAW)) for p in RAW.rglob("*") if p.is_file() and str(p.relative_to(RAW)) not in filed]
    check(f"{name}: every file of the extract filed, or said as not recognised and left in the inbox",
          set(gone) <= set(m.get("unrecognised") or []), f"{len(filed)} filed; not recognised: {', '.join(gone)}"[:250])
    print("\n     picks against EDM (each pick's x, y, TVDSS less the survey at its MD; median and largest):")
    for d in picks_vs_edm(con, name):
        print(f"       {d['well']:<14} {d['picks']:>3} picks  horizontal {d['horizontal_m']:6.1f} m (max "
              f"{d['horizontal_max_m']:6.1f})  TVD {d['tvd_m']:+7.1f} m (max {d['tvd_max_m']:6.1f})")
    for x in ("required",):
        left = [i for i in m["issues"] if i["severity"] == x]
        print(f"\n     {x} gaps left ({len(left)}), the data's own:")
        for i in left:
            print(f"       {i['modeler']}: {i['message'][:150]}")


CASE = "TC-09"
TITLE = "Volve's raw data: every type together"
SAMPLES = ['volve-raw']


def run(ws: Path) -> None:
    """The whole extract in one study. Its parts are the cases of their own: TC-04 the geo model (geo), TC-05 the
    wells, TC-07 the files, TC-08 the whole study to a run (whole, after_accept)."""
    need_raw()
    cfg, con = workspace(ws)
    _run(cfg, con)

