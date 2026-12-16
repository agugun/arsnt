"""tools/arsnt (the arsnt on PATH): forwarding to the right install, and the user and dev modes. In a sandbox HOME
with stub installs: a dev clone at ~/repo/arsnt (command `arsnt`) and a 0.3 release at ~/arsnt (command `opmagent`).
No network, no real install."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ARSNT = Path(__file__).resolve().parent.parent / "tools" / "arsnt"

# a stand-in for an install's command: the workspace commands arsnt calls, writing what the real ones write
# (a 0.3 install writes opmagent.toml and ~/.config/opmagent; a 0.4 one arsnt.toml and ~/.config/arsnt)
STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
me = Path(__file__).resolve()
pkg = (me.parent.parent / "pyvenv.cfg").exists()           # a package install: a bare venv (pipx's, uv's)
install = me.parent.parent if pkg else me.parent.parent.parent
legacy = not pkg and (install / "opmagent").is_dir()
name = "opmagent" if legacy else "arsnt"
home = Path(os.environ["HOME"])
a = sys.argv[1:]
who = "package" if pkg else "release" if legacy else "dev"
with (home / "calls.log").open("a") as f:
    f.write(f"{who}:{me.name} {' '.join(a)}\n")
if a == ["--version"]:
    print(f"{name} ({who})")
elif a[:2] in (["workspace", "create"], ["workspace", "update"]):
    ws = Path(a[2]); ws.mkdir(parents=True, exist_ok=True)
    (ws / f"{name}.toml").write_text("")
    (ws / ".mcp.json").write_text(json.dumps({"mcpServers": {"opm-data": {"command": str(me.parent / f"{name}-data")}}}))
    reg = home / f".config/{name}/workspaces.json"; reg.parent.mkdir(parents=True, exist_ok=True)
    known = json.loads(reg.read_text())["workspaces"] if reg.exists() else []
    reg.write_text(json.dumps({"workspaces": sorted(set(known + [str(ws)]))}))
elif a[:2] == ["workspace", "switch"]:
    link = home / f".config/{name}/{name}.toml"; link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink(): link.unlink()
    link.symlink_to(Path(a[2]) / f"{name}.toml")
elif a[:1] == ["study"]:
    print(f"study via {who}")
else:
    sys.exit(f"stub: {a}")
'''


def make_install(path: Path, *, legacy: bool, git: bool) -> Path:
    b = path / ".venv" / "bin"
    b.mkdir(parents=True)
    for n in (["opmagent"] if legacy else ["arsnt", "opmagent"]):    # 0.4 keeps an opmagent alias
        (b / n).write_text(STUB)
        (b / n).chmod(0o755)
    (path / ("opmagent" if legacy else "arsnt")).mkdir()              # the checkout's package
    if git:
        subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    return path


@pytest.fixture
def sandbox(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    dev = make_install(home / "repo" / "arsnt", legacy=False, git=True)
    user = make_install(home / "arsnt", legacy=True, git=False)        # the v0.3.0 release
    env = dict(os.environ, HOME=str(home), ARSNT_APT_PREFIX=str(home / "no-apt-install"))   # not this machine's /opt/arsnt
    env.pop("OPWS", None)
    env.pop("ARSWS", None)
    # the state 0.3 setup left: the dev clone behind `opmagent` on PATH, its workspace ~/opm-agents (0.3 names)
    (home / ".local/bin").mkdir(parents=True)
    (home / ".local/bin/opmagent").symlink_to(dev / ".venv/bin/opmagent")
    ws = home / "opm-agents"
    ws.mkdir()
    (ws / "opmagent.toml").write_text("")
    (ws / ".mcp.json").write_text(json.dumps({"mcpServers": {"opm-data": {
        "command": str(dev / ".venv/bin/opmagent-data")}}}))
    (home / ".config/opmagent").mkdir(parents=True)
    (home / ".config/opmagent/workspaces.json").write_text(json.dumps({"workspaces": [str(ws)]}))
    (home / ".config/opmagent/opmagent.toml").symlink_to(ws / "opmagent.toml")

    def arsnt(*args, ok=True, cwd=None):
        r = subprocess.run([sys.executable, str(ARSNT), *args], env=env, capture_output=True, text=True,
                           cwd=cwd or home)
        if ok:
            assert r.returncode == 0, r.stdout + r.stderr
        return r

    return home, dev, user, arsnt


def bound(ws: Path) -> str:
    return json.loads((ws / ".mcp.json").read_text())["mcpServers"]["opm-data"]["command"]


def calls(home: Path, reset: bool = False) -> str:
    log = home / "calls.log"
    text = log.read_text() if log.exists() else ""
    if reset:
        log.write_text("")
    return text


def test_first_run_guesses_from_what_is_there(sandbox):
    home, dev, user, arsnt = sandbox
    out = arsnt("mode").stdout
    assert "mode: dev" in out and "guessed" in out
    assert f"{home / 'opm-agents'}  runs this install" in out          # the 0.3 workspace stays dev's
    assert f"{home / 'ars-agents'}  (not created)" in out
    assert not (home / ".config/arsnt/modes.json").exists()            # status writes nothing


def test_commands_go_to_the_install_behind_opmagent_before_any_switch(sandbox):
    home, dev, user, arsnt = sandbox
    assert arsnt("study", "list").stdout.strip() == "study via dev"
    assert "dev:arsnt study list" in calls(home)                       # the clone's arsnt, not its opmagent alias


def test_switch_user_then_dev_and_back(sandbox):
    home, dev, user, arsnt = sandbox
    link = home / ".local/bin/opmagent"

    arsnt("mode", "user")
    assert os.readlink(link) == str(user / ".venv/bin/opmagent")
    # the 0.3 release runs as `opmagent`, with its opmagent.toml and its own default link
    assert (home / "ars-agents/opmagent.toml").exists()
    assert (home / ".config/opmagent/opmagent.toml").resolve().parent == home / "ars-agents"
    assert bound(home / "ars-agents").startswith(str(user))
    assert bound(home / "opm-agents").startswith(str(dev))             # the dev workspace untouched
    assert json.loads((home / ".config/arsnt/modes.json").read_text())["mode"] == "user"
    assert "workspace create" in calls(home)
    assert arsnt("study", "x").stdout.strip() == "study via release"   # outside a workspace: the active mode

    arsnt("mode", "dev")
    assert os.readlink(link) == str(dev / ".venv/bin/opmagent")
    assert (home / ".config/arsnt/arsnt.toml").resolve().parent == home / "opm-agents"
    assert bound(home / "ars-agents").startswith(str(user))
    assert arsnt("study", "x").stdout.strip() == "study via dev"

    calls(home, reset=True)
    arsnt("mode", "user")                                               # second time: nothing created or rebound
    c = calls(home)
    assert "create" not in c and "update" not in c and "switch" in c
    assert "* user" in arsnt("mode").stdout


def test_inside_a_workspace_its_own_install_runs(sandbox):
    home, dev, user, arsnt = sandbox
    arsnt("mode", "user")
    assert arsnt("study", "list", cwd=home / "opm-agents").stdout.strip() == "study via dev"
    sub = home / "ars-agents" / "data"
    sub.mkdir()
    calls(home, reset=True)
    assert arsnt("study", "list", cwd=sub).stdout.strip() == "study via release"
    assert calls(home).startswith("release:opmagent study list")
    assert "this workspace's install" in arsnt("mode", cwd=home / "opm-agents").stdout


def test_a_workspace_moved_to_the_other_install_is_moved_back(sandbox):
    home, dev, user, arsnt = sandbox
    arsnt("mode", "user")
    subprocess.run([str(dev / ".venv/bin/arsnt"), "workspace", "update", str(home / "ars-agents")],
                   env=dict(os.environ, HOME=str(home)), check=True)
    assert "`arsnt mode user` fixes it" in arsnt("mode").stdout
    arsnt("mode", "user")
    assert bound(home / "ars-agents").startswith(str(user))


def test_set_link_owner_and_the_old_modes_file(sandbox):
    home, dev, user, arsnt = sandbox
    assert arsnt("mode", "link-owner").stdout == ""                     # no modes yet: install.sh links as before
    old = home / ".config/opmagent/modes.json"                          # where it was before the rename
    old.write_text(json.dumps({"mode": "dev", "user": {"dir": str(user), "workspace": str(home / "prod")},
                               "dev": {"dir": str(dev), "workspace": str(home / "opm-agents")}}))
    assert arsnt("mode", "link-owner").stdout.strip() == str(dev)
    arsnt("mode", "set", "user-workspace", str(home / "prod2"))
    assert not old.exists() and (home / ".config/arsnt/modes.json").exists()
    arsnt("mode", "user")
    assert (home / "prod2/opmagent.toml").exists()
    assert arsnt("mode", "link-owner").stdout.strip() == str(user)
    assert arsnt("mode", "set", "nope", "x", ok=False).returncode == 1


def test_dev_needs_a_clone_and_no_install_says_how(sandbox):
    home, dev, user, arsnt = sandbox
    arsnt("mode", "set", "dev-dir", str(home / "nowhere"))
    r = arsnt("mode", "dev", ok=False)
    assert r.returncode == 1 and "no development clone" in r.stdout
    for p in (".local/bin/opmagent", ".config/arsnt/modes.json", ".config/opmagent/opmagent.toml"):
        (home / p).unlink()                                             # no mode, nothing behind opmagent
    r = arsnt("study", ok=False)
    assert r.returncode == 1 and "releases/latest/download/get.sh" in r.stdout


def test_a_package_install_is_the_user_install(sandbox, tmp_path):
    """0.7 (#139): the user install can be the package from PyPI, in pipx's venv: found, used, upgraded with pipx."""
    home, dev, user, arsnt = sandbox
    import shutil
    shutil.rmtree(user)                                                 # no checkout at ~/arsnt
    venv = home / ".local/share/pipx/venvs/arsnt"
    (venv / "bin").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
    for n in ("arsnt", "opmagent"):
        (venv / "bin" / n).write_text(STUB)
        (venv / "bin" / n).chmod(0o755)
    tools = tmp_path / "tools"                                          # a pipx that only says what it was asked
    tools.mkdir()
    (tools / "pipx").write_text(f"#!/bin/sh\necho \"pipx $*\" >> {home}/calls.log\n")
    (tools / "pipx").chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH=f"{tools}:{os.environ['PATH']}", VERSION="v0.7.1",
               ARSNT_APT_PREFIX=str(home / "no-apt-install"))           # not this machine's /opt/arsnt
    env.pop("OPWS", None)
    env.pop("ARSWS", None)
    env.pop("XDG_DATA_HOME", None)
    env.pop("PIPX_HOME", None)
    run = lambda *a, cwd=home: subprocess.run([sys.executable, str(ARSNT), *a], env=env, capture_output=True,
                                              text=True, cwd=cwd)

    assert f"install    {venv}  arsnt (package)" in run("mode").stdout
    r = run("mode", "user")
    assert r.returncode == 0, r.stdout + r.stderr
    assert bound(home / "ars-agents").startswith(str(venv))
    assert os.readlink(home / ".local/bin/opmagent") == str(venv / "bin/opmagent")
    assert run("study", "x").stdout.strip() == "study via package"

    calls(home, reset=True)
    r = run("mode", "upgrade")
    assert r.returncode == 0, r.stdout + r.stderr
    c = calls(home)
    assert "pipx install --force arsnt[geo,opm]==0.7.1" in c            # VERSION, with or without the v
    assert f"package:arsnt workspace update {home / 'ars-agents'}" in c
    assert "upgrade.sh" not in r.stdout + c


def test_the_apt_package_is_the_user_install(sandbox, tmp_path):
    """#140: the apt package's install (/opt/arsnt, moved here by ARSNT_APT_PREFIX) is the user install when there's no
    checkout; `arsnt mode upgrade` upgrades it with apt-get, through sudo."""
    home, dev, user, arsnt = sandbox
    import shutil
    shutil.rmtree(user)
    opt = tmp_path / "opt" / "arsnt"
    (opt / "bin").mkdir(parents=True)
    (opt / "pyvenv.cfg").write_text("home = /opt/arsnt/python/bin\n")
    for n in ("arsnt", "opmagent"):
        (opt / "bin" / n).write_text(STUB)
        (opt / "bin" / n).chmod(0o755)
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "sudo").write_text(f"#!/bin/sh\necho \"sudo $*\" >> {home}/calls.log\n")
    (tools / "sudo").chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH=f"{tools}:{os.environ['PATH']}", ARSNT_APT_PREFIX=str(opt))
    for v in ("ARSWS", "OPWS", "XDG_DATA_HOME", "PIPX_HOME", "VERSION"):
        env.pop(v, None)
    run = lambda *a: subprocess.run([sys.executable, str(ARSNT), *a], env=env, capture_output=True, text=True,
                                    cwd=home)
    assert f"install    {opt}  arsnt (package)" in run("mode").stdout
    r = run("mode", "user")
    assert r.returncode == 0, r.stdout + r.stderr
    assert bound(home / "ars-agents").startswith(str(opt))
    calls(home, reset=True)
    r = run("mode", "upgrade")
    assert r.returncode == 0, r.stdout + r.stderr
    c = calls(home)
    assert "sudo apt-get update -q" in c and "sudo apt-get install -y --only-upgrade arsnt" in c
    assert f"package:arsnt workspace update {home / 'ars-agents'}" in c
