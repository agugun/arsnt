"""`arsnt workspace create|update`: the workspace's files and options, the default workspace link, and the
$ARSWS shell variables (and $OPWS, their name before 1.0) (in a scratch HOME, never the real one)."""
import json
import subprocess

import pytest

from arsnt import cli
from arsnt import workspace as wsmod
from arsnt.core.errors import ToolError


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("SHELL", "/bin/bash")
    for v in ("ARSWS_RC", "OPWS_RC", "ARSNT_CONFIG", "ARSWS", "OPWS"):
        monkeypatch.delenv(v, raising=False)
    return h


def quiet(*_):
    pass


def shell_vars(h, rc=".bashrc"):
    out = subprocess.run(["bash", "-c", f'source "{h / rc}"; echo "$ARSWS|$ARSWS_RUNS|$ARSWS_QC|$ARSWS_STUDIES|$OPWS"'],
                         capture_output=True, text=True, env={"HOME": str(h)}).stdout.strip()
    return out.split("|")


def test_create_and_update(home, tmp_path):
    (home / ".bashrc").write_text('alias ll="ls -l"\n')
    ws = tmp_path / "ws"
    r = wsmod.create(ws, auto_approve=True, doctor=False, out=quiet)       # approves by default (#287)
    assert r["ok"] and r["shell"] == "added"
    toml = (ws / "arsnt.toml").read_text()
    assert (ws / ".mcp.json").is_file() and (ws / "data" / "opm.db").is_file() and (ws / "data/files/runs").is_dir()
    assert "auto_approve = true" in toml
    approved = json.loads((ws / ".claude/settings.local.json").read_text())["enabledMcpjsonServers"]
    assert approved == sorted(json.loads((ws / ".mcp.json").read_text())["mcpServers"])
    link = home / ".config/arsnt/arsnt.toml"
    assert link.is_symlink() and link.resolve() == (ws / "arsnt.toml").resolve()
    bashrc = (home / ".bashrc").read_text()
    assert bashrc.startswith('alias ll="ls -l"\n') and bashrc.count(wsmod.WS_BEGIN) == 1
    assert shell_vars(home) == [str(ws), f"{ws}/data/files/runs", f"{ws}/data/files/qc", f"{ws}/data/files/studies",
                                str(ws)]                                 # $OPWS too, for older installs

    # a second create refuses a folder that isn't empty
    with pytest.raises(ToolError, match="isn't empty"):
        wsmod.create(ws, doctor=False, out=quiet)
    # update keeps the config, rewrites the block (no duplicate), refreshes an older one
    (home / ".bashrc").write_text(f'alias ll="ls -l"\n\n{wsmod.WS_BEGIN}\nexport OPWS="{ws}"\n{wsmod.WS_END}\n'
                                  'export EDITOR=vim\n')
    u = wsmod.update(ws, doctor=False, out=quiet)
    assert u["shell"] == "refreshed" and "auto_approve = true" in (ws / "arsnt.toml").read_text()
    bashrc = (home / ".bashrc").read_text()
    assert bashrc.count(wsmod.WS_BEGIN) == 1 and "export EDITOR=vim" in bashrc and "ARSWS_RUNS" in bashrc
    assert wsmod.update(ws, doctor=False, out=quiet)["shell"] == "refreshed"
    assert (home / ".bashrc").read_text().count(wsmod.WS_BEGIN) == 1
    with pytest.raises(ToolError, match="not a workspace"):
        wsmod.update(tmp_path / "nowhere", doctor=False, out=quiet)


def test_server_approval(home, tmp_path):
    """#287: create and update approve the workspace's servers for Claude Code; --no-approve-servers leaves it to
    Claude Code; a server declined there stays declined; update approves the servers a release adds."""
    local = lambda ws: ws / ".claude/settings.local.json"
    servers = lambda ws: sorted(json.loads((ws / ".mcp.json").read_text())["mcpServers"])
    off = tmp_path / "off"
    wsmod.create(off, approve=False, default=False, arsws=False, doctor=False, out=quiet)
    assert not local(off).exists()

    ws = tmp_path / "ws"
    wsmod.create(ws, default=False, arsws=False, doctor=False, out=quiet)
    every = servers(ws)
    declined, new = every[0], every[1]
    # Claude Code's "don't use" for one; another missing, as if the release before didn't have it
    s = json.loads(local(ws).read_text())
    s["enabledMcpjsonServers"] = [x for x in every if x not in (declined, new)]
    s["disabledMcpjsonServers"] = [declined]
    s["enableAllProjectMcpServers"] = False                              # anything else there is kept
    local(ws).write_text(json.dumps(s))
    lines = []
    wsmod.update(ws, arsws=False, doctor=False, out=lines.append)
    s = json.loads(local(ws).read_text())
    assert s["enabledMcpjsonServers"] == [x for x in every if x != declined]
    assert s["disabledMcpjsonServers"] == [declined] and s["enableAllProjectMcpServers"] is False
    assert any(declined in str(line) and "declined" in str(line) for line in lines)


def test_arsws_left_alone_and_zsh(home, tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    wsmod.create(a, default=False, doctor=False, out=quiet)
    # another workspace: ARSWS stays on the first, and the default link isn't made
    assert wsmod.create(b, default=False, doctor=False, out=quiet)["shell"] == "elsewhere"
    assert shell_vars(home)[0] == str(a) and not (home / ".config/arsnt/arsnt.toml").exists()
    # OPWS set by hand: respected, no folder variables
    (home / ".bashrc").write_text(f"export OPWS={b}\n")
    assert wsmod.update(b, doctor=False, out=quiet)["shell"] == "by_hand"
    assert (home / ".bashrc").read_text() == f"export OPWS={b}\n"
    (home / ".bashrc").write_text(f"export ARSWS={b}\n")                 # the same with the new name
    assert wsmod.update(b, doctor=False, out=quiet)["shell"] == "by_hand"
    # no arsws: nothing written; zsh: ~/.zshrc, made when missing
    assert wsmod.update(b, arsws=False, doctor=False, out=quiet)["shell"] == "skipped"
    monkeypatch.setenv("SHELL", "/usr/bin/zsh")
    (home / ".bashrc").unlink()
    assert wsmod.update(b, doctor=False, out=quiet)["shell"] == "added"
    assert not (home / ".bashrc").exists() and shell_vars(home, ".zshrc")[0] == str(b)


def test_a_new_workspace_has_no_models(home, tmp_path):
    """#299: creating one builds nothing: no model, nothing waiting for review; it names the first sample study."""
    from arsnt.core import config as cfgmod
    from arsnt.core import db
    from arsnt.core.models import list_models
    lines = []
    r = wsmod.create(tmp_path / "ws", default=False, arsws=False, doctor=False, out=lines.append)
    con = db.connect(cfgmod.load(r["config"]).database)
    assert not any(list_models(con, k) for k in ("fluid", "geo", "res", "well"))
    said = "\n".join(map(str, lines))
    assert "arsnt study init MyFirstStudy --sample spe1" in said


def test_cli(monkeypatch):
    seen = []
    monkeypatch.setattr(wsmod, "create", lambda ws, **k: seen.append(("create", ws, k)))
    monkeypatch.setattr(wsmod, "update", lambda ws, **k: seen.append(("update", ws, k)))
    cli.main(["workspace", "create", "/tmp/x", "--client", "claude", "--auto-approve", "--approve-servers", "--no-arsws"])
    cli.main(["workspace", "update"])
    cli.main(["workspace", "create", "/tmp/z", "--client", "claude", "--no-approve-servers"])
    cli.main(["workspace", "update", "--no-approve-servers"])
    monkeypatch.setattr(wsmod, "switch", lambda ws, **k: seen.append(("switch", ws, k)))
    cli.main(["workspace", "switch", "/tmp/y"])
    assert seen[0] == ("create", "/tmp/x", {"auto_approve": True, "resinsight": None, "approve": True,
                                             "default": True, "arsws": False, "clients": []})
    assert seen[1] == ("update", None, {"arsws": True, "approve": True, "clients": None})      # no folder: the current workspace
    assert seen[2][2]["approve"] is False and seen[3][2]["approve"] is False      # --no-approve-servers (#287)
    assert seen[4] == ("switch", "/tmp/y", {})


def test_current_workspace_switch_and_show(home, tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    assert wsmod.current_workspace() == (None, "none")
    with pytest.raises(ToolError, match="no current workspace"):
        wsmod.update(doctor=False, out=quiet)
    wsmod.create(a, doctor=False, out=quiet)                 # current: a (default link, ARSWS)
    wsmod.create(b, doctor=False, out=quiet)                 # a stays current
    assert wsmod.current_workspace()[0] == a
    # update with no folder: the current workspace; $ARSWS in this shell wins over the default link
    assert wsmod.update(doctor=False, out=quiet)["workspace"] == str(a)
    monkeypatch.setenv("ARSWS", str(b))
    assert wsmod.current_workspace() == (b, "$ARSWS")
    assert wsmod.update(doctor=False, out=quiet)["workspace"] == str(b)
    monkeypatch.delenv("ARSWS")
    monkeypatch.setenv("OPWS", str(b))                                    # a shell from before 1.0
    assert wsmod.current_workspace() == (b, "$OPWS")
    monkeypatch.delenv("OPWS")
    # a shell that didn't read the startup file and no default link: the startup file's ARSWS
    (home / ".config/arsnt/arsnt.toml").unlink()
    assert wsmod.current_workspace() == (a, f"ARSWS in {home / '.bashrc'}")

    # switch to b: the default link and the startup file's block point to b, the other lines stay
    (home / ".bashrc").write_text('alias ll="ls -l"\n' + (home / ".bashrc").read_text())
    r = wsmod.switch(b, out=quiet)
    assert r["shell"] == "switched" and r["was"] is None
    link = home / ".config/arsnt/arsnt.toml"
    assert link.resolve() == (b / "arsnt.toml").resolve()
    assert shell_vars(home)[:2] == [str(b), f"{b}/data/files/runs"] and "alias ll" in (home / ".bashrc").read_text()
    assert (home / ".bashrc").read_text().count(wsmod.WS_BEGIN) == 1
    assert wsmod.switch(a, out=quiet)["was"] == str(b) and wsmod.current_workspace()[0] == a
    lines = []
    s = wsmod.show(out=lines.append)
    assert s["workspace"] == str(a) and s["rc"] == str(a) and s["default"] == str(a) and "differ" not in "\n".join(lines)
    monkeypatch.setenv("ARSWS", str(b))                                   # this shell still has the old one
    lines = []
    wsmod.show(out=lines.append)
    assert any("differ" in x for x in lines)
    # refusals: not a workspace; a default config that is a file, not a link
    with pytest.raises(ToolError, match="not a workspace"):
        wsmod.switch(tmp_path / "nowhere", out=quiet)
    link.unlink()
    link.write_text("[paths]\n")
    with pytest.raises(ToolError, match="is a file"):
        wsmod.switch(b, out=quiet)
    # ARSWS set by hand: switch moves the default link only... refused above; by hand in the startup file is kept
    link.unlink()
    (home / ".bashrc").write_text(f"export OPWS={a}\n")
    assert wsmod.switch(b, out=quiet)["shell"] == "elsewhere" and (home / ".bashrc").read_text() == f"export OPWS={a}\n"


def test_list_and_remove(home, tmp_path, monkeypatch):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    assert wsmod.list_workspaces(out=quiet) == []
    for ws in (a, b, c):
        wsmod.create(ws, doctor=False, out=quiet)          # a is current; all three are known
    rows = wsmod.list_workspaces(out=quiet)
    assert [(r["workspace"], r["current"], r["exists"], r["studies"]) for r in rows] == [
        (str(a), True, True, 0), (str(b), False, True, 0), (str(c), False, True, 0)]
    assert json.loads((home / ".config/arsnt/workspaces.json").read_text())["workspaces"] == [str(a), str(b), str(c)]

    # never the current one; deleting needs the folder name typed
    with pytest.raises(ToolError, match="current workspace"):
        wsmod.remove(a, out=quiet)
    with pytest.raises(ToolError, match="type the folder name"):
        wsmod.remove(b, delete=True, confirm="nope", out=quiet)
    assert b.is_dir()
    # forget only: the folder stays; delete: gone
    assert wsmod.remove(b, out=quiet) == {"ok": True, "workspace": str(b), "deleted": False}
    assert b.is_dir() and str(b) not in [r["workspace"] for r in wsmod.list_workspaces(out=quiet)]
    assert wsmod.remove(c, delete=True, confirm="c", out=quiet)["deleted"] is True
    assert not c.exists()
    with pytest.raises(ToolError, match="isn't a known workspace"):
        wsmod.remove(c, out=quiet)
    # a folder that isn't a workspace is never deleted
    d = tmp_path / "d"
    d.mkdir()
    (d / "keep.txt").write_text("x")
    wsmod.remember(d)
    with pytest.raises(ToolError, match="not a workspace"):
        wsmod.remove(d, delete=True, confirm="d", out=quiet)
    assert (d / "keep.txt").is_file()

    # the current workspace's folder gone (removed by hand): listed as missing, then forgotten with its default link
    wsmod.switch(b, out=quiet)
    import shutil
    shutil.rmtree(a)
    rows = {r["workspace"]: r for r in wsmod.list_workspaces(out=quiet)}
    assert rows[str(a)]["exists"] is False and rows[str(b)]["current"] is True
    wsmod.switch(b, out=quiet)
    assert wsmod.remove(a, out=quiet)["deleted"] is False
    assert str(a) not in [r["workspace"] for r in wsmod.list_workspaces(out=quiet)]


def test_cli_remove_delete_needs_a_terminal(home, tmp_path, monkeypatch, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    wsmod.create(a, doctor=False, out=quiet)
    wsmod.create(b, doctor=False, out=quiet)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(SystemExit, match="person at a terminal"):
        cli.main(["workspace", "remove", str(b), "--delete"])
    assert b.is_dir()
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "b")
    cli.main(["workspace", "remove", str(b), "--delete"])
    assert not b.exists()


def test_startup_file_variable(home, monkeypatch):
    assert wsmod.startup_file() == home / ".bashrc"
    monkeypatch.setenv("OPWS_RC", str(home / "old.rc"))                  # its name before 1.0
    assert wsmod.startup_file() == home / "old.rc"
    monkeypatch.setenv("ARSWS_RC", str(home / "new.rc"))                 # the new name wins
    assert wsmod.startup_file() == home / "new.rc"


def test_workspace_ready_names_the_chosen_tools(home, tmp_path):
    """#288: the closing message says how to open each AI tool set up in the workspace."""
    ws, lines = tmp_path / "ws", []
    wsmod.create(ws, clients=["copilot", "antigravity"], default=False, arsws=False, doctor=False,
                 out=lambda line: lines.append(str(line)))
    ready = "\n".join(lines).split("Workspace ready")[1]
    assert f"cd {ws} && claude" in ready and f"code {ws}" in ready and f"cd {ws} && agy" in ready
    assert "codex" not in ready


def test_command_line_workspace(home, capsys):
    ws = home / "terminal"
    cli.main(["workspace", "create", str(ws), "--client", "none"])
    cli.main(["workspace", "update", str(ws)])
    assert (ws / "data/opm.db").is_file()
    assert (ws / "data/files/inbox").is_dir()
    assert "auto_approve = false" in (ws / "arsnt.toml").read_text()
    for name in (".claude", ".mcp.json", "reviewer-mcp.json", "CLAUDE.md", ".agents"):
        assert not (ws / name).exists()
    output = capsys.readouterr().out
    assert "arsnt --help" in output and "Claude Code" not in output
