#!/usr/bin/env python3
"""arsnt on PATH: runs the right install's arsnt, and switches between the user mode and the developer mode.

Two installs side by side, each with its own workspace:

  user  the latest release, workspace ~/ars-agents: the apt package (/opt/arsnt), or the package from PyPI in a
        virtual environment (default ~/arsnt/.venv; or the one `pipx install arsnt` or `uv tool install arsnt`
        made), or, as before 0.7, a checkout of a vX.Y.Z tag at ~/arsnt
  dev   your development clone (main or a feature branch), workspace ~/ars-agents-dev

`arsnt <command>` runs <command> with the install of the workspace you are in (the one its MCP servers run), else
with the active mode's install. A switch moves the active mode, the current workspace (the default workspace link
and $ARSWS) and `opmagent` on PATH (the 0.3 name) together. Each mode keeps its own database, so a development schema
never touches the release's data.

  arsnt mode                  which mode is on, and both installs and workspaces
  arsnt mode user             switch to the latest release (installs it from PyPI and makes its workspace the
                              first time)
  arsnt mode dev              switch to the development clone
  arsnt mode upgrade          the user install to the newest release (VERSION=X.Y.Z for a given one) and refresh
                              its workspace: apt (sudo) for the apt package, pip, pipx or uv for a PyPI package,
                              tools/upgrade.sh for a checkout; never touches the dev install
  arsnt mode sync             the dev install's dependencies and the dev workspace's agents and skills, from the
                              working tree (after a git pull, or after editing skills or agents)
  arsnt mode set <key> <path> user-dir, user-workspace, dev-dir or dev-workspace

Settings: ~/.config/arsnt/modes.json. Standalone (Python standard library only), so it runs installs of any version,
including 0.3 (whose command was `opmagent`); tools/install.sh copies it to ~/.local/bin/arsnt. It ships in the
package as arsnt/launcher.py (tools/arsnt links to it), so `arsnt mode` works from a package install too.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

RELEASE_GET = "https://github.com/agugun/arsnt/releases/latest/download/get.sh"
PACKAGE = "arsnt[geo,opm]"
APT_INSTALL = Path(os.environ.get("ARSNT_APT_PREFIX", "/opt/arsnt"))   # the apt package's install (#140): a venv
                                                                      # with its own Python (the tests move it)                             # what a user install holds: the package with every agent's extras
MODES = ("user", "dev")
KEYS = {"user-dir": ("user", "dir"), "user-workspace": ("user", "workspace"),
        "dev-dir": ("dev", "dir"), "dev-workspace": ("dev", "workspace")}
CONFIG_NAMES = ("arsnt.toml", "opmagent.toml")         # a 0.3 workspace has opmagent.toml


class Fail(Exception):
    pass


def home() -> Path:
    return Path(os.path.expanduser("~"))


def config_dir() -> Path:
    return home() / ".config" / "arsnt"


def legacy_config_dir() -> Path:
    return home() / ".config" / "opmagent"


def settings_path() -> Path:
    return config_dir() / "modes.json"


def bin_link() -> Path:
    """`opmagent` on PATH, kept pointing at the active mode's install for 0.3 habits and scripts."""
    return home() / ".local" / "bin" / "opmagent"


def say(msg: str) -> None:
    print(msg, flush=True)


def ok(msg: str) -> None:
    say(f"\033[32mok\033[0m   {msg}")


def warn(msg: str) -> None:
    say(f"\033[33mwarn\033[0m {msg}")


def step(msg: str) -> None:
    say(f"\n\033[1m== {msg}\033[0m")


# ------------------------------------------------------------------ what is installed where
# get.sh and `arsnt mode` (cli._mode) take a launcher with venv_bin for one that knows package installs (#222).
def venv_bin(install: Path) -> Path:
    """The install's scripts: <checkout>/.venv/bin for a clone (and a user install made by `arsnt mode user`),
    <venv>/bin for a bare virtual environment (pipx's, uv's)."""
    if not (install / ".venv").is_dir() and (install / "bin").is_dir():
        return install / "bin"
    return install / ".venv" / "bin"


def install_of(cmd: Path) -> Path | None:
    """The install a script in a virtual environment belongs to: <install> of <install>/.venv/bin/<script>, or the
    venv itself for a bare one (<venv>/bin/<script> with a pyvenv.cfg), else None."""
    if cmd.parent.name != "bin":
        return None
    venv = cmd.parent.parent
    if venv.name == ".venv":
        return venv.parent
    return venv if (venv / "pyvenv.cfg").exists() else None


def is_package(install: Path) -> bool:
    """An install of the package, with no checkout behind it (pip, pipx or uv, not `pip install -e`)."""
    return not (install / ".git").exists() and not (install / "tools").is_dir()


def exe_of(install: Path) -> Path:
    """The install's command: arsnt, or opmagent for 0.3 (whose checkout has the opmagent package; a venv taken
    back to 0.3 can still hold a stale arsnt script)."""
    b = venv_bin(install)
    return b / "opmagent" if is_legacy(install) else b / "arsnt"


def installed(install: Path) -> bool:
    return exe_of(install).exists()


def is_legacy(install: Path) -> bool:
    """A 0.3 install: the command is opmagent (its checkout has the opmagent package, or its venv no arsnt)."""
    return (install / "opmagent").is_dir() or not (venv_bin(install) / "arsnt").exists()


def ws_config(ws: Path) -> Path | None:
    for n in CONFIG_NAMES:
        if (ws / n).is_file():
            return ws / n
    return None


def bound_install(ws: Path) -> Path | None:
    """The install a workspace's MCP servers run (from .mcp.json: <install>/.venv/bin/<server>, or <venv>/bin/<server>
    for a package install), or None."""
    try:
        servers = json.loads((ws / ".mcp.json").read_text()).get("mcpServers", {})
    except (OSError, ValueError):
        return None
    for spec in servers.values():
        found = install_of(Path(spec.get("command", "")))
        if found is not None:
            return found
    return None


def workspace_here(start: Path) -> Path | None:
    """The workspace the folder is in (it or a parent has a config and .mcp.json)."""
    for d in (start, *start.parents):
        if ws_config(d) and (d / ".mcp.json").is_file():
            return d
    return None


def version_of(install: Path) -> str | None:
    if not installed(install):
        return None
    try:
        r = subprocess.run([str(exe_of(install)), "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return " ".join(r.stdout.split()) or None


def is_release_checkout(install: Path) -> bool:
    r = subprocess.run(["git", "-C", str(install), "describe", "--tags", "--exact-match",
                        "--match", "v[0-9]*.[0-9]*.[0-9]*"], capture_output=True, text=True)
    branch = subprocess.run(["git", "-C", str(install), "symbolic-ref", "-q", "HEAD"], capture_output=True)
    return r.returncode == 0 and branch.returncode != 0


def known_workspaces() -> list[Path]:
    found = []
    for d in (config_dir(), legacy_config_dir()):
        try:
            found += json.loads((d / "workspaces.json").read_text()).get("workspaces", [])
        except (OSError, ValueError):
            pass
    return [Path(p) for p in dict.fromkeys(found)]


def default_link(install: Path | None = None) -> Path:
    """The default workspace link the install writes: ~/.config/arsnt/arsnt.toml, or 0.3's opmagent one."""
    if install is not None and is_legacy(install):
        return legacy_config_dir() / "opmagent.toml"
    return config_dir() / "arsnt.toml"


def current_workspace(install: Path | None = None) -> Path | None:
    """The default workspace: the link this install writes (a 0.4 one falls back to the 0.3 link until it writes
    its own), or with no install either link."""
    old = legacy_config_dir() / "opmagent.toml"
    links = [old] if install is not None and is_legacy(install) else [default_link(), old]
    for link in links:
        if link.is_symlink() and link.exists():
            return link.resolve().parent
    return None


def link_target(link: Path) -> Path | None:
    if not link.is_symlink():
        return None
    t = Path(os.readlink(link))
    return t if t.is_absolute() else link.parent / t


def tool_venvs() -> list[Path]:
    """Where `pipx install arsnt` and `uv tool install arsnt` put the package's virtual environment."""
    data = Path(os.environ.get("XDG_DATA_HOME") or home() / ".local" / "share")
    pipx = Path(os.environ["PIPX_HOME"]) if os.environ.get("PIPX_HOME") else data / "pipx"
    uv = Path(os.environ["UV_TOOL_DIR"]) if os.environ.get("UV_TOOL_DIR") else data / "uv" / "tools"
    return [pipx / "venvs" / "arsnt", uv / "arsnt"]


def tool_of(install: Path) -> str | None:
    """'apt', 'pipx' or 'uv' when the install is one that tool made (it upgrades it), else None."""
    pipx, uv = tool_venvs()
    r = install.resolve()
    if r == APT_INSTALL.resolve():
        return "apt"
    return "pipx" if r == pipx.resolve() else "uv" if r == uv.resolve() else None


def wanted_version() -> str | None:
    """VERSION=X.Y.Z (or vX.Y.Z, as tools/upgrade.sh takes it): the release to install, else the newest."""
    v = os.environ.get("VERSION", "").strip()
    return v[1:] if v.startswith("v") else v or None


def package_install(install: Path) -> None:
    """Install or upgrade the package from PyPI in the install's virtual environment (made if missing, as
    <install>/.venv), with pipx or uv when they made it."""
    v = wanted_version()
    spec = f"{PACKAGE}=={v}" if v else PACKAGE
    tool = tool_of(install)
    if tool == "apt":                                    # the newest the apt source has (VERSION: that release)
        run(["sudo", "apt-get", "update", "-q"])
        run(["sudo", "apt-get", "install", "-y", "--only-upgrade", f"arsnt={v}" if v else "arsnt"])
    elif tool == "pipx":
        run(["pipx", "install", "--force", spec])
    elif tool == "uv":
        run(["uv", "tool", "install", "--force", spec])
    else:
        venv = venv_bin(install).parent
        if not (venv / "bin" / "python").exists():
            run([sys.executable, "-m", "venv", venv])
        run([venv / "bin" / "python", "-m", "pip", "install", "-q", "--upgrade", "pip"])
        run([venv / "bin" / "python", "-m", "pip", "install", "-q", "--upgrade", spec])


# ------------------------------------------------------------------ settings
def guess() -> dict:
    """First run: the dev clone is the install behind `opmagent` on PATH (or ~/repo/arsnt) when it isn't a release
    checkout; each mode's workspace is a known workspace already running that install, else the default."""
    h = home()
    dev_dir = None
    target = link_target(bin_link())
    if target is not None:
        cand = install_of(target)                            # <install>/.venv/bin/opmagent
        if cand is not None and (cand / ".git").exists() and not is_release_checkout(cand):
            dev_dir = cand
    if dev_dir is None:
        dev_dir = h / "repo" / "arsnt"
    user_dir = h / "arsnt"
    if not installed(user_dir):                              # the apt package, or a package install by pipx or uv
        for venv in (APT_INSTALL, *tool_venvs()):
            if installed(venv):
                user_dir = venv
                break
    s = {"mode": None, "user": {"dir": str(user_dir), "workspace": None}, "dev": {"dir": str(dev_dir), "workspace": None}}
    for ws in known_workspaces():
        b = bound_install(ws)
        for m in MODES:
            if b and s[m]["workspace"] is None and b.resolve() == Path(s[m]["dir"]).resolve():
                s[m]["workspace"] = str(ws)
    taken = {s[m]["workspace"] for m in MODES}
    if s["user"]["workspace"] is None:
        s["user"]["workspace"] = str(h / ("ars-agents" if str(h / "ars-agents") not in taken else "ars-agents-user"))
    if s["dev"]["workspace"] is None:
        s["dev"]["workspace"] = str(h / "ars-agents-dev")
    cur = current_workspace()
    for m in MODES:
        if cur and str(cur) == s[m]["workspace"]:
            s["mode"] = m
    return s


def load() -> dict:
    for p in (settings_path(), legacy_config_dir() / "modes.json"):    # modes.json was in ~/.config/opmagent
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            pass
    return guess()


def save(s: dict) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s, indent=2) + "\n")
    old = legacy_config_dir() / "modes.json"
    if old.exists():
        old.unlink()


def paths(s: dict, mode: str) -> tuple[Path, Path]:
    return Path(s[mode]["dir"]).expanduser(), Path(s[mode]["workspace"]).expanduser()


# ------------------------------------------------------------------ actions
def run(cmd: list, env: dict | None = None) -> None:
    e = dict(os.environ, **(env or {}))
    if subprocess.run([str(c) for c in cmd], env=e).returncode != 0:
        raise Fail(f"failed: {' '.join(str(c) for c in cmd)}")


def quiet_env(release: bool) -> dict:
    """tools/install.sh without apt, the open decks or ResInsight, unless set (to 0 to run them). A release's
    install.sh may predate the mode guard, so it gets NO_LINK (arsnt sets the link); the dev clone's keeps the link
    on the active mode itself, and refreshes ~/.local/bin/arsnt."""
    env = {"NO_LINK": "1"} if release else {}
    for v in ("SKIP_APT", "SKIP_DATA", "SKIP_RESINSIGHT"):
        env[v] = os.environ.get(v, "1")
    return {k: v for k, v in env.items() if v != "0"}


def ensure_install(s: dict, mode: str) -> Path:
    d, _ = paths(s, mode)
    if installed(d):
        return d
    env = quiet_env(release=mode == "user")
    if mode == "user":
        step(f"User install: the latest release into {d}")
        try:
            package_install(d)
            return d
        except Fail as e:
            if (d / ".venv").exists() and not installed(d):
                import shutil
                shutil.rmtree(d / ".venv")
                if not any(d.iterdir()):
                    d.rmdir()
            warn(f"{e}: the package isn't on PyPI here, so the release's get.sh installs a checkout instead")
        env.update(INSTALL="clone")                      # get.sh's clone install, not the apt package
        get = None
        dev_get = paths(s, "dev")[0] / "tools" / "get.sh"
        try:
            get = subprocess.run(["curl", "-fsSL", RELEASE_GET], capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            if dev_get.exists():
                warn(f"couldn't download {RELEASE_GET}: using {dev_get}")
                get = dev_get.read_text()
        if not get:
            raise Fail(f"couldn't download {RELEASE_GET}")
        env.update(ARSNT_DIR=str(d))
        if subprocess.run(["bash", "-s"], input=get, text=True, env=dict(os.environ, **env)).returncode != 0:
            raise Fail("the release didn't install")
    else:
        if not (d / ".git").exists():
            raise Fail(f"no development clone at {d}: git clone https://github.com/agugun/arsnt.git {d} "
                       "(or arsnt mode set dev-dir <your clone>)")
        step(f"Dev install: {d}/.venv")
        run([d / "tools" / "install.sh"], env)
    return d


def ensure_workspace(s: dict, mode: str, install: Path) -> Path:
    _, ws = paths(s, mode)
    exe = exe_of(install)
    if ws_config(ws) is None:
        step(f"{mode.capitalize()} workspace: {ws} (new)")
        # --skip-hello: an install before 1.1.0 would end with its demo; later ones take it and do nothing (#299)
        run([exe, "workspace", "create", ws, "--skip-hello", "--no-default"])
        return ws
    b = bound_install(ws)
    if mode == "dev" or b is None or b.resolve() != install.resolve():
        why = "refresh from the working tree" if mode == "dev" and b and b.resolve() == install.resolve() else \
              f"its MCP servers ran {b or 'nothing'}: now {install}"
        step(f"{mode.capitalize()} workspace: {ws} ({why})")
        run([exe, "workspace", "update", ws, "--no-opws"])   # --no-opws: every version knows it (1.0 calls it --no-arsws)
    return ws


def point_link(install: Path) -> None:
    link = bin_link()
    target = venv_bin(install) / "opmagent"
    if not target.exists():
        return
    if link.exists() and not link.is_symlink():
        warn(f"{link} isn't a link: left as it is")
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink():
        link.unlink()
    link.symlink_to(target)


def use(mode: str) -> None:
    s = load()
    install = ensure_install(s, mode)
    ws = ensure_workspace(s, mode, install)
    step(f"Switch to {mode} mode")
    point_link(install)
    run([exe_of(install), "workspace", "switch", ws])
    s["mode"] = mode
    save(s)
    ok(f"arsnt runs {install}")
    say(f"\n{mode} mode: {version_of(install)}, workspace {ws}.")
    say("Open a new terminal (or `source ~/.bashrc`) for $ARSWS, and restart Claude Code in the workspace.")


def upgrade() -> None:
    s = load()
    d, ws = paths(s, "user")
    if not installed(d):
        raise Fail(f"no user install at {d}: `arsnt mode user` installs the latest release")
    if is_package(d):
        was = version_of(d)
        step(f"User install: {d}")
        package_install(d)
        say(f"\nfrom: {was}\nto:   {version_of(d)}")
        say("Read what changed (some releases need a fresh database): "
            "https://github.com/agugun/arsnt/blob/main/CHANGELOG.md")
    else:
        env = quiet_env(release=True)
        env.update(NO_WORKSPACE="1", CHANNEL="release")
        run([d / "tools" / "upgrade.sh"], env)
    if ws_config(ws):
        step(f"User workspace: {ws}")
        run([exe_of(d), "workspace", "update", ws, "--no-opws"])
    if s.get("mode") == "user":
        point_link(d)


def sync() -> None:
    s = load()
    d, ws = paths(s, "dev")
    if not (d / ".git").exists():
        raise Fail(f"no development clone at {d}: arsnt mode set dev-dir <your clone>")
    step(f"Dev install: {d}/.venv")
    run([d / "tools" / "install.sh"], quiet_env(release=False))
    if ws_config(ws):
        step(f"Dev workspace: {ws}")
        run([exe_of(d), "workspace", "update", ws, "--no-opws"])
    else:
        warn(f"no dev workspace at {ws} yet: `arsnt mode dev` makes it")
    if s.get("mode") == "dev":
        point_link(d)


def status() -> None:
    s = load()
    say(f"mode: {s.get('mode') or 'not set (arsnt mode user | arsnt mode dev)'}"
        + ("" if settings_path().exists() or (legacy_config_dir() / "modes.json").exists()
           else "   (guessed: nothing switched yet)"))
    for m in MODES:
        d, ws = paths(s, m)
        star = "*" if s.get("mode") == m else " "
        say(f"\n{star} {m}")
        say(f"    install    {d}  {version_of(d) or '(not installed)'}")
        b = bound_install(ws)
        state = "(not created)" if ws_config(ws) is None else \
                "runs this install" if b and b.resolve() == d.resolve() else \
                f"runs {b or 'nothing'}: `arsnt mode {m}` fixes it"
        say(f"    workspace  {ws}  {state}")
    if s.get("mode") in MODES:
        d, ws = paths(s, s["mode"])
        cur = current_workspace(d)
        say(f"\ncurrent workspace -> {cur or 'none'}")
        if cur and cur.resolve() != ws.resolve():
            warn(f"the current workspace isn't the {s['mode']} workspace: `arsnt mode {s['mode']}` sets it again")
        here = workspace_here(Path.cwd())
        b = bound_install(here) if here else None
        if b and b.resolve() != d.resolve():
            say(f"here ({here}): arsnt runs {b}, this workspace's install")


def set_key(key: str, value: str) -> None:
    if key not in KEYS:
        raise Fail(f"arsnt mode set takes {', '.join(KEYS)}, not '{key}'")
    s = load()
    m, k = KEYS[key]
    s[m][k] = str(Path(value).expanduser().resolve())
    save(s)
    ok(f"{key} = {s[m][k]}" + (f"; `arsnt mode {m}` to use it" if s.get("mode") == m else ""))


def link_owner() -> None:
    """For tools/install.sh: the install `opmagent` on PATH belongs to in the current mode (empty: no modes)."""
    if settings_path().exists() or (legacy_config_dir() / "modes.json").exists():
        s = load()
        if s.get("mode") in MODES:
            say(str(paths(s, s["mode"])[0]))


def target_install() -> Path:
    """The install `arsnt <command>` runs: the workspace you are in (its MCP servers' install), else the active
    mode's, else the one behind `opmagent` on PATH."""
    here = workspace_here(Path.cwd())
    b = bound_install(here) if here else None
    if b and installed(b):
        return b
    s = load()
    if s.get("mode") in MODES:
        d = paths(s, s["mode"])[0]
        if installed(d):
            return d
    t = link_target(bin_link())
    if t is not None and t.exists() and install_of(t) is not None:
        return install_of(t)
    raise Fail("no ARSNT install found: install the latest release with\n"
               f"  curl -fsSL {RELEASE_GET} | bash")


def mode_main(argv: list[str]) -> int:
    cmd, rest = (argv[0], argv[1:]) if argv else ("status", [])
    if cmd in ("status", "show"):
        status()
    elif cmd in MODES and not rest:
        use(cmd)
    elif cmd == "upgrade" and not rest:
        upgrade()
    elif cmd == "sync" and not rest:
        sync()
    elif cmd == "set" and len(rest) == 2:
        set_key(*rest)
    elif cmd == "link-owner":
        link_owner()
    else:
        say("usage:\n" + __doc__[__doc__.index("  arsnt mode   "):__doc__.index("\nSettings")].rstrip())
        return 0 if cmd in ("-h", "--help", "help") else 2
    return 0


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["mode"]:
            return mode_main(argv[1:])
        exe = exe_of(target_install())
        os.execv(str(exe), [str(exe), *argv])
    except Fail as e:
        say(f"\033[31mFAIL\033[0m {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
