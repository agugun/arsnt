"""Studies: the shared board the agents coordinate through.

A study is started by the engineer (`arsnt study init`, never an agent: #256) for one simulation question.
It gets a folder

    <file_store>/studies/<name>/
      study.json        requirement, period, report frequency, model and deck names
      inbox/            raw data for this study (lab reports, LAS, tops, well tables, Volve exports ...)
      data/             the data manager's filed originals, as they came (logs/, seismic/, surfaces/, tables/ ...)
      deck/  runs/      deck builder and run agent output

The data manager converts the tabular data into the study data tables (data_*) and catalogs the files that stay
files (data_files, data_log_curves), see arsnt.data.load; the modelers read both through one layer
(arsnt.data.store) for their analysis and build their models from it. Models, review feedback and approvals
live in the same database.

and a fixed chain of tasks, one per agent:

    data ──► fluid ──────────┐
         ├─► geo ──► res ────┼─► deck ──► run ──► view
         └─► well ───────────┘          run ──► match, forecast (optional)

A task is `ready` when everything it depends on is `done`. An agent `start`s its ready task, and `complete`s it with
its result (a model version, a deck, a run); completing checks the result is real and unlocks the next tasks.
When an agent lacks data it raises a request to another task (usually the data manager): it is then `blocked`
until the request is resolved, and a finished data task is reopened to work on it. Every change is logged in
`study_events`. Nothing here calls an agent: a coordinator (the `study` skill) reads the board and hands out work.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .errors import FORBIDDEN, INVALID_INPUT, NOT_FOUND, ToolError

DEPENDS = {"data": [], "fluid": ["data"], "geo": ["data"], "res": ["geo"], "well": ["data"],
           "deck": ["fluid", "geo", "res", "well"], "run": ["deck"], "view": ["run"],
           "match": ["run"], "forecast": ["run"]}
# res is defined on geo's grid; match: the history matcher; forecast: the run agent's scenarios (#149), on the
# confirmed match's deck when a match was started
TASKS = list(DEPENDS)
OPTIONAL = {"match", "forecast"}    # a study completes without them if they were never started
AGENT = {"data": "data-manager", "fluid": "fluid-modeler", "geo": "geo-modeler", "res": "res-modeler",
         "well": "well-modeler",
         "deck": "deck-builder", "run": "run-agent", "view": "results-viewer", "match": "history-matcher",
         "forecast": "run-agent"}
MODEL_TASKS = {"fluid", "geo", "res", "well"}
SUBFOLDERS = ["inbox", "data", "deck", "runs"]
REPORTS = ("monthly", "quarterly", "yearly")


def _row(r):
    return dict(r) if r is not None else None


def _event(con, study_id, task, event, detail=None, actor=None):
    con.execute("INSERT INTO study_events(study_id, task, event, detail, actor) VALUES (?,?,?,?,?)",
                (study_id, task, event, json.dumps(detail, default=str) if isinstance(detail, (dict, list)) else detail,
                 actor))


def _study(con, name: str) -> dict:
    s = _row(con.execute("SELECT * FROM studies WHERE name = ?", (name,)).fetchone())
    if not s:
        raise ToolError(NOT_FOUND, f"no study named {name}")
    s["spec"] = json.loads(s.pop("spec_json"))
    return s


def _task(con, study_id: int, task: str) -> dict:
    if task not in DEPENDS:
        raise ToolError(INVALID_INPUT, f"task must be one of {TASKS}")
    r = con.execute("SELECT * FROM study_tasks WHERE study_id = ? AND task = ?", (study_id, task)).fetchone()
    if r is None:
        raise ToolError(NOT_FOUND, f"this study has no {task} task (it was made before the {task} task existed)")
    t = _row(r)
    t["result"] = json.loads(t["result_json"]) if t["result_json"] else None
    return t


def _set(con, study_id, task, status, note=None, result=None, actor=None, event=None):
    sets, args = ["status = ?", "updated_at = datetime('now')"], [status]
    if note is not None:
        sets.append("note = ?")
        args.append(note)
    if result is not None:
        sets.append("result_json = ?")
        args.append(json.dumps(result, default=str))
    con.execute(f"UPDATE study_tasks SET {', '.join(sets)} WHERE study_id = ? AND task = ?", (*args, study_id, task))
    con.execute("UPDATE studies SET updated_at = datetime('now') WHERE id = ?", (study_id,))
    _event(con, study_id, task, event or status, result or note or None, actor)


def default_spec(name: str, requirement: str, **kw) -> dict:
    spec = {"requirement": requirement, "start_date": kw.get("start_date") or date.today().replace(day=1).isoformat(),
            "report": kw.get("report") or "monthly", "unit_system": kw.get("unit_system") or "METRIC",
            "models": {"fluid": f"{name}_Oil", "geo": f"{name}_Geo", "res": f"{name}_Res", "well": f"{name}_Wells"},
            "deck": name}
    if kw.get("end_date"):
        spec["end_date"] = kw["end_date"]
    else:
        spec["years"] = kw.get("years") or 10
    if kw.get("summary"):
        spec["summary"] = kw["summary"]
    if kw.get("sample"):                # started from a sample study: `study fill` may restore its data (#254)
        spec["sample"] = kw["sample"]
    if spec["report"] not in REPORTS:
        raise ToolError(INVALID_INPUT, f"report must be one of {REPORTS}")
    if spec["unit_system"] not in ("METRIC", "FIELD"):
        raise ToolError(INVALID_INPUT, "unit_system must be METRIC or FIELD")
    return spec


def end_date(spec: dict) -> str:
    """The study's end: its end_date, or its start plus its years (10 by default)."""
    if spec.get("end_date"):
        return str(spec["end_date"])
    s = date.fromisoformat(str(spec["start_date"])[:10])
    return s.replace(year=s.year + int(spec.get("years") or 10)).isoformat()


def set_period(con, study_id: int, start_date: str, end_date: str | None, actor: str | None = None,
               why: str = "") -> dict:
    """Set the study's period (start, end) in both places its spec is kept: the studies table and study.json. An end
    date replaces the `years` the study was given at init. Returns the spec; an event records what it was."""
    row = con.execute("SELECT spec_json, folder FROM studies WHERE id = ?", (study_id,)).fetchone()
    old = json.loads(row[0])
    spec = {**old, "start_date": start_date}
    if end_date:
        spec["end_date"] = end_date
        spec.pop("years", None)
    if spec == old:
        return spec
    before = {k: old[k] for k in ("start_date", "end_date", "years") if old.get(k) is not None}
    con.execute("UPDATE studies SET spec_json = ?, updated_at = datetime('now') WHERE id = ?",
                (json.dumps(spec), study_id))
    path = Path(row[1]) / "study.json"
    on_disk = json.loads(path.read_text()) if path.is_file() else {}
    on_disk.update({k: spec[k] for k in ("start_date", "end_date") if k in spec})
    if end_date:
        on_disk.pop("years", None)
    path.write_text(json.dumps(on_disk, indent=2))
    _event(con, study_id, "data", "period", {"from": before, "to": {"start_date": start_date, "end_date": end_date},
                                             "why": why}, actor)
    return spec


def _patterns(given) -> list[str]:
    """Well names or patterns, from a list or comma-separated text; blanks dropped, order kept, each once."""
    if not given:
        return []
    items = [given] if isinstance(given, str) else list(given)
    out: list[str] = []
    for item in items:
        for p in str(item).split(","):
            p = p.strip()
            if p and p not in out:
                out.append(p)
    return out


def well_selection(spec: dict):
    """The study's wells (#232): a predicate on a well name, or None when every well is the study's. `only` keeps
    the wells matching one of its names or patterns (fnmatch: * and ?, case ignored); `leave_out` then drops those
    matching one of its."""
    from fnmatch import fnmatchcase
    sel = spec.get("wells") or {}
    only = [p.upper() for p in sel.get("only") or []]
    out = [p.upper() for p in sel.get("leave_out") or []]
    if not (only or out):
        return None

    def keep(name) -> bool:
        n = str(name).strip().upper()
        return ((not only or any(fnmatchcase(n, p) for p in only))
                and not any(fnmatchcase(n, p) for p in out))
    return keep


def set_wells(con, study_id: int, only=None, leave_out=None, actor: str | None = None, why: str = "") -> dict:
    """Set the study's well selection (#232) in the studies table and study.json: the well tables keep only these
    wells when the data is loaded. No `only` and no `leave_out` clears it: every well is the study's again."""
    row = con.execute("SELECT spec_json, folder FROM studies WHERE id = ?", (study_id,)).fetchone()
    old = json.loads(row[0])
    sel = {k: v for k, v in (("only", _patterns(only)), ("leave_out", _patterns(leave_out))) if v}
    spec = {k: v for k, v in old.items() if k != "wells"}
    if sel:
        spec["wells"] = sel
    if spec == old:
        return spec
    con.execute("UPDATE studies SET spec_json = ?, updated_at = datetime('now') WHERE id = ?",
                (json.dumps(spec), study_id))
    path = Path(row[1]) / "study.json"
    on_disk = json.loads(path.read_text()) if path.is_file() else {}
    on_disk.pop("wells", None)
    if sel:
        on_disk["wells"] = sel
    path.write_text(json.dumps(on_disk, indent=2))
    _event(con, study_id, "data", "wells", {"from": old.get("wells") or "all", "to": sel or "all", "why": why}, actor)
    return spec


_FLOW_OPTION = re.compile(r"^--[a-z0-9][a-z0-9-]*=\S+$")
_FLOW_OWN = ("--output-dir", "--threads-per-process")      # ARSNT sets these itself


def check_flow_option(opt: str) -> str:
    """One OPM Flow command-line option as `--name=value` (#267), not one ARSNT sets itself."""
    opt = str(opt).strip()
    if not _FLOW_OPTION.match(opt):
        raise ToolError(INVALID_INPUT, f"{opt!r} isn't an OPM Flow option of the form --name=value "
                                       "(flow --help lists them)")
    if opt.split("=", 1)[0] in _FLOW_OWN:
        raise ToolError(INVALID_INPUT, f"{opt.split('=', 1)[0]} is set by ARSNT for each run")
    return opt


def set_flow_options(con, study_id: int, options, actor: str | None = None, why: str = "") -> dict:
    """Set the OPM Flow options every run of the study's decks gets (#267), in the studies table and study.json; an
    option given again with another value replaces it. Empty options clear them. Returns the spec."""
    row = con.execute("SELECT spec_json, folder FROM studies WHERE id = ?", (study_id,)).fetchone()
    old = json.loads(row[0])
    opts: dict[str, str] = {}
    for o in options or []:
        o = check_flow_option(o)
        opts[o.split("=", 1)[0]] = o
    new = list(opts.values())
    spec = {k: v for k, v in old.items() if k != "flow_options"}
    if new:
        spec["flow_options"] = new
    if spec == old:
        return spec
    con.execute("UPDATE studies SET spec_json = ?, updated_at = datetime('now') WHERE id = ?",
                (json.dumps(spec), study_id))
    path = Path(row[1]) / "study.json"
    on_disk = json.loads(path.read_text()) if path.is_file() else {}
    on_disk.pop("flow_options", None)
    if new:
        on_disk["flow_options"] = new
    path.write_text(json.dumps(on_disk, indent=2))
    _event(con, study_id, "deck", "flow options", {"from": old.get("flow_options") or [], "to": new, "why": why},
           actor)
    return spec


def flow_options(spec: dict | None) -> list[str]:
    return list((spec or {}).get("flow_options") or [])


def deck_flow_options(con, deck_id: int) -> list[str]:
    """The Flow options of the study a deck is of (#267): the study whose deck it is (by name), or whose forecast
    scenario it is. A deck of no study runs with none."""
    d = con.execute("SELECT name, spec_json FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if not d:
        return []
    of = (json.loads(d[1] or "{}") or {}).get("study")      # a scenario's deck names its study (#347 review)
    if of:
        r = con.execute("SELECT spec_json FROM studies WHERE name = ?", (of,)).fetchone()
        if r:
            return flow_options(json.loads(r[0] or "{}"))
    for sid, spec_json, name in con.execute("SELECT id, spec_json, name FROM studies"):
        spec = json.loads(spec_json or "{}") or {}
        if (spec.get("deck") or name) == d[0]:
            return flow_options(spec)
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'scenarios'").fetchone():
        r = con.execute("SELECT s.spec_json FROM scenarios c JOIN studies s ON s.id = c.study_id "
                        "WHERE c.deck_id = ? OR c.base_deck_id = ? LIMIT 1", (deck_id, deck_id)).fetchone()
        if r:
            return flow_options(json.loads(r[0] or "{}"))
    return []


def describe_wells(spec: dict) -> str:
    sel = spec.get("wells") or {}
    if not sel:
        return "every well in the data"
    bits = []
    if sel.get("only"):
        bits.append("only " + ", ".join(sel["only"]))
    if sel.get("leave_out"):
        bits.append("leaving out " + ", ".join(sel["leave_out"]))
    return "; ".join(bits)


def init_study(con, studies_dir: Path, name: str, requirement: str, actor: str | None = None, **spec_kw) -> dict:
    """Create the study, its folder and its task chain; the data task is ready."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", name or ""):
        raise ToolError(INVALID_INPUT, "study name must be letters, digits, _ or -")
    if not (requirement or "").strip():
        raise ToolError(INVALID_INPUT, "give the study's requirement: what the simulation should answer")
    if con.execute("SELECT 1 FROM studies WHERE name = ?", (name,)).fetchone():
        raise ToolError(INVALID_INPUT, f"a study named {name} already exists")
    spec = default_spec(name, requirement, **spec_kw)
    folder = Path(studies_dir) / name
    for sub in SUBFOLDERS:
        (folder / sub).mkdir(parents=True, exist_ok=True)
    (folder / "study.json").write_text(json.dumps({"name": name, **spec}, indent=2))
    cur = con.execute("INSERT INTO studies(name, requirement, spec_json, folder, created_by) VALUES (?,?,?,?,?)",
                      (name, requirement, json.dumps(spec), str(folder), actor))
    sid = cur.lastrowid
    for t, deps in DEPENDS.items():
        con.execute("INSERT INTO study_tasks(study_id, task, status, depends_on) VALUES (?,?,?,?)",
                    (sid, t, "ready" if not deps else "waiting", ",".join(deps)))
    _event(con, sid, None, "created", {"requirement": requirement, **spec}, actor)
    return status(con, name)


def run_waits(cfg, con, study_id: int) -> str | None:
    """What the study's deck needs before the run gate lets it run (init_review.what_next), or None: also when the
    deck task has no deck yet (the run then waits for it anyway)."""
    r = con.execute("SELECT result_json FROM study_tasks WHERE study_id = ? AND task = 'deck'", (study_id,)).fetchone()
    deck = (json.loads(r[0] or "{}") or {}).get("deck_id") if r else None
    if not deck:
        return None
    from ..deck.init_review import what_next
    return what_next(cfg, con, int(deck))


def status(con, name: str, cfg=None) -> dict:
    """cfg (the workspace's, for status shown to a person or agent): a run task that is ready only by its dependencies
    shows as waiting while the run gate refuses the study's deck, with what it needs (#347)."""
    s = _study(con, name)
    have = {r["task"] for r in con.execute("SELECT task FROM study_tasks WHERE study_id = ?", (s["id"],))}
    tasks = [_task(con, s["id"], t) for t in TASKS if t in have]    # studies from before 'match' lack it
    gate = None
    run = next((t for t in tasks if t["task"] == "run" and t["status"] == "ready"), None)
    if cfg is not None and run:
        gate = run_waits(cfg, con, s["id"])
        if gate:
            run.update(status="waiting", note=gate)
    reqs = [dict(r) for r in con.execute("SELECT * FROM study_requests WHERE study_id = ? ORDER BY id", (s["id"],))]
    open_reqs = [r for r in reqs if r["status"] == "open"]
    ready = [t["task"] for t in tasks if t["status"] == "ready"]
    by = {t["task"]: t["status"] for t in tasks}
    names = s["spec"].get("models", {})
    feedback = [dict(r) for r in con.execute(
        "SELECT id, model_kind, model_name, version_id, item, comment, severity, COALESCE((SELECT author_role FROM "
        "review_messages m WHERE m.feedback_id = review_feedback.id ORDER BY m.id DESC LIMIT 1), 'reviewer') = "
        "'reviewer' AS waits_on_modeler FROM review_feedback "
        "WHERE status = 'open' AND ((model_kind = 'fluid' AND model_name = ?) OR (model_kind = 'geo' AND "
        "model_name = ?) OR (model_kind = 'well' AND model_name = ?)) ORDER BY id",
        (names.get("fluid"), names.get("geo"), names.get("well")))]
    if s["status"] == "complete":
        say = f"Study {name} is complete."
    else:
        bits = [f"{sum(v == 'done' for v in by.values())} of {len(tasks)} tasks done"]
        if ready:
            bits.append("ready: " + ", ".join(f"{t} ({AGENT[t]}{', optional' if t in OPTIONAL else ''})"
                                              for t in ready))
        if gate:
            bits.append(f"the run waits: {gate}")
        if open_reqs:
            bits.append(f"{len(open_reqs)} open request(s)")
        blocked = [t for t, v in by.items() if v == "blocked"]
        if blocked:
            bits.append("blocked: " + ", ".join(blocked))
        if feedback:
            mine = sum(bool(f["waits_on_modeler"]) for f in feedback)
            bits.append(f"{len(feedback)} open review comment(s) on "
                        + ", ".join(sorted({f['model_kind'] for f in feedback}))
                        + (f" ({mine} waiting on the modeler, {len(feedback) - mine} on the reviewer)"
                           if mine != len(feedback) else ""))
        say = f"Study {name}: " + "; ".join(bits) + "."
    return {"study": s, "tasks": tasks, "requests": reqs, "open_requests": open_reqs, "open_feedback": feedback,
            "next": [{"task": t, "agent": AGENT[t]} for t in ready], "spoken_summary": say}


def list_studies(con) -> list[dict]:
    out = []
    for r in con.execute("SELECT name, status, created_at, updated_at FROM studies ORDER BY id DESC"):
        done = con.execute("SELECT COUNT(*) FROM study_tasks t JOIN studies s ON s.id = t.study_id "
                           "WHERE s.name = ? AND t.status = 'done'", (r["name"],)).fetchone()[0]
        out.append({**dict(r), "tasks_done": done, "tasks": len(TASKS)})
    return out


def start_task(con, name: str, task: str, actor: str | None = None, cfg=None) -> dict:
    """cfg: the run task starts only while the run gate lets the study's deck run (#347 review)."""
    s = _study(con, name)
    t = _task(con, s["id"], task)
    if t["status"] == "in_progress":
        return t
    if t["status"] != "ready":
        why = {"waiting": f"it waits for {t['depends_on']}", "blocked": "it has an open request",
               "done": "it is already done"}.get(t["status"], t["status"])
        raise ToolError(INVALID_INPUT, f"{task} can't start: {why}")
    if task == "run" and cfg is not None:
        gate = run_waits(cfg, con, s["id"])
        if gate:
            raise ToolError(INVALID_INPUT, f"run can't start: {gate}")
    _set(con, s["id"], task, "in_progress", actor=actor, event="started")
    return _task(con, s["id"], task)


def reopen_task(con, name: str, task: str, actor: str | None = None, why: str = "") -> dict:
    """A finished task, ready again (to rebuild its model from changed data, say), from a terminal (#156): the
    finished tasks after it, built on its old result, wait for it again. Agents reopen a task by a request."""
    s = _study(con, name)
    t = _task(con, s["id"], task)
    if t["status"] != "done":
        raise ToolError(INVALID_INPUT, f"{task} is {t['status']}, not done: nothing to reopen")
    _set(con, s["id"], task, "ready", note=why or "reopened", actor=actor, event="reopened")
    after = _wait_again(con, s, task, actor)
    out = status(con, name)
    out["reopened"], out["waiting_again"] = task, after
    return out


def _wait_again(con, s: dict, task: str, actor: str | None) -> list[str]:
    """The finished tasks after `task`, built on its old result, wait for it again; their results are kept, as the
    study's adopted case until a replacement is adopted (#680)."""
    after, todo = [], [task]
    if task == "geo" and _task(con, s["id"], "well")["status"] == "done":    # its completions are in geo's grid
        _set(con, s["id"], "well", "ready", note="reopened: geo is rebuilt, and the well model is placed in its grid",
             actor=actor, event="reopened")
        after.append("well")
        todo.append("well")
    while todo:
        cur = todo.pop()
        for nxt, deps in DEPENDS.items():
            if cur in deps and nxt not in after and _task(con, s["id"], nxt)["status"] in ("done", "ready",
                                                                                          "in_progress"):
                _set(con, s["id"], nxt, "waiting", note=f"waits for {task} again (reopened)", actor=actor,
                     event="waiting")
                after.append(nxt)
                todo.append(nxt)
    return after


ADOPTED = ("fluid", "geo", "res", "well", "deck", "run")     # the tasks whose result is the study's case (#680)
ADOPTION_SCHEMA = "arsnt.study_adoption"
ADOPTION_FIELDS = ("schema", "study", "kind", "adopted", "waiting_again")
ADOPTION_EXPECTED_STATES = ("done", "ready", "in_progress")


def adopted(con, name: str) -> dict:
    """The study's adopted case (#680), read only: each model's version, the deck and the run, from its task's
    result. A reopened task keeps its result: that is the baseline still in use (current false) until a replacement
    is adopted. None where nothing was adopted yet."""
    s = _study(con, name)
    out = {}
    for task in ADOPTED:
        try:
            t = _task(con, s["id"], task)
        except ToolError:
            out[task] = None
            continue
        out[task] = ({**{k: t["result"][k] for k in ("version_id", "model", "version", "deck_id", "deck", "run_id")
                         if k in t["result"]}, "current": t["status"] == "done", "task_status": t["status"]}
                     if t["result"] else None)
    return out


def adopt(con, name: str, kind: str, version_id: int, actor: str | None = None, *,
          expected_study_id: int | None = None, expected_adopted_version: int | None = None,
          expected_task_status: str | None = None) -> dict:
    """An engineer adopts an approved version as the study's case (#680 D3): the explicit step replaces the
    adopted one (approval adopts only a first version, D1). The deck and run built on the old one wait for it
    again, as after a reopen; the old deck and run stay, readable and reproducible.

    All three expected values or none (#832). A guarded replacement checks the current study, adopted model
    version and task status inside the write transaction, before changing any task or event. The guard compares
    current state, not an event-generation token; it does not change legacy unguarded calls or approval policy.
    """
    from .db import atomic
    if kind not in MODEL_TASKS:
        raise ToolError(INVALID_INPUT, f"adopt a model version: kind must be one of {sorted(MODEL_TASKS)}")
    guarded = any(v is not None for v in (expected_study_id, expected_adopted_version, expected_task_status))
    if guarded and (type(expected_study_id) is not int or expected_study_id <= 0
                    or type(expected_adopted_version) is not int or expected_adopted_version <= 0
                    or expected_task_status not in ADOPTION_EXPECTED_STATES):
        raise ToolError(INVALID_INPUT, "guarded adoption needs all three expected values: positive study and adopted "
                        "version IDs and task status done, ready or in_progress")
    with atomic(con):
        s = _study(con, name)
        if guarded and s["id"] != expected_study_id:
            raise ToolError(INVALID_INPUT, f"study {name} changed (expected ID {expected_study_id}, found {s['id']}): "
                            "refresh the study before adopting")
        t = _task(con, s["id"], kind)
        if guarded:
            current_version = (t["result"] or {}).get("version_id")
            if current_version != expected_adopted_version or t["status"] != expected_task_status:
                raise ToolError(INVALID_INPUT, f"{kind} baseline changed in study {name} (expected version "
                                f"{expected_adopted_version}, task {expected_task_status}; found version "
                                f"{current_version}, task {t['status']}): refresh the study before adopting")
        if t["status"] in ("ready", "in_progress"):      # reopened, or nothing adopted yet: completing it adopts
            out = complete_task(con, name, kind, {"version_id": version_id}, actor=actor)
            out["adopted"], out["waiting_again"] = _task(con, s["id"], kind)["result"], []
            return out
        if t["status"] != "done":
            why = {"waiting": f"it waits for {t['depends_on']}"}.get(t["status"], f"its task is {t['status']}")
            raise ToolError(INVALID_INPUT, f"{kind} can't be adopted in study {name} now: {why}")
        if (t["result"] or {}).get("version_id") == version_id:
            raise ToolError(INVALID_INPUT, f"{kind} version {version_id} is already study {name}'s adopted one")
        res = _check_result(con, name, kind, {"version_id": version_id}, False)
        _set(con, s["id"], kind, "done", note="", result=res, actor=actor, event="adopted")
        after = _wait_again(con, s, kind, actor)
        _unlock(con, s, kind, actor)          # what waited for this version alone can be rebuilt on it now (#821)
    out = status(con, name)
    out["adopted"], out["waiting_again"] = res, after
    return out


def _first_adoption(con, name: str, task: str, result: dict, actor: str | None, cfg=None) -> dict | None:
    """Complete `task` with `result` if the study has adopted nothing for it yet (#680 D1), else leave it; never
    raises: an approval or acceptance stands whatever happens here. None when there was nothing to do."""
    from .db import atomic
    try:
        s = _study(con, name)
        t = _task(con, s["id"], task)
    except ToolError:
        return None
    if t["result"]:
        return None                    # a baseline to keep: replacing it is `arsnt study adopt` (D3)
    if t["status"] not in ("ready", "in_progress"):
        return {"study": name, "task": task, "adopted": False,
                "reason": f"its {task} task is {t['status']}" + (f" (it waits for {t['depends_on']})"
                                                                 if t["status"] == "waiting" else "")}
    try:
        with atomic(con):
            complete_task(con, name, task, result, actor=actor, cfg=cfg)
    except ToolError as e:
        return {"study": name, "task": task, "adopted": False, "reason": str(e)}
    return {"study": name, "task": task, "adopted": True}


def adopt_on_approval(con, kind: str, version_id: int, actor: str | None = None) -> list[dict]:
    """A person's approval adopts the version in each study that names its model and has adopted no version of that
    kind yet (#680 D1)."""
    if kind not in MODEL_TASKS:
        return []
    r = con.execute(f"SELECT m.name FROM {kind}_model_versions v JOIN {kind}_models m ON m.id = v.{kind}_model_id "
                    f"WHERE v.id = ?", (version_id,)).fetchone()
    if not r:
        return []
    out = []
    for st in con.execute("SELECT name, spec_json FROM studies ORDER BY id").fetchall():
        if (json.loads(st["spec_json"]).get("models") or {}).get(kind) == r["name"]:
            a = _first_adoption(con, st["name"], kind, {"version_id": version_id}, actor)
            if a:
                out.append(a)
    return out


def adopt_on_acceptance(cfg, con, deck_id: int, actor: str | None = None) -> list[dict]:
    """A person's acceptance of a deck's initial state adopts the deck in each study that names it and has adopted
    no deck yet (#680 D1)."""
    d = con.execute("SELECT name FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if not d:
        return []
    out = []
    for st in con.execute("SELECT name, spec_json FROM studies ORDER BY id").fetchall():
        if json.loads(st["spec_json"]).get("deck") == d["name"]:
            a = _first_adoption(con, st["name"], "deck", {"deck_id": deck_id}, actor, cfg)
            if a:
                out.append(a)
    return out


def adoption_note(adoptions: list[dict]) -> str:
    """What an approval or acceptance adopted, in a sentence for the person (#680)."""
    done = [a["study"] for a in adoptions if a["adopted"]]
    left = [f"{a['study']} ({a['reason']})" for a in adoptions if not a["adopted"]]
    say = f" Adopted in study {', '.join(done)}: its task is completed." if done else ""
    return say + (f" Not adopted in {'; '.join(left)}." if left else "")


def _check_result(con, study: str, task: str, result: dict, auto_approve: bool, cfg=None) -> dict:
    if task in MODEL_TASKS:
        vid = result.get("version_id")
        row = con.execute(f"SELECT v.status, v.version, m.name FROM {task}_model_versions v "
                          f"JOIN {task}_models m ON m.id = v.{task}_model_id WHERE v.id = ?", (vid,)).fetchone()
        if not row:
            raise ToolError(INVALID_INPUT, f"{task} result needs the version_id of the model built")
        if row["status"] != "approved":
            hint = ("it failed its validator or was not submitted" if auto_approve
                    else "approve it first (arsnt review approve), or set [study] auto_approve = true")
            raise ToolError(INVALID_INPUT, f"{task} {row['name']} v{row['version']} is {row['status']}: {hint}")
        return {"version_id": vid, "model": row["name"], "version": row["version"]}
    if task == "data":
        from ..data import store
        inv = store.inventory(con, study)
        if not inv["all_ready"]:
            missing = [m for m, ok in inv["ready"].items() if not ok]
            raise ToolError(INVALID_INPUT, f"the data isn't ready for {', '.join(missing)}: {inv['spoken_summary']} "
                                           f"(load it with arsnt data load, and resolve what it reports)")
        return {"loaded": {k: v["rows"] for k, v in inv["datasets"].items() if v["rows"]},
                **({"note": result["note"]} if result.get("note") else {})}
    if task == "deck":
        d = con.execute("SELECT id, name, status FROM decks WHERE id = ?", (result.get("deck_id"),)).fetchone()
        if not d or d["status"] != "validated":
            raise ToolError(INVALID_INPUT, "deck result needs the deck_id of a validated deck")
        if cfg is None:                # the gate reads the deck's view and files (#341)
            raise ToolError(INVALID_INPUT, "completing the deck task needs the workspace's config")
        from ..deck.init_review import latest, require
        require(cfg, con, d["id"])     # the initialisation gate: its initial state is accepted, and still the deck's
        r = latest(con, d["id"])
        return {"deck_id": d["id"], "deck": d["name"], "init_accepted_by": r["reviewer"]}
    if task == "match":
        if result.get("skipped"):
            n = con.execute("SELECT COUNT(*) FROM data_production p JOIN studies s ON s.id = p.study_id "
                            "WHERE s.name = ?", (study,)).fetchone()[0]
            if n:
                raise ToolError(INVALID_INPUT, f"study {study} has {n} production history rows: match it, or say why "
                                               "not in a note (fail_task)")
            return {"skipped": str(result["skipped"])}
        from ..hm.proposals import require_confirmed
        return require_confirmed(con, study)
    if task == "forecast":
        from ..forecast.scenarios import require_compared
        return require_compared(con, study)
    if task == "run":
        r = con.execute("SELECT id, status, out_dir FROM runs WHERE id = ?", (result.get("run_id"),)).fetchone()
        if not r or r["status"] not in ("done", "stored"):
            raise ToolError(INVALID_INPUT, "run result needs the run_id of a finished run")
        return {"run_id": r["id"], "out_dir": r["out_dir"]}
    return result


def _unlock(con, s: dict, task: str, actor: str | None) -> list[str]:
    """`task` is done: the tasks that waited for it, and for nothing else now, become ready."""
    unlocked = []
    for nxt, deps in DEPENDS.items():
        if task in deps and _task(con, s["id"], nxt)["status"] == "waiting" and \
                all(_task(con, s["id"], d)["status"] == "done" for d in deps):
            _set(con, s["id"], nxt, "ready", note="", actor=actor, event="ready")    # "waits for ... again" is over
            unlocked.append(nxt)
    return unlocked


def complete_task(con, name: str, task: str, result: dict | None = None, actor: str | None = None,
                  auto_approve: bool = False, cfg=None) -> dict:
    """Mark a task done with its result; tasks whose dependencies are now all done become ready."""
    s = _study(con, name)
    t = _task(con, s["id"], task)
    key = {"deck": "deck_id", "run": "run_id"}.get(task, "version_id")
    if t["status"] == "done" and task in ADOPTED and (result or {}).get(key) is not None and \
            (t["result"] or {}).get(key) == (result or {}).get(key):
        out = status(con, name)        # already done with it: adopted on the person's decision (#680 D1)
        # what its completion made ready, as completing it now would have said
        out["unlocked"] = [nxt for nxt, deps in DEPENDS.items() if task in deps and
                           _task(con, s["id"], nxt)["status"] == "ready" and
                           all(_task(con, s["id"], d)["status"] == "done" for d in deps)]
        out["already_done"] = True
        return out
    if t["status"] not in ("in_progress", "ready"):
        raise ToolError(INVALID_INPUT, f"{task} is {t['status']}; start it first")
    opened = con.execute("SELECT COUNT(*) FROM study_requests WHERE study_id = ? AND to_task = ? AND status = 'open'",
                         (s["id"], task)).fetchone()[0]
    if opened:
        raise ToolError(INVALID_INPUT, f"{task} still has {opened} open request(s) addressed to it: resolve them first")
    res = _check_result(con, name, task, result or {}, auto_approve, cfg)
    _set(con, s["id"], task, "done", note="", result=res, actor=actor, event="completed")    # a reopen's note is done
    unlocked = _unlock(con, s, task, actor)
    present = {r["task"]: r["status"] for r in con.execute("SELECT task, status FROM study_tasks WHERE study_id = ?",
                                                          (s["id"],))}
    untouched = ("waiting", "ready")
    if all(st == "done" or (t in OPTIONAL and st in untouched) for t, st in present.items()):
        con.execute("UPDATE studies SET status = 'complete', updated_at = datetime('now') WHERE id = ?", (s["id"],))
        _event(con, s["id"], None, "complete", None, actor)
    out = status(con, name)
    out["unlocked"] = unlocked
    return out


def fail_task(con, name: str, task: str, note: str, actor: str | None = None) -> dict:
    s = _study(con, name)
    _set(con, s["id"], task, "failed", note=note, actor=actor, event="failed")
    return status(con, name)


def retry_task(con, name: str, task: str, actor: str | None = None) -> dict:
    """A failed task goes back to ready (when its dependencies are done)."""
    s = _study(con, name)
    t = _task(con, s["id"], task)
    if t["status"] != "failed":
        raise ToolError(INVALID_INPUT, f"{task} is {t['status']}, not failed")
    deps_done = all(_task(con, s["id"], d)["status"] == "done" for d in DEPENDS[task])
    _set(con, s["id"], task, "ready" if deps_done else "waiting", actor=actor, event="retry")
    return status(con, name)


def raise_request(con, name: str, from_task: str, to_task: str, kind: str, message: str,
                  actor: str | None = None) -> dict:
    """from_task needs something from to_task (usually 'data'): from_task is blocked until it is resolved,
    and a finished to_task is reopened to work on it."""
    s = _study(con, name)
    if from_task == to_task:
        raise ToolError(INVALID_INPUT, "a task can't raise a request to itself")
    ft, tt = _task(con, s["id"], from_task), _task(con, s["id"], to_task)
    if tt["status"] == "waiting":
        raise ToolError(INVALID_INPUT, f"{to_task} hasn't started yet; ask an earlier task")
    cur = con.execute("INSERT INTO study_requests(study_id, from_task, to_task, kind, message) VALUES (?,?,?,?,?)",
                      (s["id"], from_task, to_task, kind, message))
    rid = cur.lastrowid
    _event(con, s["id"], from_task, "request", {"id": rid, "to": to_task, "kind": kind, "message": message}, actor)
    if ft["status"] in ("ready", "in_progress"):
        _set(con, s["id"], from_task, "blocked", note=f"waiting for request {rid} ({to_task})", actor=actor,
             event="blocked")
    if tt["status"] == "done":
        _set(con, s["id"], to_task, "ready", note=f"reopened for request {rid} from {from_task}", actor=actor,
             event="reopened")
    out = status(con, name)
    out["request_id"] = rid
    return out


def resolve_request(con, name: str, request_id: int, resolution: str, by_task: str | None = None,
                    actor: str | None = None) -> dict:
    s = _study(con, name)
    r = con.execute("SELECT * FROM study_requests WHERE id = ? AND study_id = ?", (request_id, s["id"])).fetchone()
    if not r:
        raise ToolError(NOT_FOUND, f"no request {request_id} in study {name}")
    if r["status"] != "open":
        raise ToolError(INVALID_INPUT, f"request {request_id} is already resolved")
    if by_task and by_task != r["to_task"]:
        raise ToolError(FORBIDDEN, f"request {request_id} is for {r['to_task']}, not {by_task}")
    con.execute("UPDATE study_requests SET status = 'resolved', resolution = ?, resolved_at = datetime('now') "
                "WHERE id = ?", (resolution, request_id))
    _event(con, s["id"], r["to_task"], "resolved", {"id": request_id, "resolution": resolution}, actor)
    left = con.execute("SELECT COUNT(*) FROM study_requests WHERE study_id = ? AND from_task = ? AND status = 'open'",
                       (s["id"], r["from_task"])).fetchone()[0]
    if not left and _task(con, s["id"], r["from_task"])["status"] == "blocked":
        _set(con, s["id"], r["from_task"], "ready", note=f"request {request_id} resolved: {resolution}", actor=actor,
             event="unblocked")
    return status(con, name)


def events(con, name: str, limit: int = 50) -> list[dict]:
    s = _study(con, name)
    return [dict(r) for r in con.execute("SELECT * FROM study_events WHERE study_id = ? ORDER BY id DESC LIMIT ?",
                                         (s["id"], limit))][::-1]


def fill_from_sample(con, name: str, base: Path | None = None) -> dict:
    """A sample study's missing raw files back in its inbox from the data library (#254). Refused for a study not
    started from a sample: its data is only what the user gives it."""
    from ..samples import SamplesError
    from ..samples.studies import fill_missing, sample_of
    st = _study(con, name)
    sample = sample_of(st["spec"], st.get("requirement", ""))
    if not sample:
        raise ToolError(FORBIDDEN, f"{name} wasn't started from a sample study, so its data is only what you give "
                                   "it: put the missing files in its inbox")
    try:
        r = fill_missing(sample, Path(st["folder"]), base)
    except SamplesError as e:
        raise ToolError(INVALID_INPUT, str(e)) from None
    say = (f"Put back {len(r['added'])} file(s) of the {sample} sample in {name}'s inbox: {', '.join(r['added'])}. "
           "Load the data again." if r["added"] else f"{name}'s inbox already has every file of the {sample} sample.")
    return {"sample": sample, **r, "spoken_summary": say}
