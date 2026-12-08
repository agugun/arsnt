#!/usr/bin/env python3
"""Forecast scenarios on a whole study (#149, #267): the Norne sample study after its run, run on to 2015 and with
an infill producer added.

Works on a copy of a workspace whose Norne study has run (`arsnt study init NORNE --sample norne` taken to its run, as
the User Guide's guided study does), so the study's own results stay as they are:
  - scenario base: the 36 wells run on under their last controls to 2015; its deck is built and its initial state
    carried over from the study's accepted deck (same fluid, geo and res, same fluids in place)
  - a scenario that adds a well the base already has is refused
  - scenario infill: producer D-5H, an ENGINEER's choice (not data): completed by grid cells (29, 22, k 10-14), on
    ORAT 1500 sm3/d (BHP 150 bar) from 2007 (where infill pays isn't this check's question: the comparison says); its well version
    is built and approved (the workspace has auto_approve), its deck carried over
  - both run to 2015; D-5H produces oil; the field's oil of each reported (whether the infill pays is the
    comparison's question, not a pass mark)
  - the comparison report is made, and completes the study's forecast task

  testing/forecast_check.py --from DIR [--study NORNE] [--ws DIR] [--keep]

--from: the workspace with the study's run stored (its arsnt.toml). Prints PASS or FAIL per check; ends with "PASS
forecast scenarios" or exits 1.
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
NAME, END = "NORNE", "2015-01-01"
INFILL = "D-5H"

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
    """The study's workspace into ws, with the config's paths and the studies' folders pointing at the copy."""
    toml = src / "arsnt.toml"
    if not toml.is_file():
        sys.exit(f"{toml} is missing: give the workspace whose {NAME} study has run (--from)")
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


def infill_tables(folder: Path, well: str = INFILL) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "wells.csv").write_text(f"Well,Type,Phase,Group,I,J\n{well},PRODUCER,OIL,MANI-D1,29,22\n")
    (folder / "perforations.csv").write_text(f"Well,Date,I,J,K1,K2\n{well},2007-01-01,29,22,10,14\n")
    (folder / "controls.csv").write_text(f"Well,Date,Control,Rate,BHP\n{well},2007-01-01,ORAT,1500,150\n")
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
    if not check(f"{NAME} has a finished run", con.execute(
            "SELECT 1 FROM runs r JOIN decks d ON d.id = r.deck_id WHERE d.name = ? AND r.status = 'stored'",
            (NAME,)).fetchone(), NAME):
        return

    code, r = arsnt("scenario", "create", NAME, "base", "--end", END, "--description",
                    "the wells on their last controls")
    say = r.get("spoken_summary", "")
    check("base: created, its deck built, its initial state carried over",
          code == 0 and r.get("status") == "ready" and "carried over" in say, say[:300])

    bad = infill_tables(ws / "scenario-bad", "B-2H")          # B-2H: one of Norne's own producers
    code, r = arsnt("scenario", "create", NAME, "bad", "--end", END, "--data", str(bad))
    check("a scenario adding a well the base has is refused", code != 0 and "B-2H" in r.get("message", ""),
          r.get("message", r.get("spoken_summary", ""))[:200])

    code, r = arsnt("scenario", "create", NAME, "infill", "--end", END, "--data", str(infill_tables(ws / "infill")),
                    "--description", f"infill producer {INFILL} from 2007 in the unswept Ile/Tofte strip at (29, 22)")
    say = r.get("spoken_summary", "")
    check("infill: its well version approved, its deck built and carried over",
          code == 0 and r.get("status") == "ready" and f"new wells {INFILL}" in say and "carried over" in say,
          say[:300])

    runs = {}
    for name in ("base", "infill"):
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
    wopt = last_value(con, runs["infill"], f"WOPT:{INFILL}") or 0
    check(f"infill: {INFILL} produces oil", wopt > 0, f"WOPT {wopt:,.0f} sm3")
    oil = {n: last_value(con, rid, "FOPT") or 0 for n, rid in runs.items()}
    # reported, not a pass mark: whether the infill pays is what the comparison is for (an infill in watered-out rock
    # takes pressure from its neighbours, and the field makes less)
    print(f"  NOTE  field oil by {END}: base {oil['base']:,.0f}, infill {oil['infill']:,.0f} sm3 "
          f"({oil['infill'] / max(oil['base'], 1) - 1:+.1%})", flush=True)

    code, r = arsnt("scenario", "compare", NAME, "base", "infill")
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
    global NAME
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="src", type=Path, required=True)
    ap.add_argument("--study", default=NAME)
    ap.add_argument("--ws", type=Path,
                    default=Path.home() / "arsnt-testing" / f"forecast-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    NAME = a.study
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
