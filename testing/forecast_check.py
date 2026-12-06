#!/usr/bin/env python3
"""Forecast scenarios on a whole study (#149): the Troll West study of TC-08, run on and with a water injector added.

Works on a copy of TC-08's workspace (phase 2 done: its run stored), so TC-08's own results stay as they are:
  - scenario base: the study's wells run on to 2040; its deck is built and its initial state carried over from the
    study's accepted deck (same fluid, geo and res, same fluids in place)
  - a scenario that adds a well the base already has is refused
  - scenario injw: water injector I1 down-dip, completed by grid cells (15, 60, k 1-2), on RATE 3000 sm3/d (BHP 200
    bar) from 2027; its well version is built and approved (the workspace has auto_approve), its deck carried over
  - both run to 2040; I1 injects; injw produces more oil than base
  - the comparison report is made, and completes the study's forecast task

  testing/forecast_check.py [--from DIR] [--ws DIR] [--keep]

--from: TC-08's workspace after phase 2 (default ~/arsnt-testing/whole-troll). Prints PASS or FAIL per check; ends
with "PASS forecast scenarios" or exits 1.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ARSNT = str(REPO / ".venv" / "bin" / "arsnt")
NAME, END = "TROLL_WEST", "2040-01-01"

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def arsnt(*args) -> tuple[int, dict]:
    r = subprocess.run([ARSNT, *args, "--json"], capture_output=True, text=True)
    try:
        out = json.loads(r.stdout)
    except ValueError:
        out = {"spoken_summary": (r.stdout + r.stderr)[-1500:]}
    return r.returncode, out


def copy_workspace(src: Path, ws: Path) -> Path:
    """TC-08's workspace into ws, with the config's paths and the studies' folders pointing at the copy."""
    toml = src / "arsnt.toml"
    if not toml.is_file():
        sys.exit(f"{toml} is missing: give TC-08's workspace (--from), after its phase 2")
    shutil.copytree(src, ws, symlinks=True)
    t = ws / "arsnt.toml"
    t.write_text(t.read_text().replace(str(src), str(ws)))
    os.environ["ARSNT_CONFIG"] = str(t)
    from arsnt.core import config
    con = sqlite3.connect(config.load().database)
    con.execute("UPDATE studies SET folder = replace(folder, ?, ?)", (str(src), str(ws)))
    con.commit()
    con.close()
    return t


def injector_tables(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "wells.csv").write_text("Well,Type,Phase,I,J\nI1,INJECTOR,WATER,15,60\n")
    (folder / "perforations.csv").write_text("Well,Date,I,J,K1,K2\nI1,2027-01-01,15,60,1,2\n")
    (folder / "controls.csv").write_text("Well,Date,Control,Rate,BHP\nI1,2027-01-01,RATE,3000,200\n")
    return folder


def last_value(con, run_id: int, vector: str) -> float | None:
    r = con.execute("SELECT value FROM results WHERE run_id = ? AND vector = ? ORDER BY time_days DESC LIMIT 1",
                    (run_id, vector)).fetchone()
    return r[0] if r else None


def run(ws: Path) -> None:
    from arsnt.core import config, db
    from arsnt.forecast import scenarios
    cfg = config.load()
    con = db.connect(cfg.database)
    if not check("TC-08's study has a finished run", con.execute(
            "SELECT 1 FROM runs r JOIN decks d ON d.id = r.deck_id WHERE d.name = ? AND r.status = 'stored'",
            (NAME,)).fetchone(), NAME):
        return

    code, r = arsnt("scenario", "create", NAME, "base", "--end", END, "--description", "the study's wells, run on")
    say = r.get("spoken_summary", "")
    check("base: created, its deck built, its initial state carried over",
          code == 0 and r.get("status") == "ready" and "carried over" in say, say[:300])

    bad = injector_tables(ws / "scenario-bad")
    (bad / "wells.csv").write_text("Well,Type,Phase,I,J\nP1,PRODUCER,OIL,15,60\n")
    (bad / "perforations.csv").write_text("Well,Date,I,J,K1,K2\nP1,2027-01-01,15,60,1,2\n")
    (bad / "controls.csv").write_text("Well,Date,Control,Rate,BHP\nP1,2027-01-01,ORAT,500,100\n")
    code, r = arsnt("scenario", "create", NAME, "bad", "--end", END, "--data", str(bad))
    check("a scenario adding a well the base has is refused", code != 0 and "P1" in r.get("message", ""),
          r.get("message", r.get("spoken_summary", ""))[:200])

    code, r = arsnt("scenario", "create", NAME, "injw", "--end", END, "--data", str(injector_tables(ws / "injector")),
                    "--description", "P1 and P2 with water injector I1 down-dip from 2027")
    say = r.get("spoken_summary", "")
    check("injw: its well version approved, its deck built and carried over",
          code == 0 and r.get("status") == "ready" and "new wells I1" in say and "carried over" in say, say[:300])

    runs = {}
    for name in ("base", "injw"):
        code, r = arsnt("scenario", "run", NAME, name, "--timeout", "3600")
        runs[name] = r.get("run_id")
        check(f"{name}: runs, its results stored", code == 0 and "results are stored" in r.get("spoken_summary", ""),
              r.get("spoken_summary", "")[:200])
    if not all(runs.values()):
        return
    end = {n: con.execute("SELECT MAX(time_days) FROM results WHERE run_id = ? AND vector = 'FOPT'",
                          (rid,)).fetchone()[0] for n, rid in runs.items()}
    start = json.loads(con.execute("SELECT spec_json FROM decks d JOIN runs r ON r.deck_id = d.id WHERE r.id = ?",
                                   (runs["base"],)).fetchone()[0])["start_date"]
    reach = {n: (time.mktime(time.strptime(start[:10], "%Y-%m-%d")) + d * 86400) for n, d in end.items()}
    goal = time.mktime(time.strptime(END, "%Y-%m-%d")) - 86400
    check("both reach the end date", all(v >= goal for v in reach.values()),
          ", ".join(f"{n} {time.strftime('%Y-%m-%d', time.localtime(v))}" for n, v in reach.items()))
    wit = last_value(con, runs["injw"], "FWIT") or 0
    check("injw: I1 injects water", wit > 1e6, f"FWIT {wit:,.0f} sm3")
    oil = {n: last_value(con, rid, "FOPT") or 0 for n, rid in runs.items()}
    check("injw produces more oil than base", oil["injw"] > oil["base"],
          f"FOPT base {oil['base']:,.0f}, injw {oil['injw']:,.0f} sm3 ({oil['injw'] / max(oil['base'], 1) - 1:+.0%})")

    code, r = arsnt("scenario", "compare", NAME, "base", "injw")
    rep = Path(r.get("report") or "")
    check("the comparison report is made", code == 0 and rep.is_file(),
          f"{rep.name}, {rep.stat().st_size / 1e6:.1f} MB" if rep.is_file() else r.get("spoken_summary", "")[:200])
    con = db.connect(cfg.database)
    try:
        done = scenarios.require_compared(con, NAME)
        check("the study's forecast task can complete", True, f"scenarios {done['scenarios']}")
    except Exception as e:   # noqa: BLE001
        check("the study's forecast task can complete", False, str(e))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="src", type=Path, default=Path.home() / "arsnt-testing" / "whole-troll")
    ap.add_argument("--ws", type=Path,
                    default=Path.home() / "arsnt-testing" / f"forecast-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    src, ws = a.src.expanduser().resolve(), a.ws.expanduser().resolve()
    if ws.exists():
        sys.exit(f"{ws} exists: pick a new --ws")
    copy_workspace(src, ws)
    run(ws)
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; workspace {ws}")
    if failed:
        print("FAIL forecast scenarios:\n  " + "\n  ".join(failed))
        return 1
    if not a.keep:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS forecast scenarios")
    return 0


if __name__ == "__main__":
    sys.exit(main())
