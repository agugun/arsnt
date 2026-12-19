"""Other AI tools (#142): `arsnt setup --client copilot|codex|antigravity` writes each tool's servers, role
agents, AGENTS.md and skills; CLAUDE.md and AGENTS.md come from one source; the reviewer server is in none."""
import json
import tomllib
from pathlib import Path

import pytest

from arsnt import clients as cl
from arsnt.cli import main
from arsnt.core import config
from arsnt.doctor import agents_report
from arsnt.setup import AGENTS, RULES

REPO_SKILLS = Path(__file__).resolve().parent.parent / "arsnt" / "skills"
ALL = list(cl.OTHER)


@pytest.fixture
def ws(tmp_path):
    w = tmp_path / "ws"
    main(["setup", str(w), "--client", "copilot,codex", "--client", "antigravity"])
    (w / ".claude" / "settings.local.json").write_text(json.dumps({"enableAllProjectMcpServers": True}))
    return w


def report(w, **kw):
    return agents_report(w, config.load(str(w / "arsnt.toml")), REPO_SKILLS, **kw)


def workspace_check(r, name):
    return next(c for c in r["checks"] if c["check"] == name)


def test_every_client_gets_its_servers_roles_rules_and_skills(ws):
    assert cl.installed(ws) == ["claude", *ALL]
    want = {s for n in AGENTS for s in cl.servers_of(n)}
    for c in ALL:
        mcp = cl._mcp_servers(ws, c)
        assert set(mcp) >= want and "opm-reviewer" not in mcp, c
        for name in AGENTS:
            assert (ws / cl.AGENT_FILE[c].format(name)).is_file(), (c, name)
    assert (ws / ".agents" / "skills" / "fluid-modeler" / "SKILL.md").is_file()
    # each tool limits a role to its servers where it can
    cop = (ws / ".github/agents/fluid-modeler.agent.md").read_text()
    assert "tools: ['execute', 'read', 'edit', 'search', 'opm-data-fluid/*', 'opm-pvt/*']" in cop
    codex = tomllib.loads((ws / ".codex/agents/run-agent.toml").read_text())
    assert codex["name"] == "run-agent" and "`opm-data-run`, `opm-sim`" in codex["developer_instructions"]
    assert "other roles' tools" in codex["developer_instructions"]
    # an Antigravity agent without a tools list has no shell; call_mcp_tool can't be listed (it stops the agent)
    agy = (ws / ".agents/agents/fluid-modeler.md").read_text()
    assert "'run_command'" in agy and "call_mcp_tool" not in agy
    r = report(ws)
    assert r["status"] == "ok", r["checks"]
    assert "can't limit a role" in workspace_check(r, "codex agents")["detail"]


def test_claude_md_and_agents_md_come_from_one_source(ws):
    claude, agents = (ws / "CLAUDE.md").read_text(), (ws / "AGENTS.md").read_text()
    assert RULES in claude and RULES in agents
    for name in AGENTS:                             # the same roles in both
        assert f"**{name}**" in claude and f"**{name}**" in agents
    assert "only this rule keeps a role to its own" in agents


def test_update_keeps_the_clients_and_the_users_own_settings(ws):
    toml = ws / ".codex" / "config.toml"
    toml.write_text('model = "my-model"\n\n[mcp_servers.mine]\ncommand = "my-server"\n\n' + toml.read_text())
    a = json.loads((ws / ".agents/mcp_config.json").read_text())
    a["mcpServers"]["mine"] = {"command": "my-server"}
    (ws / ".agents/mcp_config.json").write_text(json.dumps(a))
    (ws / ".github/agents/geo-modeler.agent.md").unlink()
    main(["setup", str(ws)])                         # no --client: the ones there are refreshed
    assert (ws / ".github/agents/geo-modeler.agent.md").is_file()
    t = tomllib.loads(toml.read_text())
    assert t["model"] == "my-model" and t["mcp_servers"]["mine"]["command"] == "my-server"
    assert toml.read_text().count("[mcp_servers.opm-data-fluid]") == 1
    assert toml.read_text().count("arsnt setup rewrites them") == 1
    # the agents' servers run without a prompt, and the sandbox lets the QC notebooks' kernels connect
    assert t["mcp_servers"]["opm-pvt"]["default_tools_approval_mode"] == "approve"
    assert t["sandbox_workspace_write"]["network_access"] is True
    toml.write_text(toml.read_text().replace("[sandbox_workspace_write]",
                                             "[sandbox_workspace_write]\nwritable_roots = [\"/data\"]"))
    main(["setup", str(ws)])                         # the user's own table kept, network_access set once
    t = tomllib.loads(toml.read_text())
    assert t["sandbox_workspace_write"] == {"writable_roots": ["/data"], "network_access": True}
    assert json.loads((ws / ".agents/mcp_config.json").read_text())["mcpServers"]["mine"] == {"command": "my-server"}


def test_doctor_finds_the_reviewer_and_missing_roles(ws):
    a = json.loads((ws / ".agents/mcp_config.json").read_text())
    a["mcpServers"]["opm-reviewer"] = {"command": "arsnt-data", "args": ["--profile", "reviewer"]}
    (ws / ".agents/mcp_config.json").write_text(json.dumps(a))
    (ws / ".codex/agents/deck-builder.toml").unlink()
    toml = ws / ".codex/config.toml"
    toml.write_text(toml.read_text().replace("network_access = true", "network_access = false"))
    r = report(ws)
    assert r["status"] == "fail"
    assert workspace_check(r, "antigravity reviewer")["status"] == "fail"
    assert "deck-builder" in workspace_check(r, "codex agents")["detail"]
    assert "hang at their QC notebook" in workspace_check(r, "codex sandbox")["detail"]


def test_claude_only_by_default_and_asked_clients_checked(tmp_path):
    w = tmp_path / "plain"
    main(["setup", str(w)])
    assert cl.installed(w) == ["claude"] and not (w / "AGENTS.md").exists()
    r = report(w, clients=["copilot"])               # doctor --client copilot on a workspace without it
    assert workspace_check(r, "copilot agents")["status"] == "fail"
    with pytest.raises(ValueError, match="unknown client 'chatgpt'"):
        cl.parse(["copilot,chatgpt"])
    with pytest.raises(ValueError, match="use --client antigravity"):   # Gemini CLI: no personal sign-in any more
        cl.parse(["gemini"])
    with pytest.raises(SystemExit, match="unknown client"):
        main(["setup", str(w), "--client", "chatgpt"])


def test_workspace_create_and_update_end_with_doctor(ws, capsys):
    """The check at the end of `arsnt workspace create|update` ran doctor without a client (an AttributeError)."""
    from arsnt import workspace as wsmod
    wsmod._doctor(ws / "arsnt.toml", ws)
    assert "copilot agents" in capsys.readouterr().out


def test_which_ai_tools(monkeypatch):
    """#288: the question of `arsnt workspace create` at a terminal: numbers or names; selection required."""
    assert cl.answer("1") == [] and cl.answer("2") == ["none"]
    assert cl.answer("Antigravity 3 3") == ["antigravity", "codex"]
    for bad in ("", "5", "chatgpt", "copilot", "2,3", "none claude"):
        with pytest.raises(ValueError):
            cl.answer(bad)
    said = []
    answers = iter(["9", "codex"])
    assert cl.ask(read=lambda _: next(answers), out=said.append) == ["codex"]
    assert said[0] == cl.QUESTION and "choose 1 to 4" in said[1]
    with pytest.raises(ValueError):
        cl.ask(read=lambda _: "x", out=said.append)
    def eof(_):
        raise EOFError
    with pytest.raises(ValueError):
        cl.ask(read=eof, out=said.append)
    # `arsnt workspace create`: asked at a terminal without --client; --client answers it; no terminal, no question
    from arsnt import workspace as wsmod
    seen = []
    monkeypatch.setattr(wsmod, "create", lambda ws, **k: seen.append(k["clients"]))
    monkeypatch.setattr(cl, "ask", lambda: ["none"])
    class Terminal:
        tty = True
        def isatty(self):
            return self.tty
    term = Terminal()
    monkeypatch.setattr("sys.stdin", term)
    main(["workspace", "create", "/tmp/x"])
    main(["workspace", "create", "/tmp/x", "--client", "claude"])
    term.tty = False
    with pytest.raises(SystemExit, match="--client"):
        main(["workspace", "create", "/tmp/x"])
    assert seen == [["none"], []]
