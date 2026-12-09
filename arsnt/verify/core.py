"""What every verify case shares (#145): the run that records the checks, the throwaway workspace, and calling arsnt
as an engineer does (the CLI) and as an agent does (the data server's tools).

A case module defines `run(ctx)` and calls `check()` and `measure()`:

    check(name, ok, detail)            a yes/no check: stored, read back, refused, ...
    measure(key, value, label, unit)   a number compared with its reference in references.json: the value, the
                                       reference, the tolerance and why that tolerance, PASS or FAIL

Both go to the run that is active (one at a time), so code moved from the testing/ scripts keeps its calls.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

REFERENCES = Path(__file__).with_name("references.json")


def references() -> dict:
    return json.loads(REFERENCES.read_text())


@dataclass
class Result:
    case: str
    check: str
    ok: bool
    detail: str = ""
    key: str | None = None             # a measured value's key in references.json
    value: float | None = None
    reference: float | None = None
    tolerance: str | None = None       # as a reader reads it: "±2 %", "±0.5 bar", "exact"
    unit: str = ""
    why: str = ""
    report_only: bool = False          # a comparison reported with its difference, never a FAIL (Flow vs Eclipse)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in (None, "") or k in ("ok", "check", "case")}


@dataclass
class Run:
    case: str = ""
    results: list[Result] = field(default_factory=list)
    notes: dict = field(default_factory=dict)          # per case: anything else the report shows (a table, a path)
    quiet: bool = False

    def failed(self, case: str | None = None) -> list[Result]:
        return [r for r in self.results if not r.ok and not r.report_only and (case is None or r.case == case)]


RUN = Run()
VERIFYING = False          # set by arsnt verify: its workspaces are its own


def check(name: str, ok, detail: str = "") -> bool:
    RUN.results.append(Result(RUN.case, name, bool(ok), str(detail)))
    _say(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + str(detail) + ')') if detail else ''}")
    return bool(ok)


def _tolerance(ref: dict) -> str:
    if "rel" in ref:
        return f"±{ref['rel'] * 100:g} %"
    if "abs" in ref:
        return f"±{ref['abs']:g}{(' ' + ref['unit']) if ref.get('unit') else ''}"
    if "min" in ref or "max" in ref:
        return " ".join(x for x in (f"≥ {ref['min']:g}" if "min" in ref else "",
                                    f"≤ {ref['max']:g}" if "max" in ref else "") if x)
    return "exact"


def within(value: float, ref: dict) -> bool:
    if value is None:
        return False
    if "min" in ref or "max" in ref:
        return ref.get("min", -float("inf")) <= value <= ref.get("max", float("inf"))
    want = ref["value"]
    if "rel" in ref:
        return abs(value - want) <= ref["rel"] * max(abs(want), 1e-12)
    return abs(value - want) <= ref.get("abs", 0.0)


def measure(key: str, value: float | None, label: str, unit: str = "", *, report_only: bool = False) -> bool:
    """A number against its reference (references.json, under the active case). A key the file doesn't have is a
    FAIL that says so: every reference is written down, with its tolerance and why, before it counts."""
    ref = references().get(RUN.case, {}).get(key)
    v = None if value is None else float(value)
    if ref is None:
        r = Result(RUN.case, label, report_only, f"no reference for '{key}' in references.json", key, v, unit=unit,
                   report_only=report_only)
    else:
        ok = within(v, ref)                     # reported ones too: the report says when one has moved
        r = Result(RUN.case, label, ok, "", key, v, ref.get("value"), _tolerance(ref), ref.get("unit", unit),
                   ref.get("why", ""), report_only)
    RUN.results.append(r)
    shown = "—" if v is None else f"{v:.6g}"
    ref_s = "" if r.reference is None else f" vs {r.reference:.6g} {r.tolerance}"
    _say(f"  {('NOTE' if r.ok else 'MOVED') if report_only else 'PASS' if r.ok else 'FAIL'}  {label}: {shown} {r.unit}{ref_s}"
         f"{('  (' + r.detail + ')') if r.detail else ''}")
    return r.ok or report_only


def _say(line: str) -> None:
    if not RUN.quiet:
        print(line, flush=True)


def say(line: str = "") -> None:
    _say(line)


# ------------------------------------------------------------------ arsnt, as the engineer and the agents call it
def arsnt(*args, ok_codes=(0,), input: str | None = None, timeout: float | None = None) -> subprocess.CompletedProcess:
    """`arsnt <args>` with this Python (the installed package, from apt, pipx or a clone), in the active workspace."""
    r = subprocess.run([sys.executable, "-m", "arsnt.cli", *map(str, args)], capture_output=True, text=True,
                       input=input, timeout=timeout)
    if r.returncode not in ok_codes:
        _say(f"    arsnt {' '.join(map(str, args))} -> exit {r.returncode}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r


def init_study(cfg, name: str, requirement: str, *opts: str) -> Path:
    """A study started as the engineer starts it, `arsnt study init` (the agents' tools can't: #256); its folder."""
    r = arsnt("study", "init", name, "--requirement", requirement, *opts)
    if r.returncode != 0:
        raise RuntimeError(f"arsnt study init {name} failed: {(r.stdout + r.stderr).strip()[-300:]}")
    from ..core import db, studies
    con = db.connect(cfg.database)
    try:
        return Path(studies.status(con, name)["study"]["folder"])
    finally:
        con.close()


def last(r: subprocess.CompletedProcess) -> str:
    t = (r.stdout + r.stderr).strip().splitlines()
    return t[-1][:200] if t else ""


def json_out(r: subprocess.CompletedProcess) -> dict:
    """The JSON object a command printed (after any text it printed first)."""
    t = r.stdout
    i = t.index("{") if t.lstrip().startswith("{") else t.find("\n{") + 1
    return json.loads(t[i:])


def call(cfg, profile: str, tool: str, **kw):
    """One of the data server's tools, as the agent with that profile calls it."""
    from ..servers.data_server import DataService, wrap
    return wrap(DataService(profile, cfg), tool)(**kw)


# ------------------------------------------------------------------ the throwaway workspace
def workspace(ws: Path, *, verify: bool | None = None):
    """A new workspace for a case: `arsnt setup`, models approved when they pass their validator, and marked as
    verify's own ([verify] workspace = true: the only place an initial state is accepted on a reference match).
    Returns (cfg, con); ARSNT_CONFIG points at it from here on. verify: mark it (default: when arsnt verify runs;
    the testing/ scripts' workspaces aren't, so their initial states wait for a person)."""
    verify = VERIFYING if verify is None else verify
    ws = Path(ws).expanduser()
    if ws.exists() and any(ws.iterdir()):
        raise SystemExit(f"{ws} exists: pick a new folder")
    r = subprocess.run([sys.executable, "-m", "arsnt.cli", "setup", str(ws)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"arsnt setup {ws} failed:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    toml = ws / "arsnt.toml"
    text = toml.read_text().replace("auto_approve = false", "auto_approve = true")
    if verify:
        text += ("\n[verify]\n# a workspace arsnt verify made for itself: its initial states are accepted when they "
                 "match the reference\nworkspace = true\n")
    toml.write_text(text)
    os.environ["ARSNT_CONFIG"] = str(toml)
    from ..core import config, db
    cfg = config.load(toml)
    return cfg, db.connect(cfg.database)


def reference_accept(cfg, con, deck_id: int) -> bool:
    """TC-08's gate in verify's own workspace: the deck's initial state accepted when its fluids in place and pressure
    match the reference (references.json, the active case's init_* keys); each is a measured check."""
    from ..deck import init_review
    view, _ = init_review._view(cfg, con, deck_id)
    got = view.get("in_place") or {}
    refs = references().get(RUN.case, {})
    ok = True
    for k, label, unit in (("FOIP", "oil in place", "Sm3"), ("FGIP", "gas in place", "Sm3"),
                           ("FWIP", "water in place", "Sm3"), ("FPR", "average pressure", "bar")):
        if f"init_{k.lower()}" in refs:
            ok &= measure(f"init_{k.lower()}", got.get(k), f"initial state: {label}", unit)
    if not ok:
        check("the initial state is accepted on the reference match", False, "it doesn't match: not accepted")
        return False
    r = init_review.reference_accept(cfg, con, deck_id, refs)
    return check("the initial state is accepted on the reference match (verify's own workspace)", r.get("accepted"),
                 r.get("say", ""))


# ------------------------------------------------------------------ the environment a result names
def environment(samples_used: list[str]) -> dict:
    import platform

    from .. import __version__, samples
    from ..samples.catalog import BY_NAME

    def first_line(cmd: list[str]) -> str:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            return ((r.stdout or r.stderr).strip().splitlines() or [""])[0]
        except (OSError, subprocess.TimeoutExpired):
            return "not found"

    from ..core import config
    try:
        flow = config.load().flow_bin
    except Exception:  # noqa: BLE001 - no workspace yet: the flow on PATH
        flow = "flow"
    try:
        from importlib.metadata import version
        neqsim = version("neqsim")
    except Exception:  # noqa: BLE001
        neqsim = "not installed"
    osr = {}
    if Path("/etc/os-release").is_file():
        for ln in Path("/etc/os-release").read_text().splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                osr[k] = v.strip('"')
    from .. import wsl
    data = {}
    for name in samples_used:
        d = BY_NAME[name]
        st = samples.status(name)
        files = {f.path: f.sha256 for f in d.files}
        ref = samples.reference()
        files.update({rel: ref.get(rel, "") for rel in d.derived})
        data[name] = {"state": st["state"], "changed": st["changed"], "missing": st["missing"], "files": files}
        if d.kind == "git":
            data[name]["commit"] = d.git["commit"]
    return {"arsnt": __version__, "commit": _git_commit(), "flow": first_line([flow, "--version"]),
            "neqsim": neqsim, "python": platform.python_version(),
            "os": osr.get("PRETTY_NAME") or platform.platform(), "kernel": platform.release(),
            "wsl": wsl.is_wsl(), "machine": platform.machine(), "samples_folder": str(samples.root()),
            "samples": data, "date": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def _git_commit() -> str | None:
    """The commit, when ARSNT runs from a clone (a release's report names its version)."""
    here = Path(__file__).resolve().parents[2]
    if not (here / ".git").exists() or not shutil.which("git"):
        return None
    r = subprocess.run(["git", "-C", str(here), "describe", "--tags", "--match", "v*", "--always", "--dirty"], capture_output=True,
                       text=True)
    return r.stdout.strip() or None
