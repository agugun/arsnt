"""Norne rebuilt and run, against Eclipse (#145): an independent comparison.

Norne's deck (OPM's opm-tests, ODbL) is read into a study, its four models are rebuilt from it, the deck is built from
the models, and OPM Flow runs it over Norne's 1997-2006 history. The run is compared with the Eclipse run that ships
with opm-tests (ECL.2014.2: Eclipse 2014.2 on the same deck), at Eclipse's report times:

  field   oil, water and gas produced, water and gas injected (cumulative, at the end), the average pressure
  wells   each producer's cumulative oil at the end

The differences are reported as they are, not behind a pass mark: two simulators on one deck differ (their
linear solvers, time steps, well models), and the report says by how much. What passes or fails is the chain: the
deck is rebuilt, initialises with every check passing, and Flow runs it to the end.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from .core import RUN, arsnt, check, json_out, last, measure, reference_accept, say, workspace

CASE = "NORNE-ECL"
TITLE = "Norne rebuilt and run in OPM Flow, against Eclipse"
SAMPLES = ["opm-tests"]
NAME = "NORNE_RUN"
DECK = "opm-tests/norne/NORNE_ATW2013.DATA"
ECLIPSE = "opm-tests/norne/ECL.2014.2/NORNE_ATW2013.SMSPEC"
TOTALS = (("FOPT", "oil produced"), ("FWPT", "water produced"), ("FGPT", "gas produced"),
          ("FWIT", "water injected"), ("FGIT", "gas injected"))


def run(ws: Path) -> None:
    cfg, con = workspace(ws)
    folder = case_folder("norne")
    smspec = rebuild_and_run(cfg, con, NAME, Path(DECK).name, "#145: Norne rebuilt and run, against Eclipse",
                             inbox=folder / "inbox")
    if smspec:
        compare(smspec, folder / "reference" / Path(ECLIPSE).name)


def case_folder(key: str) -> Path:
    """The case folder <key>, built in this case's workspace from the sample data (arsnt samples cases build): the
    case runs from it as a person who copied its inbox would (#267), and compares with its reference/."""
    from ..samples import cases
    return Path(cases.build(key, Path(os.environ["ARSNT_CONFIG"]).parent / "cases")["folder"])


def rebuild_and_run(cfg, con, NAME: str, deck: Path | str, requirement: str, timeout_s: int = 7200,
                    inbox: Path | None = None, flow_options=()) -> str | None:
    """A deck read into a study, its four models and the deck rebuilt from it, the initial state accepted (on the
    reference match where a check warns), and OPM Flow run to its end: the run's SMSPEC, or None (SPE3-ECL, SPE10
    use it too). inbox: a case folder's inbox, copied into the study's inbox; the deck is then its file there.
    flow_options: the study's own OPM Flow options (arsnt study flow-options), for every run of its decks."""
    from ..core import studies
    say(f"\n== {NAME}: {deck}" + (f" (from {inbox})" if inbox else ""))
    t0 = time.time()
    arsnt("study", "init", NAME, "--requirement", requirement)
    if flow_options:
        r = arsnt("study", "flow-options", NAME, *flow_options)
        check(f"{NAME}: the study's Flow options set: {' '.join(flow_options)}", r.returncode == 0, last(r))
    if inbox:
        shutil.copytree(inbox, Path(studies.status(con, NAME)["study"]["folder"]) / "inbox", dirs_exist_ok=True)
    arsnt("study", "task", NAME, "data", "start")
    r = arsnt("data", "from-deck", NAME, deck)
    if not check(f"{NAME}: the deck is read into the study", r.returncode == 0, last(r)):
        return None
    arsnt("study", "task", NAME, "data", "complete")
    out = {}
    for kind in ("fluid", "geo", "res", "well", "deck"):
        r = arsnt("study", "build", kind, NAME, "--complete", ok_codes=(0, 1, 2))
        if not check(f"{NAME}: {kind} rebuilt from the deck", r.returncode == 0, last(r)):
            return None
    try:
        out = json_out(r)
    except ValueError:
        pass
    deck_id = int(out.get("deck_id") or con.execute("SELECT MAX(id) FROM decks").fetchone()[0])
    if out.get("init_review") == "waiting":                  # Norne's checks all pass: auto-accepted, unless a
        if not reference_accept(cfg, con, deck_id):          # check warns; then the reference decides
            return None
        arsnt("study", "task", NAME, "deck", "complete", "--result", json.dumps({"deck_id": deck_id}),
              ok_codes=(0, 1, 2))
    say(f"  (rebuilt in {time.time() - t0:.0f} s)")
    return run_to_end(con, NAME, timeout_s)


def run_to_end(con, name: str, timeout_s: int = 7200) -> str | None:
    """`arsnt study run`, followed to the end; the run's SMSPEC, or None."""
    t1 = time.time()
    r = arsnt("study", "run", name, "--timeout", str(timeout_s), ok_codes=(0, 1, 2))
    run = con.execute("SELECT id FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if not check(f"{name}: the run starts", r.returncode == 0 and run, last(r)):
        return None
    arsnt("runs", "watch", str(run[0]), "--interval", "30", ok_codes=(0, 1, 2))
    st = None
    for _ in range(int(timeout_s / 15) + 1):
        st = con.execute("SELECT status, smspec_path, returncode FROM runs WHERE id = ?", (run[0],)).fetchone()
        if st[0] in ("done", "failed", "stored"):
            break
        time.sleep(15)
    ok = st and st[0] in ("done", "stored") and st[1]
    check(f"{name}: OPM Flow runs the deck to its end ({time.time() - t1:.0f} s)", ok,
          f"run {run[0]}: {st[0] if st else '?'}, return code {st[2] if st else '?'}")
    return st[1] if ok else None


def compare(flow_smspec: str, eclipse_smspec: Path, NAME: str = NAME, CASE: str = CASE) -> None:
    import numpy as np
    from opm.io.ecl import ESmry
    f, e = ESmry(str(flow_smspec)), ESmry(str(eclipse_smspec))
    fk, ek = set(f.keys()), set(e.keys())
    te, tf = np.asarray(e["TIME"], float), np.asarray(f["TIME"], float)
    check(f"{NAME}: Flow's run covers Eclipse's period ({te[-1]:.0f} days)", tf[-1] >= te[-1] - 1,
          f"Flow to day {tf[-1]:.0f}")
    at = te[te <= tf[-1]]

    def series(sm, key, t):
        return np.interp(at, t, np.asarray(sm[key], float))

    rows = []
    for key, label in TOTALS:
        if key in fk and key in ek:
            a, b = series(f, key, tf)[-1], series(e, key, te)[-1]
            measure(f"{key.lower()}_diff_pct", 100 * (a - b) / b if b else None,
                    f"{label} at the end ({key}): Flow against Eclipse", "%", report_only=True)
            rows.append({"vector": key, "what": label, "flow": a, "eclipse": b})
    if "FPR" in fk and "FPR" in ek:
        d = series(f, "FPR", tf) - series(e, "FPR", te)
        measure("fpr_max_abs_diff", float(np.abs(d).max()), "average pressure (FPR): largest difference over time",
                "bar", report_only=True)
        measure("fpr_end_diff", float(d[-1]), "average pressure (FPR) at the end: Flow minus Eclipse", "bar",
                report_only=True)
        rows.append({"vector": "FPR", "what": "average pressure at the end", "flow": float(series(f, "FPR", tf)[-1]),
                     "eclipse": float(series(e, "FPR", te)[-1])})
    wells = []
    for key in sorted(k for k in ek if k.startswith("WOPT:")):
        b = float(series(e, key, te)[-1])
        if b <= 0:
            continue
        a = float(series(f, key, tf)[-1]) if key in fk else None
        wells.append({"well": key.split(":", 1)[1], "flow": a, "eclipse": b,
                      "diff_pct": None if a is None else 100 * (a - b) / b})
    found = [w for w in wells if w["flow"] is not None]
    check(f"{NAME}: every producer of Eclipse's run is in Flow's", len(found) == len(wells),
          f"{len(found)} of {len(wells)}" + ("" if len(found) == len(wells) else ": missing " +
                                             ", ".join(w["well"] for w in wells if w["flow"] is None)))
    if found:
        worst = max(found, key=lambda w: abs(w["diff_pct"]))
        measure("wopt_median_abs_diff_pct", float(np.median([abs(w["diff_pct"]) for w in found])),
                "producers' oil at the end: the median difference", "%", report_only=True)
        say(f"  NOTE  largest well difference: {worst['well']} {worst['diff_pct']:+.1f} %")
    RUN.notes.setdefault(CASE, {})["field"] = rows
    RUN.notes[CASE]["wells"] = wells
