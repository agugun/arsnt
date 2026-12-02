"""tools/arsnt: user and dev modes, in a sandbox HOME with two stub installs (no network, no real install)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ARSNT = Path(__file__).resolve().parent.parent / "tools" / "arsnt"

# a stand-in for <install>/.venv/bin/opmagent: the workspace commands arsnt calls, writing what the real ones write
STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
me = Path(__file__).resolve().parent            # <install>/.venv/bin
install = me.parent.parent
home = Path(os.environ["HOME"])
a = sys.argv[1:]
log = home / "calls.log"
with log.open("a") as f:
    f.write(f"{install.name} {' '.join(a)}\n")
if a == ["--version"]:
    print(f"opmagent {install.name}")
elif a[:2] in (["workspace", "create"], ["workspace", "update"]):
    ws = Path(a[2]); ws.mkdir(parents=True, exist_ok=True)
    (ws / "opmagent.toml").write_text("")
    (ws / ".mcp.json").write_text(json.dumps({"mcpServers": {"opm-data": {"command": str(me / "opmagent-data")}}}))
    reg = home / ".config/opmagent/workspaces.json"; reg.parent.mkdir(parents=True, exist_ok=True)
    known = json.loads(reg.read_text())["workspaces"] if reg.exists() else []
    reg.write_text(json.dumps({"workspaces": sorted(set(known + [str(ws)]))}))
elif a[:2] == ["workspace", "switch"]:
    link = home / ".config/opmagent/opmagent.toml"; link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink(): link.unlink()
    link.symlink_to(Path(a[2]) / "opmagent.toml")
else:
    sys.exit(f"stub: {a}")
'''


def make_install(path: Path, dev: bool) -> Path:
    b = path / ".venv" / "bin"
    b.mkdir(parents=True)
    (b / "opmagent").write_text(STUB)
    (b / "opmagent").chmod(0o755)
    if dev:
        subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    return path


@pytest.fixture
def sandbox(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    dev = make_install(home / "repo" / "arsnt", dev=True)
    user = make_install(home / "arsnt", dev=False)
    # today's state: the dev clone on PATH, its workspace ~/opm-agents the current one
    (home / ".local/bin").mkdir(parents=True)
    (home / ".local/bin/opmagent").symlink_to(dev / ".venv/bin/opmagent")
    env = dict(os.environ, HOME=str(home))

    def arsnt(*args, ok=True):
        r = subprocess.run([sys.executable, str(ARSNT), *args], env=env, capture_output=True, text=True)
        if ok:
            assert r.returncode == 0, r.stdout + r.stderr
        return r

    subprocess.run([str(dev / ".venv/bin/opmagent"), "workspace", "create", str(home / "opm-agents")], env=env,
                   check=True)
    subprocess.run([str(dev / ".venv/bin/opmagent"), "workspace", "switch", str(home / "opm-agents")], env=env,
                   check=True)
    return home, dev, user, arsnt


def bound(ws: Path) -> str:
    return json.loads((ws / ".mcp.json").read_text())["mcpServers"]["opm-data"]["command"]


def test_first_run_guesses_from_what_is_there(sandbox):
    home, dev, user, arsnt = sandbox
    out = arsnt().stdout
    assert "mode: dev" in out and "guessed" in out
    assert f"{home / 'opm-agents'}  runs this install" in out          # the existing workspace stays dev's
    assert f"{home / 'opm-agents-user'}  (not created)" in out          # so the user one gets another folder
    assert not (home / ".config/opmagent/modes.json").exists()          # status writes nothing


def test_switch_user_then_dev_and_back(sandbox):
    home, dev, user, arsnt = sandbox
    link = home / ".local/bin/opmagent"
    default = home / ".config/opmagent/opmagent.toml"

    arsnt("user")
    assert os.readlink(link) == str(user / ".venv/bin/opmagent")
    assert default.resolve().parent == home / "opm-agents-user"
    assert bound(home / "opm-agents-user").startswith(str(user))        # its servers run the release
    assert bound(home / "opm-agents").startswith(str(dev))              # the dev workspace untouched
    assert json.loads((home / ".config/opmagent/modes.json").read_text())["mode"] == "user"
    assert "--skip-hello" in (home / "calls.log").read_text()

    arsnt("dev")
    assert os.readlink(link) == str(dev / ".venv/bin/opmagent")
    assert default.resolve().parent == home / "opm-agents"
    assert bound(home / "opm-agents-user").startswith(str(user))

    (home / "calls.log").write_text("")
    arsnt("user")                                                       # second time: nothing created or rebound
    calls = (home / "calls.log").read_text()
    assert "create" not in calls and "update" not in calls and "switch" in calls
    assert "* user" in arsnt().stdout


def test_a_workspace_moved_to_the_other_install_is_moved_back(sandbox):
    home, dev, user, arsnt = sandbox
    arsnt("user")
    # someone ran the dev opmagent's `workspace update` on the user workspace
    subprocess.run([str(dev / ".venv/bin/opmagent"), "workspace", "update", str(home / "opm-agents-user")],
                   env=dict(os.environ, HOME=str(home)), check=True)
    assert "`arsnt user` fixes it" in arsnt().stdout
    arsnt("user")
    assert bound(home / "opm-agents-user").startswith(str(user))


def test_set_and_link_owner(sandbox):
    home, dev, user, arsnt = sandbox
    assert arsnt("link-owner").stdout == ""                             # no modes yet: install.sh links as before
    arsnt("set", "user-workspace", str(home / "prod"))
    arsnt("user")
    assert (home / "prod/opmagent.toml").exists()
    assert arsnt("link-owner").stdout.strip() == str(user)
    assert arsnt("set", "nope", "x", ok=False).returncode == 1


def test_dev_needs_a_clone(sandbox):
    home, dev, user, arsnt = sandbox
    arsnt("set", "dev-dir", str(home / "nowhere"))
    r = arsnt("dev", ok=False)
    assert r.returncode == 1 and "no development clone" in r.stdout
