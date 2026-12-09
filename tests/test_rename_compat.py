"""0.3 was `opmagent`: what a 0.4 (`arsnt`) install still reads, and how it moves a 0.3 workspace to the new names
(in a scratch HOME, never the real one)."""
import json
from pathlib import Path

import pytest

from arsnt import cli
from arsnt import workspace as wsmod
from arsnt.core import config as cfgmod


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("SHELL", "/bin/bash")
    for v in ("ARSWS_RC", "OPWS_RC", "ARSNT_CONFIG", "OPMAGENT_CONFIG", "ARSWS", "OPWS"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(cfgmod, "USER_CONFIG", h / ".config/arsnt/arsnt.toml")
    monkeypatch.setattr(cfgmod, "LEGACY_USER_CONFIG", h / ".config/opmagent/opmagent.toml")
    monkeypatch.setattr(cfgmod, "DEFAULT_PATHS", [cfgmod.USER_CONFIG])
    return h


def quiet(*_):
    pass


def old_workspace(tmp_path, home):
    """What 0.3 left: opmagent.toml, the opmagent rules in .claude/settings.json, the old default link and registry."""
    ws = tmp_path / "ws"
    wsmod.create(ws, hello=False, doctor=False, arsws=False, out=quiet)
    (ws / "arsnt.toml").rename(ws / "opmagent.toml")
    s = json.loads((ws / ".claude/settings.json").read_text())
    s["permissions"]["allow"] = ["Bash(opmagent:*)", "Bash(git status)"]
    s["permissions"]["ask"] = ["Bash(opmagent clean:*)"]
    (ws / ".claude/settings.json").write_text(json.dumps(s))
    for p in (home / ".config/arsnt/arsnt.toml", home / ".config/arsnt/workspaces.json"):
        p.unlink(missing_ok=True)
    old = home / ".config/opmagent"
    old.mkdir(parents=True)
    (old / "opmagent.toml").symlink_to(ws / "opmagent.toml")
    (old / "workspaces.json").write_text(json.dumps({"workspaces": [str(ws)]}))
    return ws


def test_config_is_found_under_the_old_names(home, tmp_path, monkeypatch):
    ws = old_workspace(tmp_path, home)
    monkeypatch.delenv("ARSNT_CONFIG", raising=False)                  # create sets it for its doctor run
    assert cfgmod.load().database == ws / "data" / "opm.db"            # the old default link
    monkeypatch.chdir(ws)
    assert cfgmod.load().database == ws / "data" / "opm.db"            # ./opmagent.toml
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPMAGENT_CONFIG", str(ws / "opmagent.toml"))
    assert cfgmod.load().database == ws / "data" / "opm.db"
    assert cfgmod.env("CONFIG") == str(ws / "opmagent.toml")
    monkeypatch.setenv("ARSNT_CONFIG", "/elsewhere/arsnt.toml")
    assert cfgmod.env("CONFIG") == "/elsewhere/arsnt.toml"            # the new name wins


def test_update_moves_a_03_workspace_to_the_new_names(home, tmp_path):
    ws = old_workspace(tmp_path, home)
    assert wsmod.current_workspace()[0] == ws                          # found through the old link
    assert str(ws) in wsmod._registered()                              # and the old registry
    wsmod.update(ws, doctor=False, arsws=False, out=quiet)
    assert (ws / "arsnt.toml").is_file() and not (ws / "arsnt.toml").is_symlink()
    assert (ws / "opmagent.toml").is_symlink() and (home / ".config/opmagent/opmagent.toml").is_file()
    servers = json.loads((ws / ".mcp.json").read_text())["mcpServers"]
    assert all("/arsnt-" in s["command"] and str(ws / "arsnt.toml") in s["args"] for s in servers.values())
    perms = json.loads((ws / ".claude/settings.json").read_text())["permissions"]
    assert "Bash(git status)" in perms["allow"] and "Bash(arsnt:*)" in perms["allow"]
    assert not [r for r in perms["allow"] + perms["ask"] if "opmagent" in r]
    assert "Bash(arsnt mode:*)" in perms["ask"]
    assert "arsnt" in (ws / "CLAUDE.md").read_text() and "opmagent " not in (ws / "CLAUDE.md").read_text()


def test_shell_markers_keep_their_03_text():
    # an older install (arsnt mode user) rewrites the block only between these exact lines, and only when it finds
    # `export OPWS=` there (#263: the block keeps that line)
    assert wsmod.WS_BEGIN == "# >>> opmagent workspace (tools/create_workspace.sh) >>>"
    assert wsmod.WS_END == "# <<< opmagent workspace <<<"
    block = wsmod.ws_block(Path("/w"), Path("/w/data/files")).splitlines()
    assert 'export ARSWS="/w"' in block and 'export OPWS="/w"' in block


def test_opmagent_alias_and_mode_handoff(capsys, monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        cli.legacy_main(["--version"])
    assert "`opmagent` is now `arsnt`" in capsys.readouterr().err
    seen = {}
    monkeypatch.setattr(cli.os, "execv", lambda exe, argv: seen.update(argv=argv))
    monkeypatch.setenv("HOME", str(tmp_path))                          # no ~/.local/bin/arsnt: the package's launcher
    with pytest.raises(SystemExit):                                     # execv stubbed: falls through to argparse
        cli.main(["mode", "dev"])
    assert seen["argv"][1].endswith("arsnt/launcher.py") and seen["argv"][2:] == ["mode", "dev"]
