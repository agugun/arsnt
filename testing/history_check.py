#!/usr/bin/env python3
"""Production history on real data: a generic monthly rate table, through to the well history (#61;
testing/data-management.md).

Real data: Norne's per-well history (OPM's opm-tests, ODbL), as a plain monthly table
(arsnt samples fetch opm-tests norne-history --derive): 36 wells, 1997-2006, Wellbore, Month, Oil (Sm3), Water (Sm3),
Gas (Sm3), Water injected (Sm3), Gas injected (Sm3), Days on, and a wells table (Well, Type, Phase, Group, I, J).
Volumes are the Eclipse run's history (WOPTH, WWPTH, WGPTH) and injection (WWIT, WGIT); totals.csv holds each well's.

  stored:    data_production, one row per well and month, with data_sources and the original in data/tables/
  read back: totals per well and phase from study_data_rows match the run's
  consumed:  the well modeler's history (monthly rates x days) gives the same totals, per well and phase; a WAG injector
             keeps both its water and its gas
  combined:  "production vs well types" holds on this data, and a producer with injection is reported

  testing/history_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS history" or exits 1.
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
ROOT = Path(os.environ.get("NORNE_HISTORY") or samples.env()["NORNE_HISTORY"])
TABLE, WELLS, TOTALS = "Norne monthly production.csv", "wells.csv", "totals.csv"
PHASES = {"oil": "Oil (Sm3)", "water": "Water (Sm3)", "gas": "Gas (Sm3)", "water_inj": "Water injected (Sm3)",
          "gas_inj": "Gas injected (Sm3)"}

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def call(cfg, profile, tool, **kw):
    from arsnt.servers.data_server import DataService, wrap
    return wrap(DataService(profile, cfg), tool)(**kw)


def load(cfg, name, files: dict) -> dict:
    folder = Path(call(cfg, "deck", "init_study", name=name, requirement="#61: production history on real data")
                  ["study"]["folder"])
    for dst, src in files.items():
        p = folder / "inbox" / dst
        if isinstance(src, Path):
            shutil.copy(src, p)
        else:
            src.to_csv(p, index=False)
    call(cfg, "data", "start_task", name=name)
    return call(cfg, "data", "load_study_data", name=name)


def worst(got, want) -> tuple[float, str]:
    """Largest relative difference over wells and phases, and where."""
    out = (0.0, "")
    for w in want.index:
        for k, col in PHASES.items():
            a, b = float(got.get((w, k), 0.0)), float(want.loc[w, col])
            d = abs(a - b) / max(abs(b), 1.0)
            if d > out[0]:
                out = (d, f"{w} {k}: {a:,.0f} vs {b:,.0f}")
    return out


def run(cfg, con) -> None:
    import pandas as pd
    from arsnt.data import store
    from arsnt.well.ingest import read_inputs
    name = "HIST_NORNE"
    print(f"\n== {name}: Norne's monthly production and injection per well, as a plain table")
    hist, totals = pd.read_csv(ROOT / TABLE), pd.read_csv(ROOT / TOTALS).set_index("Wellbore")
    m = load(cfg, name, {TABLE: ROOT / TABLE, WELLS: ROOT / WELLS})
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]
    issues = [f"{i['severity']}: {i['message']}" for i in m["issues"] if i["modeler"] == "well"]
    print("     well issues: " + " | ".join(issues)[:700])

    n = con.execute("SELECT COUNT(*) FROM data_production WHERE study_id = ?", (sid,)).fetchone()[0]
    check(f"{name}: stored: data_production, one row per well and month ({len(hist)})", n == len(hist), f"{n} stored")
    filed = {r[0] for r in con.execute("SELECT original FROM data_files WHERE study_id = ? AND path LIKE '%/data/tables/%'",
                                       (sid,))}
    check(f"{name}: stored: the original in data/tables/", TABLE in filed, str(sorted(filed)))

    rows = pd.DataFrame(call(cfg, "well", "study_data_rows", name=name, dataset="history", limit=2000)["rows"])
    if len(rows):
        s = rows.groupby("well_name")[[k for k in PHASES if k in rows]].sum()
        got = {(w, k): s.loc[w, k] for w in s.index for k in s.columns}
        d, where = worst(got, totals)
        check(f"{name}: read back: totals per well and phase match the run's (study_data_rows history)", d < 1e-6,
              f"largest difference {d:.1%}: {where}" if where else "")
    else:
        check(f"{name}: read back: totals per well and phase match the run's (study_data_rows history)", False, "no rows")

    r = read_inputs(store.well_inputs(con, name))
    ev = pd.DataFrame([e for e in r["well_events"] if e.get("mode") == "HISTORY"])
    if len(ev):
        # each event holds until the well's next one, within its month (a WAG month is two events, #124)
        d = pd.to_datetime(ev["event_date"])
        month_end = d.dt.to_period("M").dt.end_time.dt.normalize() + pd.Timedelta(days=1)
        nxt = d.groupby(ev["well_name"]).shift(-1).fillna(month_end)
        days = (pd.concat([nxt, month_end], axis=1).min(axis=1) - d).dt.days
        vol = {}
        for k, col in (("oil", "oil_rate"), ("water", "water_rate"), ("gas", "gas_rate")):
            if col in ev:
                for w, v in (ev[col].fillna(0) * days).groupby(ev["well_name"]).sum().items():
                    vol[(w, k)] = v
        wells = pd.read_csv(ROOT / WELLS).set_index("Well")
        if "inj_rate" in ev:
            ph = ev["inj_phase"] if "inj_phase" in ev else pd.Series(index=ev.index, dtype=object)
            ph = ph.fillna(ev["well_name"].map(wells["Phase"]))
            for (w, f), v in (ev["inj_rate"].fillna(0) * days).groupby([ev["well_name"], ph]).sum().items():
                vol[(w, "water_inj" if f == "WATER" else "gas_inj")] = v
        d, where = worst(vol, totals)
        check(f"{name}: consumed: the well history (monthly rates x days) gives the run's totals per well and phase",
              d < 0.01, f"largest difference {d:.1%}: {where}")
        wag = totals[(totals["Water injected (Sm3)"] > 0) & (totals["Gas injected (Sm3)"] > 0)].index
        kept = [w for w in wag if vol.get((w, "gas_inj"), 0) > 0 and vol.get((w, "water_inj"), 0) > 0]
        check(f"{name}: consumed: the WAG injectors ({', '.join(wag)}) keep both water and gas", list(kept) == list(wag),
              f"both kept for {kept or 'none'}")
    else:
        check(f"{name}: consumed: the well history gives the run's totals", False, "no history events")
    pw = [i for i in m["issues"] if "inject" in i["message"].lower() and "produc" in i["message"].lower()]
    check(f"{name}: combined: production vs well types holds (nothing reported)", not pw,
          "; ".join(i["message"] for i in pw)[:160])

    bad = "HIST_BROKEN"
    print(f"\n== {bad}: the same, with a producer (B-1H) given water injection")
    h2 = hist.copy()
    wcol = h2.columns[0]
    icol = next(c for c in h2.columns if "water" in c.lower() and "inj" in c.lower())
    i = h2.index[h2[wcol] == "B-1H"][0]
    h2.loc[i, icol] = 1000.0
    m2 = load(cfg, bad, {TABLE: h2, WELLS: ROOT / WELLS})
    said = [i["message"] for i in m2["issues"] if "B-1H" in i["message"]]
    check(f"{bad}: combined: a producer with injection is reported", any("inject" in x.lower() for x in said),
          "; ".join(said)[:160])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / f"history-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    for f in (TABLE, WELLS, TOTALS):
        if not (ROOT / f).is_file():
            sys.exit(f"{ROOT / f} is missing (arsnt samples fetch opm-tests norne-history --derive)")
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
        print("FAIL history:\n  " + "\n  ".join(failed))
        return 1
    if not a.keep:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS history")
    return 0


if __name__ == "__main__":
    sys.exit(main())
