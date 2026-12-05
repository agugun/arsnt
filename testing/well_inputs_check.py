#!/usr/bin/env python3
"""Well inputs on real data: wellheads and deviation surveys (#60; testing/data-management.md).

Real data: Troll West, the six exploration wells of #59 (block 31/2) from the FORCE 2020 LAS files (Zenodo
10.5281/zenodo.4351156; NLOD 2.0). There is no open, non-Volve source with real perforations and controls (#60's
comment): these wells were never produced, so the scenario checks that their absence is reported, and real
perforations and controls are Volve's, in 0.6.0. The tables (arsnt samples fetch force-2020 --derive)
are derived from the LAS position curves:
  wells.csv           Wellbore, Purpose (EXPLORATION), Easting, Northing, KB (m): no phase, as a wellhead list comes
  surveys_xyz.csv     31/2-1, -7, -9: MD, Easting, Northing, TVDSS
  surveys_incazi.csv  31/2-8, -10, -21 S: MD, Inclination, Azimuth (from the same positions)
  trajectory.csv      the real x, y, TVDSS every 25 m, which minimum curvature should give back

  stored:    data_wells and data_surveys, with data_sources and the originals in data/tables/
  read back: study_data_rows gives the wells and surveys as in the files
  consumed:  each well's trajectory (x, y, TVDSS) as the well and geo modelers take it (store.survey_xyz): as given
             for x/y/TVDSS surveys, and within 1 m of the real one for inc/azi surveys
  gaps:      no perforations and no controls are reported; well not ready

  testing/well_inputs_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS well inputs" or exits 1.
"""
from __future__ import annotations

import argparse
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
ROOT = Path(os.environ.get("TROLL_WELLS") or samples.env()["TROLL_WELLS"])
FILES = ["wells.csv", "surveys_xyz.csv", "surveys_incazi.csv"]

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def call(cfg, profile, tool, **kw):
    from arsnt.servers.data_server import DataService, wrap
    return wrap(DataService(profile, cfg), tool)(**kw)


def run(cfg, con) -> None:
    import numpy as np
    import pandas as pd
    from arsnt.data import store
    name = "WELL_TROLL"
    print(f"\n== {name}: Troll West's six wells, wellheads and surveys (x/y/TVDSS and inc/azi)")
    folder = Path(call(cfg, "deck", "init_study", name=name, requirement="#60: well inputs on real data")
                  ["study"]["folder"])
    for f in FILES:
        shutil.copy(ROOT / f, folder / "inbox" / f)
    call(cfg, "data", "start_task", name=name)
    m = call(cfg, "data", "load_study_data", name=name)
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]
    wells = pd.read_csv(ROOT / "wells.csv")
    xyz, ia = pd.read_csv(ROOT / "surveys_xyz.csv"), pd.read_csv(ROOT / "surveys_incazi.csv")
    traj = pd.read_csv(ROOT / "trajectory.csv")
    issues = [f"{i['severity']}: {i['message']}" for i in m["issues"] if i["modeler"] == "well"]
    print("     well issues: " + " | ".join(issues)[:600])

    n = con.execute("SELECT COUNT(*) FROM data_wells WHERE study_id = ?", (sid,)).fetchone()[0]
    check(f"{name}: stored: data_wells, the six wellheads (no phase, as a wellhead list comes)", n == len(wells),
          f"{n} stored")
    n = con.execute("SELECT COUNT(*) FROM data_surveys WHERE study_id = ?", (sid,)).fetchone()[0]
    check(f"{name}: stored: data_surveys, both forms ({len(xyz)} x/y/TVDSS + {len(ia)} inc/azi stations)",
          n == len(xyz) + len(ia), f"{n} stored")
    filed = {r[0] for r in con.execute("SELECT original FROM data_files WHERE study_id = ? AND path LIKE '%/data/tables/%'",
                                       (sid,))}
    check(f"{name}: stored: the originals in data/tables/", set(FILES) <= filed, str(sorted(filed)))

    back = pd.DataFrame(call(cfg, "well", "study_data_rows", name=name, dataset="wells")["rows"])
    ok = len(back) == len(wells) and all(
        np.isclose(back.set_index("well_name").loc[r.Wellbore, ["x", "y"]].astype(float), [r.Easting, r.Northing]).all()
        for r in wells.itertuples()) if len(back) else False
    check(f"{name}: read back: the wells' x, y as in wells.csv", ok, f"{len(back)} rows")
    sv = pd.DataFrame(call(cfg, "well", "study_data_rows", name=name, dataset="surveys", limit=2000)["rows"])
    ok = len(sv) == len(xyz) + len(ia)
    if ok:
        a = sv[sv["inc"].notna()].sort_values(["well_name", "md"])
        b = ia.sort_values(["Wellbore", "MD"])
        ok = np.allclose(a[["md", "inc", "azi"]].to_numpy(float), b[["MD", "Inclination", "Azimuth"]].to_numpy(float))
    check(f"{name}: read back: the surveys as in the files (inc/azi stations exact)", ok, f"{len(sv)} rows")

    t = store.survey_xyz(con, name)
    if t is None or t.empty:
        check(f"{name}: consumed: a trajectory for each well", False, "no trajectories")
    else:
        for form, ws in (("x/y/TVDSS", xyz["Wellbore"].unique()), ("inc/azi", ia["Wellbore"].unique())):
            worst = []
            for w in ws:
                got = t[t["well_name"] == w].sort_values("md")
                want = traj[traj["well"] == w].sort_values("md")
                if got.empty:
                    worst.append((w, float("inf"), float("inf")))
                    continue
                h = np.hypot(np.interp(want["md"], got["md"], got["x"]) - want["x"],
                             np.interp(want["md"], got["md"], got["y"]) - want["y"]).max()
                v = (np.interp(want["md"], got["md"], got["tvd"]) - want["tvd"]).abs().max()
                worst.append((w, round(float(h), 2), round(float(v), 2)))
            check(f"{name}: consumed: {form} trajectories within 1 m of the real ones across (x, y)",
                  all(h <= 1 for _, h, _ in worst), "; ".join(f"{w}: {h} m" for w, h, _ in worst))
            check(f"{name}: consumed: {form} trajectories within 1 m of the real ones in TVDSS",
                  all(v <= 1 for _, _, v in worst), "; ".join(f"{w}: {v} m" for w, _, v in worst))

    req = [i["message"] for i in m["issues"] if i["modeler"] == "well" and i["severity"] == "required"]
    check(f"{name}: gaps: no perforations is a required gap", any("perforation" in x for x in req), "; ".join(req)[:160])
    rec = [i["message"] for i in m["issues"] if i["modeler"] == "well"]
    check(f"{name}: gaps: no controls (nor history) is reported", any("control" in x for x in rec))
    check(f"{name}: well is not ready", not m["ready"]["well"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / f"well-inputs-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    for f in [*FILES, "trajectory.csv"]:
        if not (ROOT / f).is_file():
            sys.exit(f"{ROOT / f} is missing (arsnt samples fetch force-2020 --derive)")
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
        print("FAIL well inputs:\n  " + "\n  ".join(failed))
        return 1
    if not a.keep:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS well inputs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
