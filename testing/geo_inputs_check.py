#!/usr/bin/env python3
"""Geo inputs on real data, through to the geo model (#59; testing/data-management.md).

Real data: Troll West, six wells in block 31/2 from the FORCE 2020 LAS files (Zenodo 10.5281/zenodo.4351156; NLOD
2.0), and Sodir's lithostratigraphic tops for them as published with the same record
(NPD_Lithostratigraphy_member_formations_all_wells.xlsx). The logs are raw (GR, RHOB, NPHI, resistivity, sonic),
indexed in MD from RKB, with each sample's position (X_LOC, Y_LOC, Z_LOC = TVDSS, negative down).

Two studies:
  GEO_AS_DELIVERED  the LAS files and the tops workbook as they came, with a geo.json
      stored:    each LAS in data/logs/ byte for byte, in data_files with its sha256; each curve's unit, depth range
                 and statistics in data_log_curves; the tops in data_tops; the spec in data_geo_spec
      read back: log_stats and log_samples match lasio on the same file; study_data_rows gives the tops as in the
                 workbook (tvd = -Z)
      gaps:      no porosity log in any well: a required gap per well, and geo not ready
  GEO_INTERPRETED   the same wells interpreted by hand (scripts/interpret_force_31_2.py: PHIE, VSH, PERM derived from
                    GR and RHOB, and a survey per well from the LAS positions), with Sodir's whole tops workbook
                    (since #109; the 112 wells outside the grid are left out and named since #113)
      consumed:  geo ready and built; logs in MD placed with the surveys; QC: the surfaces honour the tops, the model
                 honours the upscaled logs

  testing/geo_inputs_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS geo inputs" or exits 1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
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
ROOT = Path(os.environ.get("FORCE_2020") or samples.env()["FORCE_2020"])
RAW = ROOT / "las" / "Force_2020_all_wells_train_test_blind_hidden_final"
INTERPRETED = ROOT / "troll-31-2-interpreted"
TOPS = ROOT / "NPD_Lithostratigraphy_member_formations_all_wells.xlsx"
WELLS = ["31/2-1", "31/2-7", "31/2-8", "31/2-9", "31/2-10", "31/2-21 S"]
SPEC = {"surfaces": ["Sognefjord Fm. Top", "Fensfjord Fm. Top", "Krossfjord Fm. Top"], "layers": [10, 10],
        "areal": {"x0": 523000.0, "y0": 6736000.0, "dx": 125.0, "dy": 125.0, "nx": 64, "ny": 200}}
# 125 m cells: Troll's flanks dip steeply between the wells (Sognefjord drops 275 m from 31/2-8 to 31/2-21 S, 1.9 km
# apart), and at 250 m the corner points can't reach 31/2-21 S's pick (10 m short, #110)

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def call(cfg, profile, tool, **kw):
    from arsnt.servers.data_server import DataService, wrap
    return wrap(DataService(profile, cfg), tool)(**kw)


def las_file(folder: Path, well: str) -> Path:
    return folder / (well.replace("/", "_") + ".las")


def sodir_tops():
    """The workbook's rows for the six wells, as the modelers' tops: tvd is TVDSS, positive down (Z is negative)."""
    import pandas as pd
    t = pd.read_excel(TOPS)
    t = t[t["Well identifier"].isin(WELLS)]
    return pd.DataFrame({"well_name": t["Well identifier"], "surface": t["Surface"], "x": t["X"], "y": t["Y"],
                         "tvd": -t["Z"]})


def load(cfg, name: str, inbox_files: dict[str, Path | str], also=None) -> dict:
    folder = Path(call(cfg, "deck", "init_study", name=name, requirement="#59: geo inputs on real data")
                  ["study"]["folder"])
    for dst, src in inbox_files.items():
        p = folder / "inbox" / dst
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(src, Path):
            shutil.copy(src, p)
        else:
            p.write_text(src)
    if also:
        also(folder / "inbox")
    call(cfg, "data", "start_task", name=name)
    return call(cfg, "data", "load_study_data", name=name)


def as_delivered(cfg, con) -> None:
    import lasio
    import numpy as np
    name = "GEO_AS_DELIVERED"
    print(f"\n== {name}: the FORCE 2020 LAS files and Sodir's tops workbook as they came")
    files = {f"logs/{las_file(RAW, w).name}": las_file(RAW, w) for w in WELLS}
    files |= {TOPS.name: TOPS, "geo.json": json.dumps(SPEC, indent=2)}
    m = load(cfg, name, files)
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]

    stored = {r["well_name"]: dict(r) for r in con.execute(
        "SELECT well_name, path, sha256 FROM data_files WHERE study_id = ? AND format = 'las'", (sid,))}
    same = [w for w in WELLS if w in stored and "/data/logs/" in stored[w]["path"]
            and stored[w]["sha256"] == hashlib.sha256(las_file(RAW, w).read_bytes()).hexdigest()
            and Path(stored[w]["path"]).read_bytes() == las_file(RAW, w).read_bytes()]
    check(f"{name}: stored: each LAS in data/logs/, byte for byte, with its sha256", same == WELLS,
          f"{len(same)} of {len(WELLS)}; catalogued wells {sorted(stored)}")

    stats = {(s["well_name"], s["mnemonic"]): s for s in call(cfg, "geo", "log_stats", name=name)["curves"]}
    bad = []
    for w in WELLS:
        las = lasio.read(str(las_file(RAW, w)))
        for c in las.curves[1:]:
            v = np.asarray(c.data, dtype=float)
            ok = ~np.isnan(v)
            s = stats.get((w, c.mnemonic))
            depth = las.index[ok]
            want = (int(ok.sum()), c.unit or None, *((float(depth.min()), float(depth.max()), float(v[ok].min()),
                                                     float(v[ok].mean()), float(v[ok].max())) if ok.any() else
                                                    (None,) * 5))
            got = s and (s["samples"], s["unit"] or None, s["top"], s["base"], s["min"], s["mean"], s["max"])
            if not got or got[:2] != want[:2] or not all(
                    (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= 1e-6 * max(1, abs(b)))
                    for a, b in zip(got[2:], want[2:])):
                bad.append(f"{w} {c.mnemonic}: {got} vs {want}")
    check(f"{name}: read back: log_stats (unit, samples, depth range, min/mean/max) match lasio for every curve",
          not bad, "; ".join(bad[:3]) + (f" (+{len(bad) - 3} more)" if len(bad) > 3 else ""))

    w = "31/2-9"
    las = lasio.read(str(las_file(RAW, w)))
    d = las.df()
    win = d[(d.index >= 1540) & (d.index <= 1560)]
    got = call(cfg, "geo", "log_samples", name=name, well=w, curves=["GR", "RHOB"], top=1540, base=1560)
    rows = got.get("samples") or got.get("rows") or []
    ok = len(rows) == len(win) and all(abs(r["GR"] - g) < 1e-6 and abs(r["RHOB"] - b) < 1e-6
                                       for r, g, b in zip(rows, win["GR"], win["RHOB"]))
    check(f"{name}: read back: log_samples for {w} (GR, RHOB, 1540-1560 m) match lasio", ok,
          f"{len(rows)} vs {len(win)} samples")

    want = sodir_tops()
    back = call(cfg, "geo", "study_data_rows", name=name, dataset="tops", limit=2000)["rows"]
    back = [r for r in back if r["well_name"] in WELLS]
    tops_msg = [i["message"] for i in m["issues"] if i["modeler"] == "geo" and ("tops" in i["message"].lower()
                                                                               or "elevation" in i["message"])]
    uniq = len(want.drop_duplicates(["well_name", "surface"]))      # a formation picked twice: one row kept, said
    check(f"{name}: stored: Sodir's tops workbook read as tops ({uniq} rows for the six wells, one per well and "
          "surface; Z read as an elevation, and said)", len(back) == uniq and any("elevation" in x for x in tops_msg),
          f"{len(back)} stored; " + "; ".join(tops_msg)[:150])
    if back:
        pairs = {(r["well_name"], r["surface"]): round(r["tvd"], 2) for r in back}
        check(f"{name}: read back: the tops' TVD as in the workbook (TVDSS, positive down: -Z)",
              all(pairs.get((r.well_name, r.surface)) == round(r.tvd, 2)       # picked twice: the last is kept
                  for r in want.drop_duplicates(["well_name", "surface"], keep="last").itertuples()),
              f"e.g. {next(iter(pairs.items()))}")

    # the workbook holds all 118 FORCE wells; the grid covers Troll West: picks outside its area can't shape the
    # surfaces, and the engineer should hear which wells they are
    a = SPEC["areal"]
    import pandas as pd
    t = pd.read_excel(TOPS)
    out = t[(t["X"] < a["x0"]) | (t["X"] > a["x0"] + a["dx"] * a["nx"]) | (t["Y"] < a["y0"])
            | (t["Y"] > a["y0"] + a["dy"] * a["ny"])]["Well identifier"].nunique()
    said = [i["message"] for i in m["issues"] if i["modeler"] == "geo" and "outside" in i["message"]
            and "grid" in i["message"]]
    check(f"{name}: gaps: tops outside the grid's area ({out} wells) are reported, not used for the surfaces", said,
          said[0][:150] if said else "nothing said")
    req = [i for i in m["issues"] if i["modeler"] == "geo" and i["severity"] == "required"]
    nophi = [w for w in WELLS if any(w in i["message"] and "porosity" in i["message"] for i in req)]
    check(f"{name}: gaps: no porosity log is a required gap for each of the six wells", nophi == WELLS,
          f"{nophi}")
    check(f"{name}: geo is not ready", not m["ready"]["geo"])


def interpreted(cfg, con) -> None:
    name = "GEO_INTERPRETED"
    print(f"\n== {name}: interpreted by hand (PHIE, VSH, PERM, surveys), with Sodir's whole tops workbook")
    files = {f"logs/{las_file(INTERPRETED, w).name}": las_file(INTERPRETED, w) for w in WELLS}
    files |= {"surveys.csv": INTERPRETED / "surveys.csv", TOPS.name: TOPS, "geo.json": json.dumps(SPEC, indent=2)}
    m = load(cfg, name, files)
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]
    # a formation picked twice in a well (Heather above and below Fensfjord, Amundsen in 31/2-8): one row is kept per
    # well and surface, and the data manager says so
    t = sodir_tops()
    n = con.execute(f"SELECT COUNT(*) FROM data_tops WHERE study_id = ? AND well_name IN ({','.join('?' * len(WELLS))})",
                    (sid, *WELLS)).fetchone()[0]
    dup = len(t) - len(t.drop_duplicates(["well_name", "surface"]))
    said = any("duplicate" in i["message"] for i in m["issues"] if i["modeler"] == "geo")
    check(f"{name}: stored: the tops, one per well and surface ({len(t)} rows, {dup} picked twice, and said so)",
          n == len(t) - dup and said, f"{n} stored")
    sv = con.execute("SELECT COUNT(DISTINCT well_name) FROM data_surveys WHERE study_id = ?", (sid,)).fetchone()[0]
    check(f"{name}: stored: a survey for each well", sv == len(WELLS), f"{sv} wells")
    req = [i["message"] for i in m["issues"] if i["modeler"] == "geo" and i["severity"] in ("required", "decision")]
    check(f"{name}: geo is ready", m["ready"]["geo"] and not req, "; ".join(req)[:200])
    warn = [i["message"] for i in m["issues"] if i["modeler"] == "geo" and i["severity"] == "warning"]
    if warn:
        print("     warnings: " + "; ".join(warn)[:400])

    from arsnt.cli import _study_build
    from arsnt.data import store
    try:
        r = _study_build(cfg, con, "geo", name)
    except Exception as e:                      # noqa: BLE001  a refusal or crash is a FAIL
        r = {"ok": False, "message": f"{type(e).__name__}: {e}"}
    if not check(f"{name}: geo model built", r.get("ok"),
                 (r.get("spoken_summary") or r.get("message") or r.get("status") or "")[:200]):
        return
    named = [a for a in r.get("assumptions", []) if a.startswith("tops outside the grid's area")]
    check(f"{name}: consumed: the tops outside the grid are left out, and the build says so", named,
          named[0][:160] if named else "nothing said")
    lg = store.logs(con, name)
    w = "31/2-21 S"
    one = lg[lg["well_name"] == w]
    sv = store.survey_xyz(con, name)
    s = sv[sv["well_name"] == w]
    check(f"{name}: consumed: logs in MD placed in TVD with the survey ({w}, deviated)",
          len(one) and abs(one["tvd"].max() - s["tvd"].max()) < 30 and one["tvd"].max() < 3100,
          f"log TVD {one['tvd'].min():.0f}-{one['tvd'].max():.0f} m, survey to {s['tvd'].max():.0f} m")
    summary = Path(r.get("qc_notebook", "")).with_name("qc_summary.json")
    f = json.loads(summary.read_text())["findings"] if summary.is_file() else []
    print(f"     QC: {r.get('qc_overall')} {r.get('qc_findings')}")
    for x in f:
        if x["status"] in ("fail", "warn"):
            print(f"       {x['status']}: {x['area']}: {x['check']}: {x['detail'][:160]}")
    tops_ok = [x for x in f if x["check"].startswith("Surfaces honour")]
    check(f"{name}: QC: the surfaces honour the tops (at each pick, #110)",
          tops_ok and all(x["status"] in ("pass", "warn") for x in tops_ok),   # warn: within the reviewer's tolerance
          "; ".join(f"{x['check']}: {x['status']}" for x in tops_ok)[:200])
    # geo.json gives no contacts (none are under test here): with no OWC there is no hydrocarbon pore volume, and the
    # build says so rather than calling the whole pore volume hydrocarbon (#111)
    said = [a for a in r.get("assumptions", []) if a.startswith("no OWC")]
    check(f"{name}: no contacts given: no HCPV, the pore volume reported, and said (#111)",
          said and all(z["hcpv_rm3"] is None for z in r.get("zones", [])) and "no OWC" in r.get("spoken_summary", ""),
          said[0][:150] if said else r.get("spoken_summary", "")[-120:])
    up = [x for x in f if "upscaled logs" in x["check"]]
    check(f"{name}: QC: the model honours the upscaled logs at the wells",
          up and all(x["status"] in ("pass", "warn") for x in up),   # warn: within the reviewer's tolerance
          "; ".join(f"{x['check']}: {x['status']}" for x in up)[:200])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / f"geo-inputs-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    for p in [TOPS, *(las_file(RAW, w) for w in WELLS), INTERPRETED / "surveys.csv"]:
        if not p.is_file():
            sys.exit(f"{p} is missing (arsnt samples fetch force-2020 --derive)")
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
    as_delivered(cfg, con)
    interpreted(cfg, con)
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; workspace {ws}")
    if failed:
        print("FAIL geo inputs:\n  " + "\n  ".join(failed))
        return 1
    if not a.keep:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS geo inputs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
