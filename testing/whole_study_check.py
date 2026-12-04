#!/usr/bin/env python3
"""A whole study's raw data, loaded together, taken to a deck that OPM Flow runs (#64; testing/data-management.md).

Troll West, block 31/2 (the field of #58-#60), everything in one inbox:
  fluid  Sodir's 31/2-14 PVT report, typed (scripts/type_pvt_31_2_14.py), its C10+ density completed by hand (derived
         from the stock-tank oil's density, 0.911; the report gives none)
  geo    the six FORCE 2020 wells' LAS, interpreted by hand (#59), Sodir's whole tops workbook, their surveys; geo.json
         with 125 m cells over Sognefjord / Fensfjord / Krossfjord, SATNUM by zone, and the contacts: GOC 1547 m, OWC
         1568 m TVDSS (Sodir's wellbore history of 31/2-5), datum at the GOC at the bubble point (157.0 barg)
  res    Sodir's 31/2-5 SCAL, Corey fitted (#58)
  well   the six wellheads (#60) and an engineer's DEVELOPMENT PLAN (scripts/troll_development_plan.py): two horizontal
         oil producers in the oil leg, their surveys, perforations and controls, labelled as a plan, not data

  - loaded together; the combined checks on it (tops vs porosity logs, perforations vs surveys, OWC vs SW logs,
    production vs well types), and a broken case of each in its own study
  - study_data: all four modelers ready; complete_task records the row counts and makes fluid, geo and well ready
  - a modeler's request to data reopens the data task, is resolved, and the modeler is unblocked
  - a file edited in data/ after loading is refused by the modeler's read, verify names it, a reload clears it
  - fluid, geo, res and well built; the deck built; OPM Flow runs it

  testing/whole_study_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS whole study" or exits 1.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
ARSNT = str(REPO / ".venv" / "bin" / "arsnt")
S = Path(os.environ.get("SAMPLES", Path.home() / "subsurface-data-sample"))
FORCE = S / "geo/force-2020"
WELLS = ["31_2-1", "31_2-7", "31_2-8", "31_2-9", "31_2-10", "31_2-21 S"]
GEO = {"surfaces": ["Sognefjord Fm. Top", "Fensfjord Fm. Top", "Krossfjord Fm. Top"], "layers": [10, 10],
       "areal": {"x0": 523000.0, "y0": 6736000.0, "dx": 125.0, "dy": 125.0, "nx": 64, "ny": 200},
       # Sodir's wellbore history of 31/2-5: gas 1536-1579 m, oil to an OWC at 1600 m (RKB; KB 32 m)
       "contacts": {"datum_depth": 1547.0, "datum_pressure": 158.0, "owc_depth": 1568.0, "goc_depth": 1547.0},
       "regions": {"SATNUM": {"by": "zone", "values": {"Sognefjord Fm. Top": 1, "Fensfjord Fm. Top": 2}}}}
NAME = "TROLL_WEST"
WAITING: dict = {}        # the deck whose initial state waits for the engineer

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def arsnt(*args, ok_codes=(0,), input: str | None = None) -> subprocess.CompletedProcess:
    r = subprocess.run([ARSNT, *args], capture_output=True, text=True, input=input)
    if r.returncode not in ok_codes:
        print(f"    arsnt {' '.join(args)} -> exit {r.returncode}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r


def last(r) -> str:
    t = (r.stdout + r.stderr).strip().splitlines()
    return t[-1][:200] if t else ""


def call(cfg, profile, tool, **kw):
    from arsnt.servers.data_server import DataService, wrap
    return wrap(DataService(profile, cfg), tool)(**kw)


def inbox(folder: Path, **change) -> None:
    """The whole study's raw data into <folder>/inbox; change: what a broken case alters."""
    import pandas as pd
    box = folder / "inbox"
    for p in (S / "pvt/sodir-31-2-14/PVT 31-2-14 C10+ SG by hand.xlsx", S / "scal/sodir-31-2-5/SCAL 31-2-5 Corey.xlsx",
              FORCE / "NPD_Lithostratigraphy_member_formations_all_wells.xlsx",
              FORCE / "troll-31-2-interpreted/surveys.csv", FORCE / "troll-31-2-wells/wells.csv"):
        shutil.copy(p, box / p.name)
    (box / "logs").mkdir(exist_ok=True)
    for w in WELLS:
        src = FORCE / ("las/Force_2020_all_wells_train_test_blind_hidden_final" if w in change.get("raw_las", ())
                       else "troll-31-2-interpreted") / f"{w}.las"
        shutil.copy(src, box / "logs" / f"{w}.las")
    plan = FORCE / "troll-plan"
    for f in ("plan_wells.csv", "plan_surveys.csv", "perforations.csv", "controls.csv"):
        df = pd.read_csv(plan / f)
        if f == "perforations.csv" and change.get("perf_beyond_survey"):
            df.loc[0, "MD bottom"] = 9000.0
        df.to_csv(box / f, index=False)
    if change.get("producer_injects"):
        pd.DataFrame([{"Well": "P1", "Date": "2026-01-01", "Oil": 1000.0, "Water injected": 500.0}]).to_csv(
            box / "history.csv", index=False)
    (box / "geo.json").write_text(json.dumps(GEO, indent=2))


def new_study(cfg, name: str, **change) -> dict:
    arsnt("study", "init", name, "--requirement", "#64: Troll West, the whole study", "--start-date", "2026-01-01",
          "--years", "10", "--report", "yearly")
    folder = Path(call(cfg, "data", "study_status", name=name)["study"]["folder"])
    inbox(folder, **change)
    arsnt("study", "task", name, "data", "start")
    return call(cfg, "data", "load_study_data", name=name)


def run(cfg, con) -> None:
    print(f"\n== {NAME}: everything in one inbox")
    t0 = time.time()
    m = new_study(cfg, NAME)
    for i in m["issues"]:
        if i["severity"] in ("required", "decision"):
            print(f"     {i['modeler']} {i['severity']}: {i['message'][:180]}")
    combined = [i for i in m["issues"] if i["severity"] == "warning" and any(
        k in i["message"] for k in ("porosity covers", "outside its survey", "perforated but has no survey", "the OWC",
                                    "reports injection", "reports oil"))]
    for i in combined:
        print(f"     combined: {i['message'][:180]}")
    check(f"{NAME}: combined checks hold: nothing reported for perforations vs surveys or production vs well types",
          not [i for i in combined if "survey" in i["message"] or "reports" in i["message"]])
    check(f"{NAME}: study_data: all four modelers ready", all(m["ready"][k] for k in ("fluid", "geo", "res", "well")),
          str(m["ready"]))

    r = arsnt("study", "task", NAME, "data", "complete")
    st = call(cfg, "data", "study_status", name=NAME)
    tasks = {t["task"]: t for t in st["tasks"]}
    res = tasks["data"].get("result") or {}
    res = json.loads(res) if isinstance(res, str) else res
    loaded = (res or {}).get("loaded") or {}
    check(f"{NAME}: complete_task records the row counts", r.returncode == 0 and all(
        loaded.get(k, 0) > 0 for k in ("pvt", "tops", "logs", "contacts", "scal", "wells", "surveys", "perforations",
                                       "controls")), json.dumps(loaded)[:200])
    check(f"{NAME}: complete_task makes fluid, geo and well ready",
          all(tasks[k]["status"] == "ready" for k in ("fluid", "geo", "well")),
          ", ".join(f"{k} {tasks[k]['status']}" for k in ("fluid", "geo", "well")))

    # a modeler's request to data: the data task reopens, is resolved, the modeler is unblocked
    arsnt("study", "task", NAME, "fluid", "start")
    req = call(cfg, "fluid", "raise_request", name=NAME, to_task="data", kind="missing_data",
               message="31/2-14: is there a formation water salinity for PVTW?")
    st = {t["task"]: t["status"] for t in call(cfg, "data", "study_status", name=NAME)["tasks"]}
    check(f"{NAME}: a request to data blocks fluid and reopens data", st["fluid"] == "blocked"
          and st["data"] in ("ready", "in_progress"), str({k: st[k] for k in ("data", "fluid")}))
    call(cfg, "data", "resolve_request", name=NAME, request_id=req["request_id"],
         resolution="no water analysis for 31/2-14 in the open data: PVTW at 0 ppm, as the fluid modeler says")
    st = {t["task"]: t["status"] for t in call(cfg, "data", "study_status", name=NAME)["tasks"]}
    check(f"{NAME}: resolved: fluid unblocked", st["fluid"] in ("ready", "in_progress"), str({"fluid": st["fluid"]}))
    if st["data"] != "done":
        arsnt("study", "task", NAME, "data", "complete")

    # a file edited in data/ after loading: refused, named by verify, cleared by a reload
    from arsnt.data import store
    las = next(f for f in store.files(con, NAME, category="logs") if f["original"].endswith("31_2-9.las"))
    saved = Path(las["path"]).read_bytes()
    Path(las["path"]).write_bytes(saved.replace(b"31/2-9", b"31/2-9 ", 1))
    out = call(cfg, "geo", "log_samples", name=NAME, well="31/2-9", curves=["PHIE"], step=500)
    refused = "" if out.get("ok") else out.get("message", "")
    check(f"{NAME}: an edited log in data/ is refused by the modeler's read", "changed since it was loaded" in refused,
          refused[:160])
    r = arsnt("data", "verify", NAME, ok_codes=(0, 1, 2))
    check(f"{NAME}: verify names the edited file", r.returncode != 0 and "31_2-9.las" in r.stdout + r.stderr, last(r))
    arsnt("study", "task", NAME, "data", "start", ok_codes=(0, 1, 2))
    r = arsnt("data", "load", NAME, ok_codes=(0, 1, 2))
    r2 = arsnt("data", "verify", NAME, ok_codes=(0, 1, 2))
    check(f"{NAME}: a reload from the inbox clears it", r.returncode == 0 and r2.returncode == 0, last(r2))
    arsnt("study", "task", NAME, "data", "complete", ok_codes=(0, 1, 2))

    # the fluid model: the modeler stops for a decision when Bo or Rs misses tolerance after regression; the engineer
    # weighs it (the C10+ density is derived, C7-C9 generalized) and accepts the miss, which is recorded
    t1 = time.time()
    r = arsnt("study", "build", "fluid", NAME, ok_codes=(0, 1, 2))
    try:
        out = json.loads(r.stdout[r.stdout.index("{"):])
    except ValueError:
        out = {}
    miss = {k: round(v["error"] * 100, 1) for k, v in (out.get("checks") or {}).items() if not v.get("passed")}
    check(f"{NAME}: fluid: a tolerance miss stops for the engineer's decision ({time.time() - t1:.0f} s)",
          out.get("status") == "needs_decision" or out.get("ok"), f"misses (%): {miss}" if miss else last(r))
    for kind in ("fluid", "geo", "res", "well", "deck"):
        t1 = time.time()
        extra = ("--accept-tolerance-miss",) if kind == "fluid" and miss else ()
        r = arsnt("study", "build", kind, NAME, "--complete", *extra, ok_codes=(0, 1, 2))
        check(f"{NAME}: {kind} built ({time.time() - t1:.0f} s)", r.returncode == 0, last(r))
        if r.returncode != 0:
            return
    # the initial state: the deck builder initialises the deck and, with checks to look at, waits for a person
    out = json.loads(r.stdout[r.stdout.index("{"):])
    deck_id = int(out["deck_id"])
    warn = [c["check"] for c in (out.get("init_view") or {}).get("checks", []) if c["status"] != "pass"]
    check(f"{NAME}: the deck initialises and waits for the initial state to be accepted",
          out.get("init_review") == "waiting", (out.get("spoken_summary") or "")[60:230])
    # accepting the initial state is a person's decision: `arsnt review accept-init` needs a terminal, and no agent
    # profile can do it. The script checks that, then stops for the engineer (phase 2: --after-accept).
    r = arsnt("review", "accept-init", str(deck_id), input="accept\n", ok_codes=(0, 1, 2))
    check(f"{NAME}: accept-init refuses without a person at a terminal", r.returncode != 0 and "interactive" in
          (r.stdout + r.stderr), last(r))
    WAITING.update(deck_id=deck_id, warnings=warn)
    print(f"  ({NAME}: {time.time() - t0:.0f} s)")


def broken(cfg) -> None:
    print("\n== broken cases, each in its own study (loaded only)")
    for name, change, words in (
            ("TW_RAW_LOG", {"raw_las": ("31_2-9",)}, ("31/2-9", "porosity")),
            ("TW_PERF", {"perf_beyond_survey": True}, ("P1", "outside its survey")),
            ("TW_INJ", {"producer_injects": True}, ("P1", "reports injection"))):
        m = new_study(cfg, name, **change)
        said = [i["message"] for i in m["issues"] if all(w in i["message"] for w in words)]
        check(f"{name}: reported ({' '.join(words)})", said, said[0][:160] if said else "nothing said")
    print("  OWC vs SW logs: the FORCE logs have no water saturation curve, so that check can't run on this data")


def after_accept(cfg) -> None:
    """Phase 2, once the engineer has accepted the deck's initial state: the deck task completes and Flow runs it."""
    print(f"\n== {NAME}: after the initial state was accepted")
    from arsnt.core import db
    con = db.connect(cfg.database)
    row = con.execute("SELECT r.deck_id, r.decision FROM init_reviews r JOIN decks d ON d.id = r.deck_id "
                      "ORDER BY r.id DESC LIMIT 1").fetchone()
    check(f"{NAME}: the initial state was accepted by a person", row and row[1] == "accepted",
          f"deck {row[0]}: {row[1]}" if row else "no decision recorded")
    if not row or row[1] != "accepted":
        return
    r = arsnt("study", "task", NAME, "deck", "complete", "--result", json.dumps({"deck_id": int(row[0])}),
              ok_codes=(0, 1, 2))
    check(f"{NAME}: the deck task completes", r.returncode == 0, last(r))
    t1 = time.time()
    r = arsnt("study", "run", NAME, "--timeout", "1800", ok_codes=(0, 1, 2))
    check(f"{NAME}: the run starts", r.returncode == 0, last(r))
    run = con.execute("SELECT id FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if r.returncode != 0 or not run:
        return
    arsnt("runs", "watch", str(run[0]), "--interval", "30", ok_codes=(0, 1, 2))      # follows it to the end
    for _ in range(120):                                                             # and the run agent's record
        st = con.execute("SELECT status, smspec_path, returncode FROM runs WHERE id = ?", (run[0],)).fetchone()
        if st[0] in ("done", "failed", "stored"):
            break
        time.sleep(15)
    check(f"{NAME}: OPM Flow runs the deck to its end ({time.time() - t1:.0f} s)", st[0] in ("done", "stored"),
          f"run {run[0]}: {st[0]}, return code {st[2]}")
    if st[0] not in ("done", "stored") or not st[1]:
        return
    import numpy as np
    from opm.io.ecl import ESmry
    sm = ESmry(st[1])
    k = set(sm.keys())
    days = np.asarray(sm["TIME"], dtype=float)          # the summary has rates (WOPR), not cumulatives: integrated
    v = {w: float(np.trapezoid(np.asarray(sm[f"WOPR:{w}"], dtype=float), days)) if f"WOPR:{w}" in k else 0.0
         for w in ("P1", "P2")}
    check(f"{NAME}: both planned producers produce oil", all(x > 0 for x in v.values()),
          ", ".join(f"{w} {x / 1e6:.2f} million Sm3" for w, x in v.items()))
    print(f"     FOPT {float(np.asarray(sm['FOPT'])[-1]) / 1e6:.2f} million Sm3 over 10 years; "
          f"FPR {float(np.asarray(sm['FPR'])[0]):.1f} -> {float(np.asarray(sm['FPR'])[-1]):.1f} bar")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / f"whole-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--after-accept", action="store_true",
                    help="phase 2, in the --ws of phase 1, once you've accepted the deck's initial state")
    a = ap.parse_args()
    ws = a.ws.expanduser()
    toml = ws / "arsnt.toml"
    if a.after_accept:
        if not toml.is_file():
            sys.exit(f"{toml} is missing: give phase 1's --ws")
    elif ws.exists():
        sys.exit(f"{ws} exists: pick a new --ws")
    else:
        subprocess.run([ARSNT, "setup", str(ws)], check=True, capture_output=True)
        toml.write_text(toml.read_text().replace("auto_approve = false", "auto_approve = true"))
    os.environ["ARSNT_CONFIG"] = str(toml)
    from arsnt.core import config, db
    cfg = config.load()
    if a.after_accept:
        after_accept(cfg)
    else:
        run(cfg, db.connect(cfg.database))
        broken(cfg)
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; workspace {ws}")
    if failed:
        print("FAIL whole study:\n  " + "\n  ".join(failed))
        return 1
    if WAITING:
        d = WAITING["deck_id"]
        print(f"\nWAITING for you: the initial state of deck {d} ({'; '.join(WAITING['warnings']) or 'no warnings'}).\n"
              f"  export ARSNT_CONFIG={toml}\n"
              f"  arsnt results open --deck {d} --init      # look at it\n"
              f"  arsnt review accept-init {d}              # accept it (or reject it with a comment)\n"
              f"  testing/whole_study_check.py --ws {ws} --after-accept")
        return 3
    if not a.keep and not a.after_accept:       # phase 2 keeps the workspace: the run is there to look at
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS whole study")
    return 0


if __name__ == "__main__":
    sys.exit(main())
