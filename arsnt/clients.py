"""The AI tools besides Claude Code (#142): `arsnt setup --client copilot|codex|antigravity`.

Each gets, next to the Claude Code files `arsnt setup` always writes:

  AGENTS.md               the workspace rules, from the same source as CLAUDE.md (setup.RULES)
  .agents/skills/         the skills (Copilot, Codex and Antigravity read them there)
  the MCP config          the agents' servers, never the reviewer's
  one agent per role      from the same table as .claude/agents (setup.AGENTS)

  client       MCP config                         role agents                      roles limited to their servers
  copilot      .mcp.json (with Claude Code)       .github/agents/<role>.agent.md   yes (tools: '<server>/*')
  codex        .codex/config.toml                 .codex/agents/<role>.toml        no: every role sees every server
  antigravity  .agents/mcp_config.json            .agents/agents/<role>.md         no: every role sees every server

Where a role can't be limited, its instructions name its servers and the guide says so. What holds on every client
is in the servers, not the client: no approving (the reviewer server is never in the workspace), numbers only from
the tools, read-back before changing data.

Which clients a workspace has is read from the files: a client's role agents there mean it was set up
(`installed`), so `arsnt workspace update` refreshes them without being told.

Gemini CLI is not supported: since June 2026 it refuses a personal Google sign-in ("no longer supported for Gemini
Code Assist for individuals") and sends users to Antigravity CLI, which is supported.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from .setup import AGENTS, RULES, SKILL_OF

CLIENTS = ("claude", "copilot", "codex", "antigravity")
OTHER = CLIENTS[1:]
NAMES = {"claude": "Claude Code", "copilot": "GitHub Copilot", "codex": "Codex CLI",
         "antigravity": "Antigravity CLI"}
# where each client's MCP servers and role agents go, relative to the workspace
MCP_FILE = {"claude": ".mcp.json", "copilot": ".mcp.json",
            "codex": ".codex/config.toml", "antigravity": ".agents/mcp_config.json"}
AGENT_FILE = {"claude": ".claude/agents/{}.md", "copilot": ".github/agents/{}.agent.md",
              "codex": ".codex/agents/{}.toml",
              "antigravity": ".agents/agents/{}.md"}
LIMITED = {"claude": True, "copilot": True, "codex": False, "antigravity": False}
# the built-in tools a role needs: run arsnt, read and write files, search
BUILTIN = {"copilot": ["execute", "read", "edit", "search"],
           # an Antigravity agent without a tools list has only read_file and the MCP servers: no shell (#142);
           # a name it doesn't know stalls the agent, so only names its sessions list
           "antigravity": ["read_file", "edit_file", "write_file", "run_command", "command_status", "grep_search",
                           "find_by_name", "list_dir"]}


def servers_of(name: str) -> list[str]:
    profile, extra, _ = AGENTS[name]
    return [f"opm-data-{profile}"] + list(extra)


def installed(ws: Path) -> list[str]:
    """The clients set up in this workspace: those whose role agents are there."""
    ws = Path(ws)
    first = next(iter(AGENTS))
    return [c for c in CLIENTS if (ws / AGENT_FILE[c].format(first)).is_file()]


def parse(values) -> list[str]:
    """--client values (repeated, or comma-separated) -> the other clients, in order; 'claude' is always set up."""
    out = []
    for v in values or []:
        for c in str(v).split(","):
            c = c.strip().lower()
            if not c:
                continue
            if c == "gemini":
                raise ValueError("Gemini CLI isn't supported: it no longer takes a personal Google sign-in, and "
                                 "Google moved its users to Antigravity CLI: use --client antigravity")
            if c not in CLIENTS:
                raise ValueError(f"unknown client {c!r}: choose from {', '.join(CLIENTS)}")
            if c != "claude" and c not in out:
                out.append(c)
    return out


# how each one is started in the workspace, for the closing message of create and the installers (#288)
OPEN = {"claude": "cd {ws} && claude", "copilot": "code {ws}", "codex": "cd {ws} && codex",
        "antigravity": "cd {ws} && agy"}
OPTIONS = ("claude", "none", "codex", "antigravity")
QUESTION = ("Choose a workspace option (comma-separate AI clients, choose 2 alone)\n"
            "  1 Claude Code   2 Command line only (no AI client)   3 Codex CLI   4 Antigravity CLI")


def answer(text: str) -> list[str]:
    """The answer to QUESTION -> the other clients, as parse() gives them: numbers or names, comma- or
    space-separated; empty is invalid. Raises ValueError for anything else."""
    names = [OPTIONS[int(w) - 1] if w.isdigit() and 1 <= int(w) <= len(OPTIONS) else w
             for w in str(text).replace(",", " ").split()]
    if any(w.isdigit() for w in names):
        raise ValueError(f"choose 1 to {len(OPTIONS)}, or the tools' names")
    return workspace_clients(names)


def workspace_clients(values):
    names = [name.strip().lower() for value in values or [] for name in value.split(",") if name.strip()]
    if not names:
        raise ValueError("choose 1 to 4 or pass --client claude, none, codex or antigravity")
    if "none" in names:
        if len(names) != 1:
            raise ValueError("choose none by itself")
        return names
    if "copilot" in names:
        raise ValueError("choose claude, none, codex or antigravity")
    return parse(names)


def ask(read=input, out=print, tries: int = 3) -> list[str]:
    """Require a valid selection before creating a workspace."""
    out(QUESTION)
    for _ in range(tries):
        try:
            return answer(read("> "))
        except ValueError as e:
            out(f"  {e}")
        except EOFError:
            break
    raise ValueError("workspace selection required (--client claude, none, codex or antigravity)")


def agents_md() -> str:
    """AGENTS.md: the rules of CLAUDE.md, and the roles as the other tools have them."""
    lines = []
    for name, (profile, extra, desc) in AGENTS.items():
        lines.append(f"- **{name}**: {desc} Skill `.agents/skills/{SKILL_OF[name]}/SKILL.md`; servers "
                     + ", ".join(f"`{s}`" for s in servers_of(name)) + ".")
    return ("# OPM agents workspace\n\n" + RULES + """
## Roles
Each role below is an agent of your AI tool (its agents folder), with its own skill and its own servers. When you
work as one role, use only that role's servers: on some tools (Codex CLI, Antigravity CLI) every role can see every
server, and only this rule keeps a role to its own. Asked for something outside a role, hand it to the role that
does it, or say which one does.

""" + "\n".join(lines) + "\n")


def _body(name: str, c: str) -> str:
    profile, extra, _ = AGENTS[name]
    servers = servers_of(name)
    only = ("Use only the servers " + ", ".join(f"`{s}`" for s in servers)
            + ("" if LIMITED[c] else " (the others are visible to you here, but they are other roles' tools)") + ".")
    return (f"You are the {name.replace('-', ' ')}. Follow the `{SKILL_OF[name]}` skill "
            f"(.agents/skills/{SKILL_OF[name]}/SKILL.md) and the workspace rules in AGENTS.md. {only}\n"
            f"Run `arsnt` commands with `--config {{config}}` if the working directory isn't the workspace.\n")


def _yaml_list(xs) -> str:
    return "[" + ", ".join(f"'{x}'" for x in xs) + "]"


def agent_file(name: str, c: str, config: str) -> str:
    desc = AGENTS[name][2]
    body = _body(name, c).replace("{config}", config)
    if c == "copilot":
        tools = BUILTIN["copilot"] + [f"{s}/*" for s in servers_of(name)]
        return f"---\nname: {name}\ndescription: {json.dumps(desc)}\ntools: {_yaml_list(tools)}\n---\n\n{body}"
    if c == "antigravity":         # the MCP servers come without naming them: every one, not some
        return (f"---\nname: {name}\ndescription: {json.dumps(desc)}\ntools: {_yaml_list(BUILTIN['antigravity'])}\n"
                f"---\n\n{body}")
    if c == "codex":
        return (f"name = {json.dumps(name)}\ndescription = {json.dumps(desc)}\n"
                f"developer_instructions = \"\"\"\n{body}\"\"\"\n")
    raise ValueError(c)


def _merge_json(p: Path, update) -> None:
    s = json.loads(p.read_text()) if p.is_file() and p.read_text().strip() else {}
    update(s)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s, indent=2) + "\n")


CODEX_NOTE = "# the ARSNT agents' servers (arsnt setup rewrites them)"
CODEX_NET = ("network_access = true   # arsnt setup: the QC notebooks' kernels use local sockets, which Codex's "
             "sandbox blocks without it; it opens all outbound network for commands run in this workspace")


def _codex_toml(p: Path, servers: dict) -> None:
    """.codex/config.toml: our [mcp_servers.opm-*] tables rewritten, their tools run without a prompt (as Claude Code's
    allow list does); the workspace-write sandbox's network allowed, without which the QC notebooks hang (#142).
    The rest of the file is kept, a [sandbox_workspace_write] table of the user's too, with network_access set."""
    text = p.read_text() if p.is_file() else ""
    kept, skip, table = [], False, None
    for line in text.splitlines():
        m = re.match(r"^\s*\[([^\]]+)\]\s*$", line)
        if m:
            table = m.group(1).strip()
            skip = re.match(r'^mcp_servers\."?opm-', table) is not None
        if skip or line.strip() == CODEX_NOTE:
            continue
        if table == "sandbox_workspace_write" and re.match(r"^\s*network_access\s*=", line):
            continue
        kept.append(line)
        if m and table == "sandbox_workspace_write":
            kept.append(CODEX_NET)
    out = "\n".join(kept).rstrip()
    if not any(re.match(r"^\s*\[sandbox_workspace_write\]\s*$", ln) for ln in kept):
        out = (out + "\n\n" if out else "") + "[sandbox_workspace_write]\n" + CODEX_NET
    blocks = [f"[mcp_servers.{name}]\ncommand = {json.dumps(spec['command'])}\nargs = {json.dumps(spec['args'])}\n"
              'default_tools_approval_mode = "approve"' for name, spec in sorted(servers.items())]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(out + "\n\n" + CODEX_NOTE + "\n" + "\n\n".join(blocks) + "\n")


def write_mcp(ws: Path, c: str, servers: dict) -> Path:
    p = ws / MCP_FILE[c]
    plain = {k: {"command": v["command"], "args": list(v["args"])} for k, v in servers.items()}
    if c == "antigravity":
        _merge_json(p, lambda s: s.setdefault("mcpServers", {}).update(plain))
    elif c == "codex":
        _codex_toml(p, plain)
    # copilot reads the workspace's .mcp.json, which setup writes for Claude Code
    return p


def copy_skills(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for sk in sorted(Path(src).iterdir()):
        if (sk / "SKILL.md").exists():
            (dst / sk.name).mkdir(exist_ok=True)
            shutil.copy2(sk / "SKILL.md", dst / sk.name / "SKILL.md")


def write_clients(ws: Path, clients: list[str], servers: dict, config: str, repo_skills: Path) -> list[str]:
    """The files of each client in `clients` (not claude). Returns what was written."""
    ws = Path(ws)
    if not clients:
        return []
    created = []
    (ws / "AGENTS.md").write_text(agents_md())
    copy_skills(repo_skills, ws / ".agents" / "skills")
    created += [str(ws / "AGENTS.md"), str(ws / ".agents" / "skills")]
    for c in clients:
        created.append(str(write_mcp(ws, c, servers)))
        for name in AGENTS:
            f = ws / AGENT_FILE[c].format(name)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(agent_file(name, c, config))
        created.append(str(ws / AGENT_FILE[c].format("*")))
    return created


def reviewer_hint(c: str, reviewer_json: str) -> str:
    """How to add the reviewer server to YOUR OWN session of this client (never the agents' workspace)."""
    return {
        "claude": "Claude desktop: merge it into claude_desktop_config.json; Claude Code: "
                  "`claude mcp add-json opm-reviewer '<json>'`",
        "copilot": "VS Code: MCP: Add Server in your user profile (not this workspace), command and args from "
                   + reviewer_json,
        "codex": "Codex CLI: `codex mcp add opm-reviewer -- <command> <args>` (your ~/.codex/config.toml) from "
                 + reviewer_json,
        "antigravity": "Antigravity CLI: add it to ~/.gemini/config/mcp_config.json (not this workspace) from "
                       + reviewer_json,
    }[c]


# ---------------------------------------------------------------- doctor
def _check(name: str, status: str, detail: str) -> dict:
    return {"check": name, "status": status, "detail": detail}


def _mcp_servers(ws: Path, c: str) -> dict:
    p = ws / MCP_FILE[c]
    if not p.is_file():
        return {}
    if c == "codex":
        import tomllib
        return tomllib.loads(p.read_text()).get("mcp_servers", {})
    return json.loads(p.read_text()).get("mcpServers", {})


def client_checks(ws: Path, c: str, repo_skills: Path) -> list[dict]:
    """A client's files in the workspace: its MCP config has the agents' servers and not the reviewer's, each role
    is there (and names its servers where the client limits them), and AGENTS.md and the skills are current."""
    import os
    ws, n = Path(ws), NAMES[c]
    out = []
    mcp = _mcp_servers(ws, c)
    want = sorted({s for name in AGENTS for s in servers_of(name)})
    lack = [s for s in want if s not in mcp]
    bad = [s for s in want if s in mcp and not (shutil.which(mcp[s].get("command", "")) or os.access(
        mcp[s].get("command", ""), os.X_OK))]
    if lack:
        out.append(_check(f"{c} servers", "fail", f"{MCP_FILE[c]} lacks {lack}: run arsnt setup {ws} --client {c}"))
    elif bad:
        out.append(_check(f"{c} servers", "fail", f"command not found for {bad} in {MCP_FILE[c]}"))
    else:
        out.append(_check(f"{c} servers", "ok", f"{len(want)} servers in {MCP_FILE[c]}"))
    if "opm-reviewer" in mcp or any(list(v.get("args", []))[1:2] == ["reviewer"] for v in mcp.values()):
        out.append(_check(f"{c} reviewer", "fail", f"the reviewer server (approve / reject) is in {MCP_FILE[c]}: "
                                                    "remove it; it belongs in your own session only"))
    if c == "codex":
        import tomllib
        t = tomllib.loads((ws / MCP_FILE[c]).read_text()) if (ws / MCP_FILE[c]).is_file() else {}
        if not (t.get("sandbox_workspace_write") or {}).get("network_access"):
            out.append(_check("codex sandbox", "warn", "network_access is off in .codex/config.toml: builds hang at "
                                                       f"their QC notebook in Codex's sandbox (run arsnt setup {ws})"))
    missing, unnamed = [], []
    for name in AGENTS:
        f = ws / AGENT_FILE[c].format(name)
        if not f.is_file():
            missing.append(name)
        elif LIMITED[c] and not all(s in f.read_text() for s in servers_of(name)):
            unnamed.append(name)
    if missing or unnamed:
        out.append(_check(f"{c} agents", "fail", (f"missing {missing} " if missing else "")
                          + (f"don't name their servers: {unnamed} " if unnamed else "")
                          + f"(run arsnt setup {ws} --client {c})"))
    else:
        out.append(_check(f"{c} agents", "ok",
                          f"{len(AGENTS)} roles in {Path(AGENT_FILE[c]).parent}"
                          + ("" if LIMITED[c] else f"; {n} can't limit a role to its servers: every role sees "
                                                   "every server (approving is still refused)")))
    am = ws / "AGENTS.md"
    stale = [sk.name for sk in sorted(Path(repo_skills).iterdir()) if (sk / "SKILL.md").is_file()
             and (not (ws / ".agents/skills" / sk.name / "SKILL.md").is_file()
                  or (ws / ".agents/skills" / sk.name / "SKILL.md").read_bytes() != (sk / "SKILL.md").read_bytes())]
    if not am.is_file() or am.read_text() != agents_md() or stale:
        out.append(_check(f"{c} rules", "warn", ("AGENTS.md missing or not current" if not am.is_file()
                                                 or am.read_text() != agents_md() else "")
                          + (f" skills not current in .agents/skills: {stale[:4]}" if stale else "")
                          + f": run arsnt workspace update {ws}"))
    else:
        out.append(_check(f"{c} rules", "ok", "AGENTS.md and .agents/skills current"))
    return out
