"""Remaster: an existing simulation deck taken through inspection, extraction, packaging and, if asked, a rebuild
and comparison, in a project of its own (#355). It ends with reusable inputs the engineer copies by hand.

A Remaster never touches a Study: it lives under files/remaster/<name>/, outside the studies folder, and its
extraction runs in a private workspace (work/: its own database and file store), never the workspace's database.
The original deck is read, never written. Rerunning a Remaster replaces only its own folder; removing it deletes only
that folder.

    remaster/<name>/
      remaster.json   identity, the source files and their SHA-256, the stages, the outputs
      raw/            what may be copied: <name>.deck-extract/ (the whole package, #331)
      reports/        report.json and report.md: coverage, gaps, portability, and the comparison, check by check
      work/           the comparison runs (run_source/, run_rebuilt/); the private workspace the stages ran in is
                      deleted when they end

Stages, in order: inspect -> extract -> package -> rebuild -> compare -> report. Each is done, failed, skipped or
unavailable, with its reason; a stage whose dependency did not finish is skipped, naming it. The report is always
written.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .core import files as filesmod
from .core.errors import INVALID_INPUT, NOT_FOUND, ToolError

STAGES = ("inspect", "extract", "package", "rebuild", "compare", "report")
DEPENDS = {"inspect": [], "extract": ["inspect"], "package": ["extract"], "rebuild": ["package"],
           "compare": ["rebuild"], "report": []}
STATUSES = ("done", "failed", "skipped", "unavailable")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
MANIFEST = "remaster.json"
VIEWERS = ["folder", "report"]
VERDICT_WORDS = {"match": "The rebuilt deck runs the same as the source: deck, static, initial state and dynamic.",
                 "differs": "The rebuilt deck differs from the source: see the check that differs.",
                 "incomplete": "Nothing compared differs, but not everything was compared: see the checks skipped or "
                               "unavailable, and why.",
                 "not_run": "Not compared.",
                 "not_recorded": "This Remaster was run before ARSNT recorded a comparison verdict: run it again "
                                 "with --rebuild to compare."}
KINDS = ("fluid", "geo", "res", "well")


def home(cfg) -> Path:
    """Where the workspace's Remasters live: beside the studies folder, never in it."""
    return Path(cfg.file_store) / "remaster"


def root(cfg, name: str) -> Path:
    if not NAME.fullmatch(name or ""):
        raise ToolError(INVALID_INPUT, f"a Remaster name is a letter or digit, then letters, digits, _ or - (at most "
                                       f"64): not {name!r}")
    return home(cfg) / name


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=str) + "\n")


def _read(cfg, name: str) -> dict:
    p = root(cfg, name) / MANIFEST
    if not p.is_file():
        raise ToolError(NOT_FOUND, f"no Remaster {name} (no {p})")
    return json.loads(p.read_text())


# ---------------------------------------------------------------- the stages
class _Stage:
    """One stage's record. Raise _Skip or _Unavailable inside it to end it that way; any other error fails it."""

    def __init__(self, name: str):
        self.r = {"name": name, "status": None, "depends_on": DEPENDS[name], "reason": None, "evidence": [],
                  "started": None, "finished": None, "detail": {}}


class _Skip(Exception):
    pass


class _Unavailable(Exception):
    pass


def _inspect(ctx) -> dict:
    """The source deck and every file it includes, each with its SHA-256; read only."""
    from .data.deck_extract import _source_files
    deck = ctx["deck"]
    files, relocated, missing = _source_files(deck)
    listed = []
    for f, (rel, _text) in sorted(files.items(), key=lambda kv: kv[1][0]):
        listed.append({"file": rel, "sha256": filesmod.sha256_of(f), "size_bytes": f.stat().st_size,
                       "outside_deck_folder": rel.startswith("outside/")})
    ctx["source"] = {"path": str(deck), "name": deck.name, "sha256": filesmod.sha256_of(deck), "files": listed,
                     "missing": missing, "relocated": relocated}
    if missing:
        ctx["gaps"].append({"stage": "inspect", "item": "includes",
                            "message": f"not found or not followed: {', '.join(missing)}"})
    return {"files": len(listed), "missing": missing}


def _private_workspace(cfg, work: Path):
    """The Remaster's own workspace: its database and file store under work/, models approved automatically (a
    disposable rebuild for comparison, never a Study's decision)."""
    from dataclasses import replace

    from .core import db
    w = replace(cfg, database=work / "opm.db", file_store=work / "files", auto_approve=True)
    db.init_db(w.database)
    for sub in ("inbox", "qc"):
        (w.file_store / sub).mkdir(parents=True, exist_ok=True)
    return w


def _extract(ctx) -> dict:
    """The deck read into a private study (tables into its own database, grid and arrays as files)."""
    from .core import db, studies
    from .data.deck_source import load_deck
    w = ctx["work_cfg"] = _private_workspace(ctx["cfg"], ctx["tmp"] / "work")
    con = ctx["con"] = db.connect(w.database)
    studies.init_study(con, w.studies_dir, ctx["name"], f"Remaster of {ctx['deck'].name}", actor="remaster")
    m = load_deck(con, ctx["name"], ctx["deck"])
    ctx["extract"] = m
    for i in m.get("issues") or []:
        if i.get("item") == "period":                  # the private study's own dates, not the deck's: no gap
            continue
        ctx["gaps"].append({"stage": "extract", "item": f"{i.get('modeler')}: {i.get('item')}",
                            "severity": i.get("severity"), "message": i.get("message")})
    d = m.get("deck") or {}
    return {"tables": d.get("tables"), "coverage": d.get("coverage"), "period": [d.get("start_date"),
            d.get("end_date")], "all_ready": m.get("all_ready")}


def _package(ctx) -> dict:
    """The whole package (#331 format) in raw/, with the source deck and its includes."""
    from .data.deck_extract import export_deck
    from .remaster_datasets import build
    r = export_deck(ctx["con"], ctx["name"], ctx["tmp"] / "raw", with_source=True)
    ctx["package"] = Path(r["package"]).name
    ds = build(ctx["cfg"], ctx["con"], ctx["name"], Path(r["package"]), ctx["tmp"] / "raw" / "datasets",
               ctx["source"])
    ctx["datasets"] = ds
    return {"package": f"raw/{ctx['package']}", "rows": r["rows"], "files": r["files"],
            "datasets": {d["kind"]: d["copyable"] for d in ds}}


def _rebuild(ctx) -> dict:
    """The four models and the deck built again from the extraction, in the private workspace."""
    if not ctx["rebuild"]:
        raise _Skip("not asked for: run with --rebuild")
    from .cli import _study_build
    from .data.deck_source import _study_deck_path
    from .servers.data_server import DataService, wrap
    w, con, name = ctx["work_cfg"], ctx["con"], ctx["name"]

    def call(profile, tool, **k):
        svc = DataService(profile, w)
        try:
            r = wrap(svc, tool)(**k)
        finally:
            svc.con.close()
        if not r.get("ok", True):
            raise ToolError(r.get("code", "ERROR"), r.get("message") or str(r))
        return r
    call("data", "complete_task", name=name, result={})
    models = {}
    for kind in KINDS:
        call(kind, "start_task", name=name)
        r = _study_build(w, con, kind, name)
        if not r.get("ok", True):
            raise ToolError(r.get("code", "ERROR"), f"the {kind} model: {r.get('message') or r}")
        if r.get("status") != "approved":
            raise ToolError("REBUILD_FAILED", f"the {kind} model (version {r.get('version_id')}) didn't pass its "
                                              f"validator, so it wasn't approved: {r.get('spoken_summary') or ''}")
        call(kind, "complete_task", name=name, result={"version_id": r["version_id"]})
        models[kind] = r["version_id"]
    call("deck", "start_task", name=name)
    d = _study_build(w, con, "deck", name)
    if not d.get("ok", True) or not d.get("deck_id"):
        raise ToolError(d.get("code", "ERROR"), f"the deck: {d.get('message') or d}")
    ctx["rebuilt_deck"] = _study_deck_path(con, int(d["deck_id"]))
    return {"models": models, "deck": str(ctx["rebuilt_deck"].relative_to(ctx["tmp"])), "approved_by": "automatic "
            "(the Remaster's private workspace, for comparison only)"}


def _flow(cfg) -> str | None:
    f = shutil.which(cfg.flow_bin) or (cfg.flow_bin if Path(cfg.flow_bin).is_file() else None)
    return f


def _compare(ctx) -> dict:
    """The rebuilt deck against the source: as decks (parsed), then their runs, level by level."""
    if not ctx["rebuild"]:
        raise _Skip("no rebuild to compare (--rebuild)")
    try:
        import opm.io  # noqa: F401
    except ImportError as e:
        raise _Unavailable(f"the OPM Python package isn't installed ({e})") from None
    from .deck import roundtrip
    from .deck.deck_compare import compare_decks
    from .sim.runner import run_deck
    src, gen, work = ctx["deck"], ctx["rebuilt_deck"], ctx["tmp"] / "work"
    checks = []
    dk = compare_decks(src, gen)
    checks.append({"check": "deck", "status": "done", "passed": dk["passed"],
                   "detail": [s for s in dk["sections"] if not s["passed"]][:10]})
    flow = _flow(ctx["cfg"])
    if flow is None:
        for lv in ("static", "init", "dynamic"):
            checks.append({"check": lv, "status": "unavailable", "passed": None,
                           "reason": f"Flow not found ({ctx['cfg'].flow_bin})"})
    else:
        runs = {}
        for key, deck in (("source", src), ("rebuilt", gen)):
            r = run_deck(deck, work / f"run_{key}", flow)
            if not r["ok"]:
                raise ToolError("RUN_FAILED", f"the {key} deck's run failed: {r.get('message') or r.get('log')}")
            runs[key] = work / f"run_{key}"
        c = roundtrip.compare(runs["source"], runs["rebuilt"], src.stem, gen.stem, src, gen, flow=flow, work=work)
        done = {lv["level"]: lv for lv in c["levels"]}
        for lv in ("static", "init", "dynamic"):
            if lv in done:
                x = done[lv]
                check = {"check": lv, "status": x.get("status", "done"), "passed": x["passed"],
                         "detail": {k: x[k] for k in ("failed", "worst", "error", "records", "vectors_compared",
                                                      "times_compared", "unreadable_vectors", "invalid") if k in x}}
                if x.get("reason"):
                    check["reason"] = x["reason"]
                checks.append(check)
            else:
                checks.append({"check": lv, "status": "skipped", "passed": None,
                               "reason": "an earlier level differs, which explains any later difference"})
    ctx["checks"] = checks
    v = verdict(checks)
    return {"checks": checks, "verdict": v, "passed": v == "match"}


def verdict(checks: list[dict]) -> str:
    """The comparison's verdict, apart from the stage having run (#393): match (every check done and the same), differs
    (one differs), incomplete (none differs, but one was skipped or unavailable)."""
    if any(c["passed"] is False for c in checks):
        return "differs"
    return "match" if checks and all(c["status"] == "done" and c["passed"] for c in checks) else "incomplete"


def _report_md(m: dict, checks: list[dict], gaps: list[dict]) -> str:
    lines = [f"# Remaster {m['name']}", "", f"Source: `{m['source'].get('name')}` (sha256 "
             f"{(m['source'].get('sha256') or '')[:12]}...), run {m['updated']} by ARSNT {m['arsnt']}.", "",
             "## Stages", "", "| stage | status | reason |", "|---|---|---|"]
    lines += [f"| {s['name']} | {s['status']} | {s['reason'] or ''} |" for s in m["stages"]]
    lines += ["", "## Comparison", ""]
    if checks:
        lines += [f"**Verdict: {m['comparison']['verdict']}**. " + VERDICT_WORDS[m["comparison"]["verdict"]], ""]
        lines += ["| check | status | result |", "|---|---|---|"]
        lines += [f"| {c['check']} | {c['status']} | "
                  f"{'same' if c['passed'] else 'DIFFERENT' if c['passed'] is False else c.get('reason', '')} |"
                  for c in checks]
    else:
        lines.append("Not run: the rebuild and comparison run only with `--rebuild`.")
    lines += ["", "## Gaps", ""]
    lines += [f"- {g['stage']}: {g['item']}: {g['message']}" for g in gaps] or ["None found."]
    src = m["source"]
    lines += ["", "## Portability", ""]
    outside = [f["file"] for f in src.get("files", []) if f.get("outside_deck_folder")]
    lines.append(f"Includes from outside the deck's folder (copied into the package under source/outside/): "
                 f"{', '.join(outside)}." if outside else "Every include is inside the deck's folder.")
    if src.get("missing"):
        lines.append(f"Not found or not followed: {', '.join(src['missing'])}.")
    lines += ["", "## What to copy", "",
              "Everything here was read from the deck: reconstructed inputs, not original measurements. Nothing is "
              "copied into a Study by ARSNT: you choose and copy.", "",
              "- **The whole package** (`raw/*.deck-extract/`), intact, into a Study's inbox: `arsnt data load` "
              "reads it alone, before any other inbox file, and it rebuilds this deck.",
              "- **One dataset at a time** (`raw/datasets/<kind>/`), into an inbox without the package, beside your "
              "own data. Copy the files with their PROVENANCE.json, and the datasets each depends on.", ""]
    ds = m["outputs"].get("datasets") or []
    if ds:
        lines += ["| dataset | copyable | depends on | files or why not |", "|---|---|---|---|"]
        lines += [f"| {d['kind']} | {'yes' if d['copyable'] else 'no'} | {', '.join(d['depends_on']) or '-'} | "
                  f"{', '.join(d.get('files') or []) if d['copyable'] else d.get('reason', '')} |" for d in ds]
    return "\n".join(lines) + "\n"


def _final(d: dict, tmp: Path, final: Path) -> dict:
    """A dataset's entry with its path where the Remaster ends up, not where it was written."""
    return {**d, "path": str(final / Path(d["path"]).relative_to(tmp)) if d.get("path") else None}


def _close(ctx) -> None:
    """Close the private workspace and delete it: its database names files by the paths of the folder the run was
    written in, which is moved into place, so nothing may use it after the stages. work/ keeps the comparison runs.
    The builders' dropped connections are collected first, so no -wal file is left open."""
    import gc
    if ctx.get("con") is not None:
        ctx["con"].close()
        ctx["con"] = None
    gc.collect()
    work = ctx["tmp"] / "work"
    shutil.rmtree(work / "files", ignore_errors=True)
    for p in work.glob("opm.db*"):
        p.unlink()


# ---------------------------------------------------------------- the commands
def run(cfg, deck: str | Path, name: str, *, rebuild: bool = False, on_progress=None) -> dict:
    """Run every stage on deck into files/remaster/<name>/, replacing that Remaster's earlier run (and only it)."""
    final = root(cfg, name)
    deck = Path(deck).expanduser().resolve()
    if not deck.is_file():
        raise ToolError(INVALID_INPUT, f"no deck at {deck}")
    if final.resolve() in deck.parents:
        raise ToolError(INVALID_INPUT, f"{deck} is inside the Remaster's own folder, which a run replaces")
    before = json.loads((final / MANIFEST).read_text()) if (final / MANIFEST).is_file() else None
    if final.exists() and before is None:
        raise ToolError(INVALID_INPUT, f"{final} exists and isn't a Remaster (no {MANIFEST}): move it aside")
    home(cfg).mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".{name}.", dir=home(cfg)))
    ctx = {"cfg": cfg, "deck": deck, "name": name, "rebuild": rebuild, "tmp": tmp, "gaps": [], "checks": [],
           "source": {"path": str(deck), "name": deck.name}, "con": None}
    stages, status = [], {}
    fns = {"inspect": _inspect, "extract": _extract, "package": _package, "rebuild": _rebuild, "compare": _compare}
    try:
        for s in STAGES[:-1]:
            st = _Stage(s).r
            blocked = [d for d in DEPENDS[s] if status.get(d) != "done"]
            if blocked:
                st.update(status="skipped", reason=f"{', '.join(blocked)} did not finish")
            else:
                if on_progress:
                    on_progress(s)
                st["started"] = _now()
                t0 = time.time()
                try:
                    st["detail"] = fns[s](ctx) or {}
                    st["status"] = "done"
                except _Skip as e:
                    st.update(status="skipped", reason=str(e))
                except _Unavailable as e:
                    st.update(status="unavailable", reason=str(e))
                except Exception as e:  # noqa: BLE001 - a stage's failure is its result; the report says why
                    st.update(status="failed", reason=getattr(e, "message", None) or f"{type(e).__name__}: {e}")
                st["finished"], st["seconds"] = _now(), round(time.time() - t0, 1)
            status[s] = st["status"]
            stages.append(st)
        _close(ctx)
        st = _Stage("report").r
        st.update(status="done", started=_now(), finished=_now(),
                  evidence=["reports/report.json", "reports/report.md"])
        stages.append(st)
        for s in stages:
            if s["name"] in ("inspect", "extract") and s["status"] == "done":
                s["evidence"] = [MANIFEST if s["name"] == "inspect" else "reports/report.json"]
            if s["name"] == "package" and s["status"] == "done":
                s["evidence"] = [s["detail"]["package"]]
            if s["name"] == "compare" and s["status"] == "done":
                s["evidence"] = ["reports/report.json"]
        failed = [s["name"] for s in stages if s["status"] == "failed"]
        compared = next(s for s in stages if s["name"] == "compare")
        comparison = {"verdict": verdict(ctx["checks"]) if ctx["checks"] else
                      ("not_run" if not rebuild or compared["status"] in ("skipped", "unavailable") else "incomplete"),
                      "checks": ctx["checks"]}
        if not ctx["checks"]:                # why: the rebuild's own reason when it is why nothing was compared
            rebuilt = next(s for s in stages if s["name"] == "rebuild")
            comparison["reason"] = (rebuilt["reason"] if rebuilt["status"] == "skipped" and not rebuild else
                                    compared["reason"]) or "nothing was compared"
        m = {"type": "remaster", "id": (before or {}).get("id") or f"rm-{uuid.uuid4().hex[:12]}", "name": name,
             "root": str(final), "created": (before or {}).get("created") or _now(), "updated": _now(),
             "arsnt": __version__, "status": "failed" if failed else "done", "rebuild": rebuild,
             "source": ctx["source"], "stages": stages, "comparison": comparison,
             "outputs": {"raw": str(final / "raw") if ctx.get("package") else None,
                         "package": str(final / "raw" / ctx["package"]) if ctx.get("package") else None,
                         "datasets": [_final(d, tmp, final) for d in ctx.get("datasets") or []],
                         "report": str(final / "reports" / "report.md")},
             "viewers": VIEWERS}
        report = {"name": name, "source": ctx["source"], "stages": [{k: s[k] for k in ("name", "status", "reason")}
                                                                    for s in stages],
                  "coverage": (ctx.get("extract") or {}).get("deck", {}).get("coverage"),
                  "gaps": ctx["gaps"], "checks": ctx["checks"], "comparison": comparison}
        _write_json(tmp / "reports" / "report.json", report)
        (tmp / "reports" / "report.md").write_text(_report_md(m, ctx["checks"], ctx["gaps"]))
        _write_json(tmp / MANIFEST, m)
        if final.exists():                                   # the earlier run, and only it, is replaced
            old = final.with_name(f".{name}.old.{uuid.uuid4().hex[:8]}")
            final.rename(old)
            tmp.rename(final)
            shutil.rmtree(old, ignore_errors=True)
        else:
            tmp.rename(final)
    except BaseException:
        _close(ctx)
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return {"ok": not failed, **m, "spoken_summary": _say(m)}


def _say(m: dict) -> str:
    by = {s["name"]: s for s in m["stages"]}
    parts = [f"{s}: {by[s]['status']}" + (f" ({by[s]['reason']})" if by[s]["reason"] else "") for s in STAGES]
    cmp = m.get("comparison")             # a record from before #393 has none
    said = f"Comparison: {cmp['verdict']}. {VERDICT_WORDS[cmp['verdict']]} " if cmp else ""
    return (f"Remaster {m['name']} of {m['source'].get('name')}: {m['status']}. " + "; ".join(parts) + ". " + said
            + (f"Copyable package: {m['outputs']['package']}. " if m["outputs"]["package"] else "")
            + f"Report: {m['outputs']['report']}.")


def status(cfg, name: str) -> dict:
    m = _read(cfg, name)
    if "comparison" not in m:               # run before #393: no verdict was recorded, and none is inferred
        m["comparison"] = {"verdict": "not_recorded", "checks": [], "reason": VERDICT_WORDS["not_recorded"]}
    return {"ok": m["status"] != "failed", **m, "spoken_summary": _say(m)}


def list_(cfg) -> list[dict]:
    """The workspace's Remasters, by name; a folder without remaster.json (a run in progress) isn't one."""
    out = []
    h = home(cfg)
    for p in sorted(h.iterdir()) if h.is_dir() else []:
        if p.is_dir() and not p.name.startswith(".") and (p / MANIFEST).is_file():
            m = json.loads((p / MANIFEST).read_text())
            out.append({"type": "remaster", "id": m["id"], "name": m["name"], "root": str(p), "status": m["status"],
                        "updated": m["updated"], "source": m["source"].get("name")})
    return out


def remove(cfg, name: str) -> dict:
    """Delete the Remaster's folder, and nothing else: no Study and not the original deck."""
    m = _read(cfg, name)
    shutil.rmtree(root(cfg, name))
    return {"ok": True, "removed": m["root"], "id": m["id"],
            "spoken_summary": f"Removed Remaster {name} ({m['root']}). No Study and not the source deck was touched."}


def projects(cfg, con) -> list[dict]:
    """Every Study and Remaster in the workspace, for a project selector: {type, id, name, root, status}."""
    out = [{"type": "study", "id": f"study-{r['id']}", "name": r["name"], "root": r["folder"], "status": r["status"]}
           for r in con.execute("SELECT id, name, folder, status FROM studies ORDER BY name")]
    out += [{k: r[k] for k in ("type", "id", "name", "root", "status")} for r in list_(cfg)]
    return out
