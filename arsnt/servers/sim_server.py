"""Simulation MCP server (Run agent): background OPM Flow runs, status, stored results, comparison, debug.

    arsnt-sim [--config arsnt.toml]

Runs only validated decks. Results are stored in the `results` table (one row per vector and time).
"""
from __future__ import annotations

import argparse
import difflib
import functools
import json
import math
import os
import re
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from ..core import config as cfgmod
from ..core import db, models
from ..core.errors import INVALID_INPUT, NOT_FOUND, ToolError
from ..sim import runner

STOP_POINTS = {
    "parse": "Opm::Parser::parseFile",
    "state": "Opm::EclipseState::EclipseState",
    "schedule": "Opm::Schedule::Schedule",
}
_NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                   "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


def _now():
    return datetime.now().isoformat(timespec="seconds")


class SimService:
    def __init__(self, cfg: cfgmod.Config):
        self.cfg = cfg
        self.con = db.connect(cfg.database)
        self.lock = threading.Lock()
        self.procs: dict[int, subprocess.Popen] = {}

    # ------------------------------------------------------------ helpers
    def _deck(self, deck_id: int) -> dict:
        d = models.get_deck(self.con, deck_id)
        if d["status"] != "validated":
            raise ToolError(INVALID_INPUT, f"deck {d['name']} is {d['status']}; only validated decks can run")
        d["data_path"] = (models.run_file(self.con, deck_id) or {}).get("path")     # as the gate checks (#341)
        if not d["data_path"]:
            raise ToolError(NOT_FOUND, f"deck {deck_id} has no DATA file")
        return d

    def _run(self, run_id: int) -> dict:
        r = self.con.execute("SELECT r.*, d.name AS deck_name FROM runs r JOIN decks d ON d.id = r.deck_id WHERE r.id = ?",
                             (run_id,)).fetchone()
        if not r:
            raise ToolError(NOT_FOUND, f"run {run_id} not found")
        return dict(r)

    def _refresh(self, run_id: int) -> dict:
        """The run, its status settled if its process has ended. For a run this process didn't start (another
        session's, or the server restarted) the return code can't be known: it is done only if its log says the
        simulation ended (#798)."""
        r = self._run(run_id)
        if r["status"] != "running":
            return r
        p = self.procs.get(run_id)
        rc = p.poll() if p else None
        note = r["note"]
        if p is None:
            if runner.is_run(r["pid"], r["out_dir"]):
                return r
            log, smspec = Path(r["log_path"] or ""), Path(r["smspec_path"] or "")
            ended = log.is_file() and runner.progress(log)["state"] == "finished"
            ok = ended and smspec.is_file()
            if not ok:
                why = ("its simulation ended without a summary file" if ended else
                       f"it stopped before the end of its simulation, at {runner.how_far(log)}")
                note = "; ".join(x for x in (note, why) if x)
        elif rc is None:
            return r
        else:
            ok = rc == 0 and Path(r["smspec_path"]).exists()
        self.con.execute("UPDATE runs SET status=?, returncode=?, finished_at=?, note=? "
                         "WHERE id=? AND status='running'",
                         ("done" if ok else "failed", rc, _now(), note, run_id))
        self.procs.pop(run_id, None)
        return self._run(run_id)

    # ------------------------------------------------------------ tools
    def resolve_deck(self, text: str) -> dict:
        """Find a deck by spoken name ('the field A waterflood deck'); returns the best matches."""
        words = re.sub(r"\b(the|deck|for|a|an)\b", " ", text.lower())
        joined = re.sub(r"[\s_\-]+", "", words)
        cands = []
        for d in models.list_decks(self.con):
            score = difflib.SequenceMatcher(None, joined, re.sub(r"[\s_\-]+", "", d["name"].lower())).ratio()
            if score >= 0.4:
                cands.append({**d, "score": round(score, 2)})
        cands.sort(key=lambda c: (-c["score"], -c["id"]))
        if not cands:
            raise ToolError(NOT_FOUND, f"no deck matches '{text}'")
        top = cands[0]
        return {"ok": True, "match": top, "candidates": cands[:5],
                "spoken_summary": f"Deck {top['name']}, number {top['id']}, {top['status']}."}

    def resolve_run(self, text: str) -> dict:
        """Find a run by spoken reference ('run twelve', 'the last run')."""
        t = text.lower()
        m = re.search(r"\brun\s*(\d+|" + "|".join(_NUM) + r")\b", t)
        if m:
            rid = int(m.group(1)) if m.group(1).isdigit() else _NUM[m.group(1)]
        elif "last" in t or "latest" in t:
            row = self.con.execute("SELECT MAX(id) AS id FROM runs").fetchone()
            rid = row["id"]
        else:
            raise ToolError(INVALID_INPUT, "say a run number, e.g. 'run twelve', or 'the last run'")
        r = self._refresh(rid)
        return {"ok": True, "run": r, "spoken_summary": f"Run {rid} of deck {r['deck_name']} is {r['status']}."}

    def _reserve(self, deck_id: int, note: str | None) -> int:
        """A queued run for the deck, if the limit on parallel runs leaves a place: counted and taken in one
        transaction, so two sessions can't both take the last one. While it is prepared it holds this session's
        process number, and gives the place back if this session ends before Flow starts."""
        for x in self.con.execute("SELECT id FROM runs WHERE status='running'").fetchall():
            self._refresh(x["id"])                           # one that ended unseen holds no place (#798)
        with db.transaction(self.con):
            queued = self.con.execute("SELECT id, pid, note FROM runs WHERE status='queued' AND pid IS NOT NULL"
                                      ).fetchall()
            for q in queued:
                if not Path(f"/proc/{q['pid']}").exists():
                    why = "the session starting it ended before Flow started"
                    self.con.execute("UPDATE runs SET status='failed', pid=NULL, finished_at=?, note=? WHERE id=?",
                                     (_now(), "; ".join(t for t in (q["note"], why) if t), q["id"]))
            active = self.con.execute("SELECT COUNT(*) AS n FROM runs WHERE status='running' OR (status='queued' AND "
                                      "pid IS NOT NULL)").fetchone()["n"]
            if active >= self.cfg.max_parallel:
                raise ToolError(INVALID_INPUT, f"{active} runs already active (max_parallel {self.cfg.max_parallel}); "
                                               "try later")
            return self.con.execute("INSERT INTO runs(deck_id, out_dir, note, pid) VALUES (?, '', ?, ?)",
                                    (deck_id, note, os.getpid())).lastrowid

    def run_simulation(self, deck_id: int, note: str | None = None) -> dict:
        """Start a validated deck in OPM Flow in the background. Returns a run id."""
        d = self._deck(deck_id)
        from ..deck.init_review import require
        require(self.cfg, self.con, deck_id)     # the initialisation gate: a person accepted its initial state
        rid = self._reserve(deck_id, note)
        out = self.cfg.file_store / "runs" / f"run{rid}_{d['name']}"
        try:
            from ..core.studies import deck_flow_options
            from ..deck.init_review import given
            proc, engine, log = runner.start(d["data_path"], out, self.cfg.flow_bin,
                                             options=deck_flow_options(self.con, deck_id),
                                             check=lambda deck, copy, opts: given(self.cfg, self.con, deck_id, deck, copy, opts))
        except RuntimeError as e:
            self.con.execute("UPDATE runs SET status='failed', pid=NULL, note=? WHERE id=?", (str(e), rid))
            raise ToolError(INVALID_INPUT, str(e)) from e
        except ToolError as e:           # what the run was given isn't what was accepted (#343): nothing started
            self.con.execute("UPDATE runs SET status='failed', pid=NULL, note=? WHERE id=?", (e.message, rid))
            raise
        except Exception as e:           # anything else before Flow started: the run isn't left queued (#343 review)
            self.con.execute("UPDATE runs SET status='failed', pid=NULL, note=? WHERE id=?",
                             (f"{type(e).__name__}: {e}", rid))
            raise
        smspec = out / (Path(d["data_path"]).stem + ".SMSPEC")
        self.con.execute("UPDATE runs SET status='running', engine=?, out_dir=?, pid=?, log_path=?, smspec_path=?, "
                         "started_at=? WHERE id=?", (engine, str(out), proc.pid, str(log), str(smspec), _now(), rid))
        self.procs[rid] = proc
        return {"ok": True, "run_id": rid, "engine": engine,
                "spoken_summary": f"Started run {rid} of deck {d['name']}."}

    def job_status(self, run_id: int, log_lines: int = 15) -> dict:
        """Status of a run (running, done, failed, stored), its progress from the Flow log (report step, simulated
        date, % of simulated time, elapsed, estimated time left, a stall warning) and the end of its log."""
        r = self._refresh(run_id)
        tail, prog = "", None
        if r["log_path"] and Path(r["log_path"]).exists():
            tail = "\n".join(Path(r["log_path"]).read_text(errors="replace").splitlines()[-log_lines:])
            elapsed = None
            if r["started_at"]:
                end = datetime.fromisoformat(r["finished_at"]) if r["finished_at"] else datetime.now()
                elapsed = (end - datetime.fromisoformat(r["started_at"])).total_seconds()
            prog = runner.progress(r["log_path"], elapsed)
        say = f"Run {run_id} is {r['status']}."
        if prog and r["status"] == "running" and "report_step" in prog:
            say = (f"Run {run_id} is running: report step {prog['report_step']} of {prog['report_steps']}, "
                   f"{prog['date']}, {prog['percent']:.0f} percent"
                   + (f", about {runner._dur(prog['eta_s'])} left." if "eta_s" in prog else "."))
            if prog.get("stalled"):
                say += f" No new log output for {runner._dur(prog['log_age_s'])}: it may be stuck."
        return {"ok": True, "run": r, "progress": prog, "log_tail": tail, "spoken_summary": say}

    def stop_run(self, run_id: int, by: str, grace_s: float = 10.0) -> dict:
        """Stop a running simulation (#800), for a person at a terminal: `arsnt runs stop`, not an agent's tool. It is
        recorded as failed, with a note of who stopped it, when and how far it got; its output files are kept."""
        r = self._refresh(run_id)
        if r["status"] != "running":
            raise ToolError(INVALID_INPUT, f"run {run_id} is {r['status']}, not running: there is nothing to stop")
        try:
            ended = runner.stop(r["pid"], r["out_dir"], grace_s)
        except PermissionError as e:
            raise ToolError(INVALID_INPUT, f"run {run_id} belongs to another user: it can't be stopped from "
                                           "here") from e
        if ended is False:
            raise ToolError(INVALID_INPUT, f"run {run_id} (process {r['pid']}) didn't stop, and is still running")
        log = Path(r["log_path"] or "")
        if ended is None or (log.is_file() and runner.progress(log)["state"] == "finished"):
            r = self._refresh(run_id)
            return {"ok": True, "stopped": False, "run": r,
                    "spoken_summary": f"Run {run_id} ended before it could be stopped: it is {r['status']}."}
        note = "; ".join(x for x in (r["note"], f"stopped by {by} on {_now()}, at {runner.how_far(log)}") if x)
        # whatever another session recorded when it saw the process end, this is why it did
        self.con.execute("UPDATE runs SET status='failed', finished_at=COALESCE(finished_at, ?), note=? WHERE id=? AND "
                         "status IN ('running', 'failed')", (_now(), note, run_id))
        return {"ok": True, "stopped": True, "run": self._run(run_id),
                "spoken_summary": f"Stopped run {run_id} at {runner.how_far(log)}. It is recorded as failed; its files "
                                  f"are kept in {r['out_dir']}."}

    def wait(self, run_id: int, timeout_s: int = 600) -> dict:
        """Wait for a run to finish (up to timeout_s), then store its results."""
        p = self.procs.get(run_id)
        if p:
            try:
                p.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                return {"ok": True, "run": self._refresh(run_id), "spoken_summary": f"Run {run_id} is still running."}
        r = self._refresh(run_id)
        if r["status"] == "done":
            return self.store_results(run_id)
        return {"ok": r["status"] != "failed", "run": r, "spoken_summary": f"Run {run_id} is {r['status']}."}

    def store_results(self, run_id: int) -> dict:
        """Read the run's summary file into the results table: all of it, or nothing if it has a fault."""
        r = self._refresh(run_id)
        if r["status"] == "stored":
            n = self.con.execute("SELECT COUNT(DISTINCT vector) AS n FROM results WHERE run_id=?", (run_id,)).fetchone()["n"]
            return {"ok": True, "vectors": n, "spoken_summary": f"Run {run_id} results are already stored."}
        if r["status"] != "done":
            raise ToolError(INVALID_INPUT, f"run {run_id} is {r['status']}; results can be stored once it is done")
        t, vecs = runner.read_all(r["smspec_path"])
        faults = runner.summary_faults(t, vecs)
        if faults:
            raise ToolError(INVALID_INPUT, f"run {run_id}'s summary file can't be stored: {'; '.join(faults)}. Nothing "
                                           "was stored")
        unread = runner.unreadable(r["smspec_path"], vecs)
        # a value Flow leaves undefined (NaN, e.g. ROEW of a region with no oil) isn't stored; SQLite would make it
        # NULL. A vector with no defined value at all isn't stored, and is named.
        rows = [(run_id, k, ti, v) for k, vals in vecs.items() for ti, v in zip(t, vals) if not math.isnan(v)]
        undefined = sorted(k for k, vals in vecs.items() if all(math.isnan(v) for v in vals))
        vecs = {k: vals for k, vals in vecs.items() if k not in undefined}
        with db.transaction(self.con):
            self.con.executemany("INSERT OR REPLACE INTO results(run_id, vector, time_days, value) VALUES (?,?,?,?)", rows)
            self.con.execute("UPDATE runs SET status='stored' WHERE id=?", (run_id,))
        last = {k: vecs[k][-1] for k in ("FOPR", "FPR", "FWCT") if k in vecs and not math.isnan(vecs[k][-1])}
        say = f"Stored {len(vecs)} vectors for run {run_id}."
        if last:
            say += " At the end: " + ", ".join(f"{k} {v:.3g}" for k, v in last.items()) + "."
        if undefined:
            say += f" Not stored, undefined throughout: {', '.join(undefined)}."
        if unread:
            say += f" Not stored, couldn't be read: {', '.join(unread)}."
        return {"ok": True, "vectors": len(vecs), "time_steps": len(t), "last": last, "undefined": undefined,
                "unreadable": unread,
                "spoken_summary": say}

    def query_results(self, run_id: int, vectors: list[str], max_points: int = 200) -> dict:
        """Series of stored vectors for a run (e.g. ['FOPR', 'WBHP:PROD1']), downsampled to max_points."""
        out = {}
        for v in vectors:
            rows = self.con.execute("SELECT time_days, value FROM results WHERE run_id=? AND vector=? ORDER BY time_days",
                                    (run_id, v)).fetchall()
            if not rows:
                continue
            step = max(1, len(rows) // max_points)
            pts = rows[::step] + ([rows[-1]] if (len(rows) - 1) % step else [])
            out[v] = {"time_days": [p["time_days"] for p in pts], "values": [p["value"] for p in pts],
                      "last": rows[-1]["value"]}
        missing = [v for v in vectors if v not in out]
        say = "; ".join(f"{k} ends at {d['last']:.3g}" for k, d in out.items()) or "No stored values for those vectors."
        return {"ok": True, "series": out, "missing": missing, "spoken_summary": say}

    def compare_runs(self, run_a: int, run_b: int, vectors: list[str] | None = None, rel_tol: float = 1e-4) -> dict:
        """Compare stored summary vectors of two runs: max relative difference per vector (at matching times)."""
        def load(r):
            data = {}
            for row in self.con.execute("SELECT vector, time_days, value FROM results WHERE run_id=?", (r,)):
                data.setdefault(row["vector"], {})[round(row["time_days"], 6)] = row["value"]
            if not data:
                raise ToolError(INVALID_INPUT, f"run {r} has no stored results; call store_results first")
            return data
        A, B = load(run_a), load(run_b)
        names = vectors or sorted(set(A) & set(B))
        diffs, fails = {}, []
        for v in names:
            if v not in A or v not in B:
                diffs[v] = {"missing_in": "a" if v not in A else "b"}
                fails.append(v)
                continue
            times = sorted(set(A[v]) & set(B[v]))
            scale = max([abs(x) for x in A[v].values()] + [1e-12])
            d = max((abs(A[v][t] - B[v][t]) / scale for t in times), default=0.0)
            diffs[v] = {"max_rel_diff": d, "times_compared": len(times)}
            if d > rel_tol:
                fails.append(v)
        worst = sorted(((k, x["max_rel_diff"]) for k, x in diffs.items() if "max_rel_diff" in x), key=lambda kv: -kv[1])[:5]
        say = (f"Runs {run_a} and {run_b} match within {rel_tol:g} on {len(names)} vectors." if not fails else
               f"{len(fails)} of {len(names)} vectors differ; largest: " +
               ", ".join(f"{k} {d:.2e}" for k, d in worst) + ".")
        return {"ok": True, "passed": not fails, "failed": fails, "diffs": diffs, "spoken_summary": say}

    def debug_simulation(self, deck_id: int, stop_at: str = "parse", custom: str | None = None, open_vscode: bool = True) -> dict:
        """Prepare a VS Code debug session of a Debug OPM build on this deck and open VS Code.
        stop_at: parse | state | schedule | custom (then give custom = function or file:line)."""
        cfg = self.cfg
        if not cfg.opm_source_root or not cfg.opm_debug_flow:
            raise ToolError(INVALID_INPUT, "set opm_source_root and opm_debug_flow in arsnt.toml ([debug] section)")
        d = self._deck(deck_id)
        if stop_at == "custom":
            if not custom:
                raise ToolError(INVALID_INPUT, "stop_at=custom needs custom='function' or 'file:line'")
            target = custom
        elif stop_at in STOP_POINTS:
            target = STOP_POINTS[stop_at]
        else:
            raise ToolError(INVALID_INPUT, f"stop_at must be one of {list(STOP_POINTS) + ['custom']}")
        dbg = cfg.file_store / "debug" / d["name"]
        deck = runner.prepare(d["data_path"], dbg)
        vs = Path(cfg.opm_source_root) / ".vscode"
        vs.mkdir(parents=True, exist_ok=True)
        launch_path = vs / "launch.json"
        launch = json.loads(launch_path.read_text()) if launch_path.exists() else {"version": "0.2.0", "configurations": []}
        name = f"arsnt: {d['name']} ({stop_at})"
        conf = {"name": name, "type": "cppdbg", "request": "launch", "program": str(cfg.opm_debug_flow),
                "args": [str(deck), f"--output-dir={dbg}", "--threads-per-process=1"], "cwd": str(dbg),
                "stopAtEntry": False, "MIMode": "gdb", "externalConsole": False,
                "setupCommands": [{"description": "pretty printing", "text": "-enable-pretty-printing", "ignoreFailures": True},
                                  {"description": f"break at {target}", "text": f"-break-insert -f {target}", "ignoreFailures": True}]}
        launch["configurations"] = [c for c in launch.get("configurations", []) if c.get("name") != name] + [conf]
        launch_path.write_text(json.dumps(launch, indent=2))
        opened = False
        if open_vscode and shutil.which(cfg.vscode_bin):
            subprocess.Popen([cfg.vscode_bin, str(cfg.opm_source_root)])
            opened = True
        return {"ok": True, "launch_json": str(launch_path), "configuration": name, "deck_copy": str(deck),
                "break_at": target, "vscode_opened": opened,
                "spoken_summary": (f"VS Code is opening on your OPM source. Start the configuration '{name}' with F5; "
                                   f"it stops at {stop_at}.") if opened else
                                  f"Debug configuration '{name}' is ready in {launch_path}; open your OPM folder in VS Code and press F5."}

    def list_runs(self, deck_id: int | None = None) -> dict:
        """List runs, newest first (optionally for one deck)."""
        sql = "SELECT r.id, r.deck_id, d.name AS deck_name, r.status, r.engine, r.started_at, r.finished_at FROM runs r JOIN decks d ON d.id=r.deck_id"
        rows = [dict(x) for x in self.con.execute(sql + (" WHERE r.deck_id=?" if deck_id else "") + " ORDER BY r.id DESC",
                                                  (deck_id,) if deck_id else ())]
        return {"ok": True, "runs": rows, "spoken_summary": f"{len(rows)} run(s)."}

    # ------------------------------------------------------------ forecast scenarios (#149)
    def scenario_create(self, study: str, name: str, end_date: str, data_folder: str | None = None,
                        description: str | None = None) -> dict:
        """A forecast scenario of a study, on its base deck (the confirmed match's, or the run's), to end_date
        (YYYY-MM-DD, after the base's). data_folder: CSV/Excel tables of the wells it adds (wells, surveys,
        perforations by MD or by cells i, j, k1, k2) and controls from a date for any well; it becomes a new well
        version, refused if it changes anything up to the history's end, and reviewed like any well version. No
        folder: the base wells run on to end_date. Builds the deck at once when the well version is approved."""
        from ..forecast import scenarios
        return scenarios.create(self.cfg, self.con, study, name, end_date=end_date, data=data_folder,
                                description=description, actor="run-agent")

    def scenario_list(self, study: str) -> dict:
        """The study's scenarios: status (draft, ready, run, failed), well version, deck, run, and what is next."""
        from ..forecast import scenarios
        return scenarios.list_scenarios(self.cfg, self.con, study)

    def scenario_build(self, study: str, name: str) -> dict:
        """Build a scenario's deck once its well version is approved (the base deck's spec, its wells and end date)."""
        from ..forecast import scenarios
        return scenarios.build(self.cfg, self.con, study, name)

    def scenario_run(self, study: str, name: str) -> dict:
        """Start a scenario in OPM Flow from the start (its deck built first if need be). Follow it with job_status
        and wait (which stores its results), like any run."""
        from ..forecast import scenarios
        return scenarios.start(self.cfg, self.con, self.run_simulation, study, name)

    def scenario_compare(self, study: str, names: list[str] | None = None) -> dict:
        """The comparison report of the study's run scenarios (all, or names) with the base run: field rates,
        cumulatives, recovery factor, well rates and an end-date table. Completes nothing: then complete_task
        forecast."""
        from ..forecast import scenarios
        return scenarios.compare(self.cfg, self.con, study, names, timeout=self.cfg.qc_timeout_s)


TOOLS = ["resolve_deck", "resolve_run", "run_simulation", "job_status", "wait", "store_results", "query_results",
         "compare_runs", "debug_simulation", "list_runs", "scenario_create", "scenario_list", "scenario_build",
         "scenario_run", "scenario_compare"]


def wrap(svc: SimService, name: str):
    fn = getattr(svc, name)

    @functools.wraps(fn)
    def tool(**kwargs):
        with svc.lock:
            try:
                return fn(**kwargs)
            except ToolError as e:
                return e.to_dict()
    return tool


def build_server(cfg) -> tuple[MCPServer, SimService]:
    svc = SimService(cfg)
    server = MCPServer("arsnt-sim", instructions="OPM Flow runs: start validated decks, check status, store, query "
                                                    "and compare results, forecast scenarios, or prepare a VS Code "
                                                    "debug session.")
    for name in TOOLS:
        server.add_tool(wrap(svc, name), name=name, description=getattr(SimService, name).__doc__)
    return server, svc


def main(argv=None):
    p = argparse.ArgumentParser(prog="arsnt-sim")
    p.add_argument("--config")
    a = p.parse_args(argv)
    server, _ = build_server(cfgmod.load(a.config))
    server.run("stdio")


if __name__ == "__main__":
    main()
