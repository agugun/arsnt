"""`arsnt workspace create|update`: the agents' workspace in one command.

create  a new workspace: the files Claude Code needs (arsnt setup), the options below, the default workspace
        link, the shell variables ($ARSWS and its folders), then the doctor check and hello (the end-to-end check)
update  after an upgrade (tools/upgrade.sh): refresh the agents, skills, MCP servers and CLAUDE.md, keep arsnt.toml, the database
        and the data; the shell variables are added or refreshed; then the doctor check. With no folder, the
        current workspace: $ARSWS, else the default workspace
switch  make another workspace current: the default workspace link and $ARSWS point to it
show    the current workspace, and where $ARSWS, the startup file and the default link point
list    every workspace this machine knows (made or updated here, or pointed to): current, missing, studies
remove  forget a workspace; --delete also deletes its folder (typed confirmation); never the current one

Known workspaces are kept in ~/.config/arsnt/workspaces.json.

tools/create_workspace.sh calls these (it activates the repo's environment first).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from pathlib import Path

from .core.errors import INVALID_INPUT, ToolError

DEFAULT_WS = "~/ars-agents"
USER_CONFIG = Path("~/.config/arsnt/arsnt.toml")
LEGACY_CONFIG = Path("~/.config/opmagent/opmagent.toml")    # 0.3 (opmagent): its default link and workspaces.json
# The shell variables were $OPWS... before 1.0 (#263). The marker lines keep their 0.3 (opmagent) text, and the block
# keeps an `export OPWS=` line: an older install (arsnt mode user) rewrites the block only between these lines, and
# only when it finds that export (without it, it would add a second block).
WS_BEGIN = "# >>> opmagent workspace (tools/create_workspace.sh) >>>"
WS_END = "# <<< opmagent workspace <<<"
WS_FOLDERS = (("ARSWS_INBOX", "inbox", "files for the data manager"),
              ("ARSWS_STUDIES", "studies", "one folder per study, its inbox inside"),
              ("ARSWS_QC", "qc", "QC reports"),
              ("ARSWS_RUNS", "runs", "simulation runs"),
              ("ARSWS_DECKS", "decks", "built decks"))


def env_ws() -> str | None:
    """$ARSWS in this shell, else $OPWS (its name before 1.0, in a shell not reopened since)."""
    return os.environ.get("ARSWS") or os.environ.get("OPWS")


def ok(msg: str, out=print) -> None:
    out(f"ok   {msg}")


def note(msg: str, out=print) -> None:
    out(f"     {msg}")


def _setup(ws: Path, out=print, clients: list[str] | None = None) -> dict:
    """The workspace's files (arsnt setup): config kept if there, database and file store made."""
    from .core import config as cfgmod
    from .core import db as dbmod
    from .setup import write_workspace
    r = write_workspace(ws, clients=clients)
    cfg = cfgmod.load(r["config"])
    if not cfg.database.exists():
        dbmod.init_db(cfg.database)
    for sub in ("inbox", "models", "decks", "qc", "debug", "runs", "imports"):
        (cfg.file_store / sub).mkdir(parents=True, exist_ok=True)
    ok(f"config {r['config']}, database {cfg.database}", out)
    ok(f"MCP servers ({len(r['servers'])}) in .mcp.json; agents and skills in .claude/; rules in CLAUDE.md", out)
    from .clients import NAMES
    if r["clients"][1:]:
        ok("also for " + ", ".join(NAMES[c] for c in r["clients"][1:]) + ": their servers and agents, skills in "
           ".agents/skills/, rules in AGENTS.md", out)
    return {"toml": Path(r["config"])}


def _set_toml(toml: Path, pattern: str, line: str) -> None:
    text = toml.read_text()
    new, n = re.subn(pattern, line, text, count=1, flags=re.M)
    toml.write_text(new if n else text)


def approve_servers(ws: Path) -> tuple[list[str], list[str]]:
    """Pre-approve the workspace's MCP servers for Claude Code (.claude/settings.local.json), so it doesn't ask about
    each one at its first start (#287): setup wrote them, and never the reviewer's. A server you declined
    (disabledMcpjsonServers) stays declined. Returns (approved, declined)."""
    servers = sorted(json.loads((ws / ".mcp.json").read_text())["mcpServers"])
    p = ws / ".claude" / "settings.local.json"
    s = json.loads(p.read_text()) if p.exists() else {}
    declined = set(s.get("disabledMcpjsonServers") or [])
    approve = [x for x in servers if x not in declined]
    s["enabledMcpjsonServers"] = sorted(set(s.get("enabledMcpjsonServers") or []) | set(approve))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s, indent=2) + "\n")
    return approve, sorted(declined & set(servers))


def _approve(ws: Path, out=print) -> None:
    approved, declined = approve_servers(ws)
    ok(f"MCP servers approved for Claude Code: {', '.join(approved)}", out)
    if declined:
        note(f"declined in Claude Code, left so: {', '.join(declined)} (see arsnt doctor to turn them back on)", out)


def make_default(toml: Path, out=print) -> None:
    link = USER_CONFIG.expanduser()
    if not link.exists() and not link.is_symlink():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(toml)
        ok(f"default workspace: {link} -> {toml} (arsnt works on it from any folder)", out)
    else:
        note(f"default workspace unchanged: {link} -> {link.resolve()}", out)
        note(f"(to make this one the default: ln -sf {toml} {link})", out)


# ---------------------------------------------------------------- $ARSWS and its folders in the shell
def startup_file() -> Path:
    rc = os.environ.get("ARSWS_RC") or os.environ.get("OPWS_RC")
    if rc:
        return Path(rc).expanduser()
    shell = Path(os.environ.get("SHELL", "bash")).name
    return Path.home() / (".zshrc" if shell == "zsh" else ".bashrc")


def ws_block(ws: Path, files: Path) -> str:
    f = str(files)
    if f.startswith(str(ws) + os.sep):
        f = "$ARSWS" + f[len(str(ws)):]
    lines = [WS_BEGIN, f'export ARSWS="{ws}"', f'export ARSWS_FILES="{f}"']
    for var, sub, what in WS_FOLDERS:
        export = 'export %s="$ARSWS_FILES/%s"' % (var, sub)
        lines.append(f"{export:<46}# {what}")
    lines += ["# the name before 1.0, for older installs and habits", f'export OPWS="{ws}"']
    return "\n".join(lines + [WS_END]) + "\n"


def _rc_ws(rc: Path) -> tuple[str, str | None]:
    """The startup file's text and the workspace it sets: the last `export ARSWS=`, else the last `export OPWS=`
    (a startup file written before 1.0)."""
    text = rc.read_text() if rc.is_file() else ""
    found = {}
    for line in text.splitlines():
        m = re.match(r'^export (ARSWS|OPWS)="?([^"]*)"?\s*$', line.strip())
        if m:
            found[m.group(1)] = m.group(2)
    return text, found.get("ARSWS") or found.get("OPWS")


def register_ws(ws: Path, files: Path, out=print, switch: bool = False) -> str:
    """Write the ARSWS block to the shell's startup file. Returns what happened: added, refreshed, switched,
    elsewhere, by_hand. The block between the marker lines is ours and is rewritten (a block from before 1.0, with
    $OPWS, becomes the new one); an ARSWS (or OPWS) set by hand outside the markers is left as it is, and so is one
    pointing to another workspace unless `switch`."""
    rc = startup_file()
    text, current = _rc_ws(rc)
    names = ", ".join(v for v, _, _ in WS_FOLDERS)
    ours = WS_BEGIN in text.splitlines()
    if current and current != str(ws) and not (switch and ours):
        if switch:
            note(f"ARSWS unchanged: {rc} sets it by hand to {current}; edit that line to {ws}", out)
        else:
            note(f"ARSWS unchanged: {rc} sets it to {current} (to make this one current: arsnt workspace switch "
                 f"{ws})", out)
        return "elsewhere"
    if current and not ours:
        ok(f"ARSWS={ws} (set in {rc} by hand; the folder variables are not added)", out)
        return "by_hand"
    block = ws_block(ws, files)
    if current:
        kept, skip = [], False
        for line in text.splitlines(keepends=True):
            if line.rstrip("\n") == WS_BEGIN:
                skip = True
            if not skip:
                kept.append(line)
            if line.rstrip("\n") == WS_END:
                skip = False
        rc.write_text("".join(kept) + block)
        if current != str(ws):
            ok(f"ARSWS={ws} (was {current}) and its folders in {rc}: open a new terminal (or: source {rc})", out)
            return "switched"
        ok(f"ARSWS={ws} and its folders ({names}) in {rc}", out)
        return "refreshed"
    rc.parent.mkdir(parents=True, exist_ok=True)
    rc.write_text(text + ("\n" if text and not text.endswith("\n\n") else "") + block)
    ok(f"ARSWS={ws} and its folders ({names}) added to {rc}:", out)
    note(f"open a new terminal (or: source {rc}), then e.g. cd $ARSWS, ls $ARSWS_RUNS", out)
    return "added"


# ---------------------------------------------------------------- which workspace is current
def default_link() -> Path:
    return USER_CONFIG.expanduser()


def ws_config(ws: Path) -> Path:
    """A workspace's config: arsnt.toml, or the opmagent.toml of a 0.3 workspace not updated yet."""
    new = Path(ws) / "arsnt.toml"
    old = Path(ws) / "opmagent.toml"
    return old if not new.is_file() and old.is_file() else new


def current_workspace() -> tuple[Path | None, str]:
    """The current workspace and where it comes from: $ARSWS (this shell; or $OPWS, its name before 1.0), else the
    default workspace (~/.config/arsnt/arsnt.toml), else the ARSWS the shell's startup file sets, else none."""
    env = env_ws()
    if env and ws_config(Path(env).expanduser()).is_file():
        return Path(env).expanduser().resolve(), "$ARSWS" if os.environ.get("ARSWS") else "$OPWS"
    for link in (default_link(), LEGACY_CONFIG.expanduser()):
        if link.is_file():
            return link.resolve().parent, f"the default workspace ({link})"
    rc = startup_file()
    _, rc_ws = _rc_ws(rc)            # a shell that didn't read the startup file (a script, an agent's command)
    if rc_ws and ws_config(Path(rc_ws).expanduser()).is_file():
        return Path(rc_ws).expanduser().resolve(), f"ARSWS in {rc}"
    return None, "none"


def _resolve(ws: str | Path | None) -> Path:
    if ws is not None:
        return Path(ws).expanduser().resolve()
    cur, _ = current_workspace()
    if cur is None:
        raise ToolError(INVALID_INPUT, "no current workspace: $ARSWS isn't set and there is no default workspace; name "
                                       "the folder, or create one (arsnt workspace create)")
    return cur


def switch(ws: str | Path, *, out=print) -> dict:
    """Make another workspace the current one: the default workspace link and $ARSWS (in the startup file) point to
    it. The open shell keeps its old $ARSWS until it reads the startup file again."""
    ws = Path(ws).expanduser().resolve()
    toml = ws_config(ws)
    if not toml.is_file():
        raise ToolError(INVALID_INPUT, f"{ws} has no arsnt.toml: not a workspace")
    link = default_link()
    if link.exists() and not link.is_symlink():
        raise ToolError(INVALID_INPUT, f"{link} is a file, not a link to a workspace: move it aside, then switch")
    was = link.resolve().parent if link.is_symlink() and link.exists() else None
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink():
        link.unlink()
    link.symlink_to(toml)
    ok(f"default workspace: {link} -> {toml}" + (f" (was {was})" if was and was != ws else ""), out)
    from .core import config as cfgmod
    shell = register_ws(ws, cfgmod.load(toml).file_store, out, switch=True)
    here = env_ws()
    if shell in ("added", "switched") and here and Path(here).expanduser().resolve() != ws:
        note(f"this terminal still has the old $ARSWS ({here}): run `source {startup_file()}` or open a new one", out)
    remember(ws)
    return {"ok": True, "workspace": str(ws), "was": str(was) if was else None, "shell": shell}


def show(*, out=print) -> dict:
    """The current workspace, and what each source says: $ARSWS in this shell, the startup file, the default link."""
    cur, src = current_workspace()
    rc = startup_file()
    _, rc_ws = _rc_ws(rc)
    link = default_link()
    linked = str(link.resolve().parent) if link.is_file() else None
    out(f"Current workspace: {cur or 'none'}" + (f"  (from {src})" if cur else ""))
    out(f"  $ARSWS here     {env_ws() or '(not set)'}")
    out(f"  {rc}  {rc_ws or '(no ARSWS)'}")
    out(f"  default link    {linked or '(none)'}  ({link})")
    agree = {str(x) for x in (env_ws() and str(Path(env_ws()).resolve()), rc_ws, linked) if x}
    if len(agree) > 1:
        out("  They differ: arsnt uses the default link (or ARSNT_CONFIG); `arsnt workspace switch <folder>` "
            "sets both, then open a new terminal.")
    return {"workspace": str(cur) if cur else None, "source": src, "arsws": env_ws(), "rc": rc_ws,
            "default": linked}


# ---------------------------------------------------------------- known workspaces: list, remove
def registry() -> Path:
    return default_link().parent / "workspaces.json"


def _registered() -> list[str]:
    """The known workspaces: this registry's, then those a 0.3 install recorded (~/.config/opmagent)."""
    found = []
    for p in (registry(), LEGACY_CONFIG.expanduser().parent / "workspaces.json"):
        try:
            found += [str(x) for x in json.loads(p.read_text()).get("workspaces", [])]
        except (OSError, ValueError):
            pass
    return list(dict.fromkeys(found))


def _save(paths: list[str]) -> None:
    p = registry()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"workspaces": list(dict.fromkeys(paths))}, indent=2) + "\n")


def remember(ws: Path) -> None:
    """Add a workspace to the known ones (create, update and switch do)."""
    paths = _registered()
    if str(ws) not in paths:
        _save(paths + [str(ws)])


def known() -> list[Path]:
    """The known workspaces, plus any the default link, $ARSWS or the startup file point to."""
    paths = _registered()
    link = default_link()
    if link.is_symlink():
        paths.append(str(Path(os.readlink(link)).parent))
    for p in (env_ws(), _rc_ws(startup_file())[1]):
        if p:
            paths.append(str(Path(p).expanduser().resolve()))
    return [Path(p) for p in dict.fromkeys(paths)]


def _studies(ws: Path) -> int | None:
    """How many studies its database holds (None if it can't be read)."""
    try:
        from .core import config as cfgmod
        db = cfgmod.load(ws_config(ws)).database
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            return con.execute("SELECT COUNT(*) FROM studies").fetchone()[0]
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return None


def list_workspaces(*, out=print) -> list[dict]:
    cur, _ = current_workspace()
    rows = []
    for ws in known():
        there = ws_config(ws).is_file()
        n = _studies(ws) if there else None
        rows.append({"workspace": str(ws), "current": ws == cur, "exists": there, "studies": n})
    if not rows:
        out("No workspaces known yet: arsnt workspace create <folder>")
        return rows
    out(f"{len(rows)} workspace(s); * is the current one")
    for r in rows:
        state = ("missing (folder gone: arsnt workspace remove " + r["workspace"] + " forgets it)"
                 if not r["exists"] else f"{r['studies']} studies" if r["studies"] is not None else "")
        out(f"  {'*' if r['current'] else ' '} {r['workspace']}  {state}".rstrip())
    return rows


def remove(ws: str | Path, *, delete: bool = False, confirm: str | None = None, out=print) -> dict:
    """Forget a workspace; with delete, also delete its folder (database, data, runs), confirmed by typing its folder
    name. Never the current workspace: switch to another one first."""
    ws = Path(ws).expanduser().resolve()
    cur, _ = current_workspace()
    if cur is not None and ws == cur:
        raise ToolError(INVALID_INPUT, f"{ws} is the current workspace: switch to another first (arsnt workspace "
                                       "switch <folder>)")
    there = ws.exists()
    if delete and there:
        if not ws_config(ws).is_file():
            raise ToolError(INVALID_INPUT, f"{ws} has no arsnt.toml: not a workspace, so it isn't deleted")
        if (confirm or "").strip() != ws.name:
            raise ToolError(INVALID_INPUT, f"type the folder name, {ws.name}, to confirm deleting {ws}")
    if str(ws) not in _registered() and ws not in known():
        raise ToolError(INVALID_INPUT, f"{ws} isn't a known workspace (arsnt workspace list)")
    _save([p for p in _registered() if p != str(ws)])
    link = default_link()
    if link.is_symlink() and Path(os.readlink(link)).parent == ws:
        link.unlink()                    # a default link to it would point nowhere (not the current: it's missing)
        note(f"removed the default workspace link {link}, which pointed to it", out)
    deleted = False
    if delete and there:
        shutil.rmtree(ws)
        deleted = True
        ok(f"deleted {ws} (its database, data and runs)", out)
    ok(f"forgot {ws}" + ("" if deleted or not there else " (the folder is kept: --delete deletes it)"), out)
    return {"ok": True, "workspace": str(ws), "deleted": deleted}


# ---------------------------------------------------------------- the checks
def _doctor(toml: Path, ws: Path) -> None:
    from argparse import Namespace
    from .cli import cmd_doctor
    try:
        cmd_doctor(Namespace(config=str(toml), workspace=str(ws), deep=False, verbose=False, json=False,
                             client=None))
    except SystemExit:
        pass


def _step(title: str, out=print) -> None:
    out(f"\n== {title}")


# ---------------------------------------------------------------- create / update
def create(ws: str | Path = DEFAULT_WS, *, auto_approve: bool = False, resinsight: str | None = None,
           approve: bool = True, default: bool = True, arsws: bool = True, hello: bool = True,
           doctor: bool = True, clients: list[str] | None = None, out=print) -> dict:
    ws = Path(ws).expanduser().resolve()
    if ws.exists() and any(ws.iterdir()):
        raise ToolError(INVALID_INPUT, f"{ws} already exists and isn't empty: move it aside (e.g. mv {ws} {ws}.old) "
                                       "or pick another folder, or update it (arsnt workspace update)")
    if resinsight and not os.access(resinsight, os.X_OK):
        raise ToolError(INVALID_INPUT, f"--resinsight {resinsight} isn't an executable")
    _step(f"Workspace: {ws}", out)
    toml = _setup(ws, out, clients)["toml"]
    if auto_approve:
        _set_toml(toml, r"^auto_approve = false", "auto_approve = true")
        ok("auto-approve on: models that pass their validator are approved, recorded as 'auto (approval disabled)'", out)
    if resinsight:
        _set_toml(toml, r"^#? *resinsight_bin = .*", f'resinsight_bin = "{resinsight}"')
        ok(f"ResInsight: {resinsight}", out)
    if approve:
        _approve(ws, out)
    if default:
        make_default(toml, out)
    from .core import config as cfgmod
    cfg = cfgmod.load(toml)
    shell = register_ws(ws, cfg.file_store, out) if arsws else "skipped"
    os.environ["ARSNT_CONFIG"] = str(toml)
    if doctor:
        _step("Check (arsnt doctor)", out)
        _doctor(toml, ws)
        if not approve:
            note('(agents warn "server not approved" until Claude Code approves them: it asks once per server at', out)
            note(f" its first start in {ws}; leave out --no-approve-servers to approve them now)", out)
    hello_ok = None
    if hello:
        _step("End-to-end check (arsnt hello)", out)
        from .hello.run import hello as run_hello
        r = run_hello(cfg, log=lambda line: out(line) if re.match(r"^\[(pass|FAIL|wait)\]", str(line)) else None)
        hello_ok = bool(r.get("ok"))
        if auto_approve:
            ok("hello ran to the end (auto-approve)", out)
        else:
            out("     The four hello models wait for your review. Approve them yourself (you type 'approve'), then run "
                "hello again;\n     it stops once more at the deck's initial state, which you accept the same way "
                "before hello runs it:\n"
                f"       cd {ws} && arsnt review approve-hello && arsnt hello      # models approved; the deck "
                "initialises\n"
                "       arsnt review approve-hello && arsnt hello                 # initial state accepted; the "
                "deck runs")
    from .clients import NAMES, OPEN, installed
    others = "".join(f"\n  {OPEN[c].format(ws=ws):<38}# {NAMES[c]}" for c in installed(ws) if c != "claude")
    out(f"\nWorkspace ready: {ws}\n"
        f"  cd {ws} && claude                      # start Claude Code here: the agents, skills and MCP servers are "
        "picked up\n"
        "  /agents                               # check: each agent sees only its own servers\n"
        f"  /opm-doctor                           # or: arsnt doctor (in the workspace){others}\n"
        f"Reviewer (approve / reject): add the server in {ws}/reviewer-mcp.json to YOUR OWN client only, never to this "
        "workspace:\n"
        "  claude mcp add-json opm-reviewer '<the opm-reviewer entry of reviewer-mcp.json>'   (in a session you use "
        "yourself)")
    remember(ws)
    return {"ok": True, "workspace": str(ws), "config": str(toml), "shell": shell, "hello_ok": hello_ok}


def servers_install(ws: Path) -> Path | None:
    """The install a workspace's MCP servers run: <install> of <install>/.venv/bin/arsnt-* in .mcp.json, or the
    virtual environment itself for a package install (<venv>/bin/arsnt-*, pipx's or uv's)."""
    try:
        servers = json.loads((ws / ".mcp.json").read_text()).get("mcpServers", {})
    except (OSError, ValueError):
        return None
    for spec in servers.values():
        cmd = Path(spec.get("command", ""))
        if cmd.parent.name == "bin" and cmd.parent.parent.name == ".venv":
            return cmd.parent.parent.parent.resolve()
        if cmd.parent.name == "bin" and (cmd.parent.parent / "pyvenv.cfg").exists():
            return cmd.parent.parent.resolve()
    return None


def update(ws: str | Path | None = None, *, arsws: bool = True, approve: bool = True, doctor: bool = True,
           clients: list[str] | None = None, out=print) -> dict:
    """Refresh a workspace; with no folder, the current one ($ARSWS, else the default workspace)."""
    ws = _resolve(ws)
    toml = ws_config(ws)
    if not toml.is_file():
        raise ToolError(INVALID_INPUT, f"{ws} has no arsnt.toml: not a workspace (create it: arsnt workspace "
                                       "create)")
    _step(f"Update workspace: {ws}", out)
    was = servers_install(ws)
    if toml.name == "opmagent.toml":
        ok("opmagent.toml renamed arsnt.toml (the old name stays, a link to it)", out)
    toml = _setup(ws, out, clients)["toml"]          # keeps arsnt.toml, and so the database and the data
    now = servers_install(ws)
    if was and now and was != now:
        note(f"its MCP servers ran {was}; now {now} (this arsnt). `arsnt mode` switches user and dev modes "
             "without moving workspaces between installs", out)
    from .core import config as cfgmod
    cfg = cfgmod.load(toml)
    shell = register_ws(ws, cfg.file_store, out) if arsws else "skipped"
    if approve:
        _approve(ws, out)
    os.environ["ARSNT_CONFIG"] = str(toml)
    if doctor:
        _step("Check (arsnt doctor)", out)
        _doctor(toml, ws)
    out(f"\nWorkspace updated: {ws} (agents, skills, MCP servers, CLAUDE.md; arsnt.toml and the data kept).\n"
        "Restart Claude Code in it so the agents pick up the new skills and tools.")
    remember(ws)
    return {"ok": True, "workspace": str(ws), "config": str(toml), "shell": shell}
