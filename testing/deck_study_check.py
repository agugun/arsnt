#!/usr/bin/env python3
"""Study input from a deck and from another study, on real decks (#63; testing/data-management.md).

For each deck (SPE9, Norne, and Volve when its files are there):
  1. from-deck: check, load, verify. Stored: the tables in data_deck_rows, the grid and arrays filed in
     data/deck/load-NNN/ with their sha256 (a new folder for each load), the deck's spec. Read back: study_data's deck
     dataset and the study's period equal the check-only report. Consumed: fluid, geo, res and well rebuilt from it,
     the deck built, `study compare --deck-only` reproduces the source deck.
  2. from-study, into a new study: the same three checks, and the new study's deck is the source deck again.
  3. from-study stops when a source file changed after loading, and names it.

The compare passes when every difference left is a drop the import reported: items OPM Flow refuses (EQLOPTS QUIESC,
PRIORITY, ...), named with the check (#182). A deck whose initial state has warnings (Volve) waits for a person: the
script stops, says what to look at and accept, and `--after-accept` in the same --ws completes the deck tasks and
runs the compare checks.

  testing/deck_study_check.py [--ws DIR] [--decks spe9,norne,volve] [--keep]      (VOLVE_DECK=.../VOLVE_2016.DATA)
  testing/deck_study_check.py --ws DIR --decks volve --after-accept

The workspace (default a new folder under ~/arsnt-testing) gets auto_approve = true. Prints PASS or FAIL per check,
ends with "PASS deck and study input" or exits 1.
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

from arsnt import samples   # where the sample data is (arsnt samples where); the env variables override

REPO = Path(__file__).resolve().parent.parent
ARSNT = str(REPO / ".venv" / "bin" / "arsnt")
OPM_TESTS = Path(os.environ.get("OPM_TESTS_DIR") or samples.env()["OPM_TESTS_DIR"])
# Volve: Equinor's open field data (Volve data village, Equinor Open Data Licence), the reservoir model's
# VOLVE_2016.DATA and the 32 files it includes (about 190 MB of the model folder's 1.7 GB; the rest is run output).
VOLVE = Path(os.environ.get("VOLVE_DECK") or samples.env()["VOLVE_DECK"])
DECKS = {"spe9": OPM_TESTS / "spe9" / "SPE9.DATA", "norne": OPM_TESTS / "norne" / "NORNE_ATW2013.DATA",
         "volve": VOLVE}
KINDS = ("fluid", "geo", "res", "well")

results: list[tuple[str, bool, str]] = []
WAITING: list[tuple[str, int]] = []      # (study, deck id): decks whose initial state waits for a person
DROPPED = "dropped as OPM Flow doesn't support them: "


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def arsnt(*args, ok_codes=(0,)) -> subprocess.CompletedProcess:
    r = subprocess.run([ARSNT, *args], capture_output=True, text=True)
    if r.returncode not in ok_codes:
        print(f"    arsnt {' '.join(args)} -> exit {r.returncode}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r


def json_out(r: subprocess.CompletedProcess) -> dict:
    """The JSON a command printed. Before #91, `data from-deck --json` printed its text summary first: skipped."""
    t = r.stdout
    i = t.find("\n{") + 1 if not t.lstrip().startswith("{") else t.index("{")
    return json.loads(t[i:])


def deck_dataset(name: str) -> dict:
    from arsnt.core import config
    from arsnt.servers.data_server import DataService
    return DataService("data", config.load()).study_data(name)["datasets"].get("deck") or {}


def study_spec(con, name: str) -> dict:
    row = con.execute("SELECT folder FROM studies WHERE name = ?", (name,)).fetchone()
    return json.loads((Path(row[0]) / "study.json").read_text())


def stored(con, name: str, report: dict) -> None:
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]
    rows = {f"{k}.{t}": n for k, t, n in con.execute(
        "SELECT kind, tbl, count(*) FROM data_deck_rows WHERE study_id = ? GROUP BY kind, tbl", (sid,))}
    check(f"{name}: stored tables are the report's", rows == report["tables"],
          f"{sum(rows.values())} rows in {len(rows)} tables")
    deck = con.execute("SELECT folder, spec_json, grid_json FROM data_deck WHERE study_id = ?", (sid,)).fetchone()
    check(f"{name}: the deck's spec and grid are stored", deck is not None and json.loads(deck[1] or "null")
          and json.loads(deck[2] or "{}").get("nx") == report["grid"]["nx"])
    folder = Path(deck[0]) if deck else None
    files = [p for p in folder.glob("*") if p.is_file()] if folder and folder.is_dir() else []
    sha_ok = all(con.execute("SELECT 1 FROM data_files WHERE path = ? AND sha256 IS NOT NULL", (str(p),)).fetchone()
                 for p in files)
    check(f"{name}: grid and arrays filed in data/deck/load-NNN with sha256",
          folder is not None and folder.parent.name == "deck" and folder.name.startswith("load-") and files
          and sha_ok, f"{folder.name if folder else '-'}: {len(files)} files")


def read_back(con, name: str, report: dict, deck_report: dict) -> None:
    ds = deck_dataset(name)
    for k in ("grid", "schedule_mode", "coverage", "tables"):
        check(f"{name}: read back {k} equals the check report", ds.get(k) == report.get(k),
              "" if ds.get(k) == report.get(k) else f"{ds.get(k)} vs {report.get(k)}")
    wells = report["tables"].get("well.wells")
    check(f"{name}: read back {wells} wells", ds.get("tables", {}).get("well.wells") == wells)
    want = (deck_report.get("start_date"), deck_report.get("end_date"))
    got = (ds.get("start_date"), ds.get("end_date"))
    check(f"{name}: read back the deck's period (#90)", got == want, f"{got} vs {want}")
    spec = study_spec(con, name)
    got = (spec.get("start_date"), spec.get("end_date"))
    check(f"{name}: the study's period is the deck's (#90)", got == want, f"{got} vs {want}")


def consumed(name: str) -> bool:
    ok = True
    for kind in KINDS:
        r = arsnt("study", "build", kind, name, "--complete")
        try:
            out = json_out(r)
        except ValueError:
            out = {}
        ok &= check(f"{name}: {kind} model rebuilt from it", r.returncode == 0 and out.get("ok") is not False,
                    out.get("status") or out.get("message", "")[:120])
    r = arsnt("study", "build", "deck", name, "--complete")
    ok &= check(f"{name}: deck built", r.returncode == 0)
    try:
        out = json_out(r)
    except ValueError:
        out = {}
    if str(out.get("task", "")).startswith("not completed") and out.get("init_review") == "waiting":
        WAITING.append((name, int(out["deck_id"])))      # the compare runs with --after-accept
        print(f"  ....  {name}: deck {out['deck_id']}'s initial state waits for a person", flush=True)
        return ok
    return compare(con_of(), name) and ok


def con_of():
    return sqlite3.connect(Path(os.environ["ARSNT_CONFIG"]).parent / "data" / "opm.db")


def judge(report: dict) -> tuple[bool, list[str], list[str]]:
    """(passed, what the import dropped, other differences) from a deck-only compare report: it passes when every
    difference left is a drop the import reported (#182)."""
    diffs = [d for sec in (report.get("deck") or {}).get("sections", []) if not sec.get("passed")
             for d in sec.get("differences", [])]
    drops = [x.strip() for d in diffs if d.startswith(DROPPED)
             for x in d[len(DROPPED):].split(" (in the ")[0].split(",")]
    other = [d for d in diffs if not d.startswith(DROPPED)]
    return (bool(report.get("deck")) and not other, drops, other)


def compare(con, name: str) -> bool:
    r = arsnt("study", "compare", name, "--deck-only", ok_codes=(0, 1, 2))
    row = con.execute("SELECT folder FROM studies WHERE name = ?", (name,)).fetchone()
    rep = Path(row[0]) / "deck" / "compare_with_source_deck.json" if row else None
    if r.returncode != 0 and rep and rep.is_file():
        passed, drops, other = judge(json.loads(rep.read_text()))
        return check(f"{name}: study compare: the source deck again", passed,
                     f"dropped as Flow refuses them: {', '.join(drops)}" if passed else "; ".join(other)[:160])
    return check(f"{name}: study compare: the source deck again", r.returncode == 0,
                 r.stdout.strip().splitlines()[-1][:160] if r.stdout.strip() else r.stderr[-160:])


def after_accept(con, keys: list[str]) -> None:
    """Phase 2, once a person has accepted the initial states: the deck tasks complete and the compares run."""
    from arsnt.deck.init_review import state
    from arsnt.core import config, db
    dcon = db.connect(config.load().database)
    for key in keys:
        for name in (f"{key.upper()}_D", f"{key.upper()}_S"):
            print(f"\n== {name}: after the initial state was accepted")
            row = con.execute("SELECT d.id FROM decks d WHERE d.name = ? ORDER BY d.id DESC LIMIT 1",
                              (name,)).fetchone()
            if not row:
                check(f"{name}: a deck was built", False, "run the script without --after-accept first")
                continue
            st = state(dcon, int(row[0]))
            if not check(f"{name}: the initial state of deck {row[0]} was accepted by a person",
                         st == "accepted", st or "no decision recorded"):
                continue
            r = arsnt("study", "task", name, "deck", "complete", "--result", json.dumps({"deck_id": int(row[0])}),
                      ok_codes=(0, 1, 2))
            done = "already" in (r.stdout + r.stderr) or r.returncode == 0
            check(f"{name}: the deck task completes", done, (r.stdout + r.stderr).strip()[-120:] if not done else "")
            compare(con, name)


def one_deck(con, key: str, path: Path, ws: Path) -> None:
    tag = key.upper()
    d1, d2, d3 = f"{tag}_D", f"{tag}_S", f"{tag}_X"
    print(f"\n== {key}: {path}")
    t0 = time.time()
    arsnt("study", "init", d1, "--requirement", f"#63: {key} deck into study input")
    arsnt("study", "task", d1, "data", "start")
    r = arsnt("data", "from-deck", d1, str(path), "--check", "--json", ok_codes=(0, 1, 2))
    if r.returncode != 0:                      # the deck is refused: say why, and go on with the next deck
        why = [ln for ln in (r.stdout + r.stderr).strip().splitlines() if ln.strip()]
        check(f"{d1}: from-deck reads the deck", False, why[-1][:200] if why else f"exit {r.returncode}")
        return
    rep = json_out(r)
    report, deck_report = rep["datasets"]["deck"], rep["deck"]
    check(f"{d1}: check-only writes nothing", rep.get("loaded") is False
          and not con.execute("SELECT 1 FROM data_deck_rows r JOIN studies s ON s.id = r.study_id WHERE s.name = ?",
                              (d1,)).fetchone())
    r = arsnt("data", "from-deck", d1, str(path))
    check(f"{d1}: from-deck loads", r.returncode == 0, r.stdout.strip().splitlines()[0][:140] if r.stdout else "")
    r = arsnt("data", "verify", d1)
    check(f"{d1}: verify: files as loaded", r.returncode == 0 and "as loaded" in r.stdout)
    arsnt("study", "task", d1, "data", "complete")
    stored(con, d1, report)
    read_back(con, d1, report, deck_report)
    consumed(d1)

    arsnt("study", "init", d2, "--requirement", f"#63: {key} from study {d1}")
    arsnt("study", "task", d2, "data", "start")
    r = arsnt("data", "from-study", d2, d1)
    check(f"{d2}: from-study loads", r.returncode == 0, r.stdout.strip().splitlines()[0][:140] if r.stdout else "")
    arsnt("study", "task", d2, "data", "complete")
    stored(con, d2, report)
    read_back(con, d2, report, deck_report)
    consumed(d2)

    # a source file changed after loading: from-study stops and names it (restored after)
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (d1,)).fetchone()[0]
    folder = Path(con.execute("SELECT folder FROM data_deck WHERE study_id = ?", (sid,)).fetchone()[0])
    victim = sorted(p for p in folder.glob("*") if p.is_file())[0]
    saved = victim.read_bytes()
    try:
        victim.write_bytes(saved + b"\n-- changed\n")
        arsnt("study", "init", d3, "--requirement", f"#63: {key} from a changed study")
        r = arsnt("data", "from-study", d3, d1, ok_codes=(0, 1, 2))
        said = (r.stdout + r.stderr)
        check(f"{d3}: from-study stops on a changed source file and names it",
              r.returncode != 0 and victim.name in said, said.strip().splitlines()[-1][:160] if said.strip() else "")
    finally:
        victim.write_bytes(saved)
    print(f"  ({key}: {time.time() - t0:.0f} s)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / f"deck-study-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--decks", default="spe9,norne")
    ap.add_argument("--keep", action="store_true", help="keep the workspace (always kept on a FAIL)")
    ap.add_argument("--after-accept", action="store_true",
                    help="phase 2, in the --ws of phase 1, once you've accepted the decks' initial states")
    a = ap.parse_args()
    ws = a.ws.expanduser()
    toml = ws / "arsnt.toml"
    keys = [k.strip() for k in a.decks.split(",")]
    if a.after_accept:
        if not toml.is_file():
            sys.exit(f"{toml} is missing: give phase 1's --ws")
    elif ws.exists():
        sys.exit(f"{ws} exists: pick a new --ws")
    else:
        subprocess.run([ARSNT, "setup", str(ws)], check=True, capture_output=True)
        toml.write_text(toml.read_text().replace("auto_approve = false", "auto_approve = true"))
    os.environ["ARSNT_CONFIG"] = str(toml)
    con = sqlite3.connect(ws / "data" / "opm.db")
    if a.after_accept:
        after_accept(con, keys)
    else:
        for key in keys:
            path = DECKS[key]
            if not path.is_file():
                sys.exit(f"{path} is missing: arsnt samples fetch "
                         f"{'volve --from <its zip or folder>' if key == 'volve' else 'opm-tests'}")
            one_deck(con, key, path, ws)
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; workspace {ws}")
    if failed:
        print("FAIL deck and study input:\n  " + "\n  ".join(failed))
        return 1
    if WAITING:
        decks = [f"deck {d} ({n})" for n, d in WAITING]
        print("\nWAITING for you: the initial state" + (f"s of {', '.join(decks[:-1])} and {decks[-1]} have"
                                                        if len(decks) > 1 else f" of {decks[0]} has") +
              f" warnings to look at.\n  export ARSNT_CONFIG={toml}\n" +
              "".join(f"  arsnt results open --deck {d} --init      # look at it\n"
                      f"  arsnt review accept-init {d}              # accept it (or reject it with a comment)\n"
                      for _, d in WAITING) +
              f"  testing/deck_study_check.py --ws {ws} --decks {','.join(sorted({n.split('_')[0].lower() for n, _ in WAITING}))} --after-accept")
        return 3
    if not a.keep and not a.after_accept:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS deck and study input")
    return 0


if __name__ == "__main__":
    sys.exit(main())
