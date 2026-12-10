"""arsnt setup: workspace files, profile separation, reviewer kept out of the agents' config."""
import json

from arsnt.cli import main


def test_setup_workspace(tmp_path):
    ws = tmp_path / "ws"
    main(["setup", str(ws)])
    mcp = json.loads((ws / ".mcp.json").read_text())["mcpServers"]
    assert {"opm-data-fluid", "opm-data-geo", "opm-data-well", "opm-data-import", "opm-data-deck", "opm-data-run",
            "opm-pvt", "opm-sim"} <= set(mcp)
    assert not any("reviewer" in json.dumps(v) for v in mcp.values())
    assert "reviewer" in (ws / "reviewer-mcp.json").read_text()
    fluid = (ws / ".claude" / "agents" / "fluid-modeler.md").read_text()
    assert "mcp__opm-data-fluid" in fluid and "mcp__opm-data-geo" not in fluid
    assert (ws / ".claude" / "skills" / "fluid-modeler" / "SKILL.md").exists()
    assert (ws / "data" / "opm.db").exists() and (ws / "data" / "files" / "inbox").is_dir()
    main(["setup", str(ws)])   # idempotent


def test_update_removes_the_hello_skill_and_only_that(tmp_path):
    """#299: a 1.0.1 workspace's hello skill goes, for every AI tool, with its deny rule; the user's own files stay."""
    ws = tmp_path / "ws"
    main(["setup", str(ws), "--client", "copilot"])
    for d in (".claude/skills", ".agents/skills"):
        for name in ("hello", "mine"):
            (ws / d / name).mkdir()
            (ws / d / name / "SKILL.md").write_text("old")
    (ws / ".claude/skills/hello/notes.md").write_text("the user's own")
    p = ws / ".claude/settings.json"
    s = json.loads(p.read_text())
    s["permissions"]["deny"] += ["Bash(arsnt review approve-hello:*)", "Bash(rm:*)"]
    p.write_text(json.dumps(s))
    main(["setup", str(ws)])
    assert not (ws / ".agents/skills/hello").exists()
    assert [f.name for f in (ws / ".claude/skills/hello").iterdir()] == ["notes.md"]
    assert all((ws / d / "mine/SKILL.md").exists() for d in (".claude/skills", ".agents/skills"))
    deny = json.loads(p.read_text())["permissions"]["deny"]
    assert "Bash(rm:*)" in deny and "Bash(arsnt review approve:*)" in deny and not any("hello" in d for d in deny)
    assert all("hello" not in (ws / f).read_text().lower() for f in ("CLAUDE.md", "AGENTS.md"))


def test_setup_allows_arsnt_and_the_workspace_servers_never_the_reviewer(tmp_path):
    ws = tmp_path / "ws"
    (ws / ".claude").mkdir(parents=True)
    (ws / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(ls:*)"]}, "x": 1}))
    main(["setup", str(ws)])
    main(["setup", str(ws)])   # again: no duplicates
    s = json.loads((ws / ".claude" / "settings.json").read_text())
    allow = s["permissions"]["allow"]
    assert s["x"] == 1 and allow[0] == "Bash(ls:*)"            # what was there is kept
    assert "Bash(arsnt:*)" in allow and "mcp__opm-data-fluid" in allow and "mcp__opm-sim" in allow
    assert len(allow) == len(set(allow))
    assert not any("reviewer" in a for a in allow)
    # removing files asks first; so does the geo review workbench (it writes comments as the reviewer), and
    # switching modes (it moves the current workspace)
    assert s["permissions"]["ask"] == ["Bash(arsnt clean:*)", "Bash(arsnt workspace:*)", "Bash(arsnt mode:*)",
                                       "Bash(arsnt review open:*)",
                                       "Bash(arsnt fluid review:*)", "Bash(arsnt geo review:*)",
                                       "Bash(arsnt res review:*)", "Bash(arsnt well review:*)"]


def test_servers_install_of_a_package_install(tmp_path):
    """A workspace whose servers run from a package install (a bare venv, #139) names that venv; a clone's .venv
    names the clone."""
    import json
    from arsnt.workspace import servers_install
    venv = tmp_path / "pipx" / "venvs" / "arsnt"
    (venv / "bin").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("")
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / ".mcp.json").write_text(json.dumps({"mcpServers": {"opm-pvt": {"command": str(venv / "bin" / "arsnt-pvt")}}}))
    assert servers_install(ws) == venv.resolve()
    (ws / ".mcp.json").write_text(json.dumps({"mcpServers": {"opm-pvt": {
        "command": str(tmp_path / "clone" / ".venv" / "bin" / "arsnt-pvt")}}}))
    assert servers_install(ws) == (tmp_path / "clone").resolve()
