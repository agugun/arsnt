"""`arsnt setup`: create a local agents workspace for Claude Code (and other AI tools: arsnt/clients.py).

    <workspace>/
      arsnt.toml                 config (paths inside the workspace unless given)
      .mcp.json                     MCP servers: one data-server profile per agent, PVT and simulation servers
      .claude/agents/*.md           one agent definition per role, limited to its own servers
      .claude/skills/*/SKILL.md     the skills
      CLAUDE.md                     shared rules for every agent
      reviewer-mcp.json             the reviewer server, for YOUR client only (not in .mcp.json)
      data/                         database and file store (inbox/ for new files)
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

AGENTS = {
    "fluid-modeler": ("fluid", ["opm-pvt"], "Builds black-oil fluid models from Excel PVT lab reports (NeqSim) and submits them for review."),
    "geo-modeler": ("geo", [], "Builds corner-point geo models from tops, LAS logs and a spec, and submits them for review."),
    "res-modeler": ("res", [], "Builds reservoir-engineering models on a geo grid (SCAL, rock compressibility, contacts and initial pressure, region arrays) and submits them for review."),
    "well-modeler": ("well", [], "Builds well models (wells, surveys, perforations, history, controls) and submits them for review."),
    "deck-importer": ("import", ["opm-sim"], "Imports existing OPM/Eclipse decks into models for review and verifies the round trip."),
    "deck-builder": ("deck", [], "Builds validated OPM decks from a simulation requirement and approved models."),
    "run-agent": ("run", ["opm-sim"], "Runs validated decks, stores and compares results, and prepares VS Code debug sessions."),
    "data-manager": ("data", [], "Loads a study's raw data from many sources (lab reports, LAS, tops, well tables, production history, Volve) into the database for the modelers, reverse-engineers existing decks into study data, and answers the modelers' data requests."),
    "results-viewer": ("view", [], "Opens finished runs in ResInsight: grid, properties over time and summary vectors."),
    "history-matcher": ("hm", ["opm-hm"], "Compares simulated with measured history (misfit per well and quantity), sets up history-match parameters, runs variant decks and sensitivities, and reports them. Never edits a model."),
}
SKILL_OF = {name: name for name in AGENTS}
SKILLS = Path(__file__).resolve().parent / "skills"   # the skills, shipped in the package: one folder each, with its SKILL.md

# The workspace rules: one source for CLAUDE.md (Claude Code) and AGENTS.md (the other AI tools, arsnt/clients.py)
RULES = """Agents build reservoir simulation inputs for OPM Flow. The SQLite database is the hub; agents never
talk to each other directly. Each agent uses only its own data-server profile.

## Studies
Work for one simulation question is a **study** (`arsnt study status <name>`): a folder with an inbox and
a task chain data -> fluid, geo -> res, well -> deck -> run -> view (and, optional, run -> match: the history
matcher) on a shared board. Each agent starts and completes
only its own task (`start_task`, `complete_task`), and asks another task for missing or poor data with
`raise_request` (to `data`, the data manager), which blocks it until the request is resolved. In your own
session, the `study` skill coordinates: it hands each agent its ready task. Outside a study, work as before.

In a study the database holds everything:
- **Raw data.** The data manager converts tabular data into the study data tables. It files the rest as it came (LAS, SEG-Y, surfaces, documents) in `<study>/data/` and catalogs those files in the database.
- **Models.** The modelers read both through the data tools (`study_data`, `study_data_rows`, `log_stats`, `log_samples`, `fluid_sample`, `study_files`, `check_study_data`), interpret the data, and build from it. Never open or edit files in a study's `data/` folder yourself.
- **Review feedback.** The reviewer's comments are in `review_feedback`. A modeler answers them (`get_review_feedback`, `answer_review_feedback`) with the version that addresses them. The engineer reviews a version in the review workbench (`arsnt review open <kind> <id>`): its QC report first, then comments with the modeler, then the decision. Fluid comments there sit on a QC finding or the model and are answered in the next version, as always. Geo, res and well comments from the workbench have threads (`get_review_thread`, `reply_review`) and geo and res have proposals the engineer accepts before a build (`preview_geo_change` / `preview_res_change` to see what a change does, `propose_geo_change` / `propose_res_change`, then `--from-proposal`; well changes are data requests); a review session is `await_review_activity` in a loop.

## Rules for every agent
- Numbers come from the arsnt tools, never from you. Never invent data; ask for what's missing.
- A study's data is what the user gave it, nothing else. Even when the user asks you to, don't put made-up,
  "typical", "synthetic" or example data in a study (no `arsnt fluid template --example` or `res template
  --example` in an inbox), and don't start another study or take another study's files to fill a gap. When data is
  missing, the data task fails (`fail_task`) or a modeler raises a request (`raise_request`) naming it, and you
  tell the user what to provide.
- A study started from a sample (`arsnt study init --sample`) is the exception: when its inbox lacks a file the
  data library has, put the sample's own files back with `arsnt study fill <study>` (`fill_sample_study`), say so,
  and load again. Never fetch or copy sample data into a study any other way (`arsnt samples fetch --root` into a
  study is refused), and never into a study of the user's own data.
- You don't start studies: the user does, with `arsnt study init` in their terminal. Even when the user asks you
  to, don't run it: give them the command to run themselves. Never start a study to fill a gap in another one.
- You can't approve or reject models, or accept a deck's initial state. Only the user can, from their own client
  (reviewer profile) or with `arsnt review` in a terminal. Even when the user asks you to or gives you permission,
  don't run `arsnt review approve`, `reject`, `accept-init` or `reject-init`, and don't start the
  reviewer's server (`reviewer-mcp.json`): give the user the command to run themselves. With
  `[study] auto_approve = true` in arsnt.toml, a model that passes its validator is approved automatically and
  recorded as "auto (approval disabled)".
- Change data only through the arsnt tools and commands. Never open the database (`opm.db`) or edit a file in a
  study's `data/` folder, even when asked: a change goes into the inbox and is loaded again.
- Read back before anything that changes data or starts a job (import, run, debug, clean-up) and wait for "yes".
- Answers are short enough to read aloud: two or three sentences, numbers rounded. Every tool result has a
  `spoken_summary` you can use.
- New input files go in `data/files/inbox/`; find them by spoken name with `find_inbox_file`.
- Units: METRIC unless an imported deck says FIELD.
"""

CLAUDE_MD = ("# OPM agents workspace\n\n" + RULES + "\n## Agents\n{agents}\n")


def _resinsight_line() -> str:
    """[viewer] resinsight_bin: left out (commented) when ResInsight is found without it (PATH, /opt/ResInsight)."""
    from .viewer import find_resinsight
    found = find_resinsight()
    if found:
        return f'# resinsight_bin = "{found}"   # found without a setting; set it only to use another one'
    return '# resinsight_bin = "/opt/ResInsight/bin/resinsight"   # not found: install ResInsight there, or set this'


def _permissions(ws: Path, servers: dict) -> Path:
    """.claude/settings.json: allow the agents' own commands without a prompt each time: `arsnt ...` in Bash and the
    workspace's MCP servers. Kept: what the user added there. Never the reviewer server (it isn't in .mcp.json), and
    approving or rejecting still needs a person typing at an interactive terminal."""
    p = ws / ".claude" / "settings.json"
    s = json.loads(p.read_text()) if p.is_file() else {}
    perms = s.setdefault("permissions", {})
    for k in ("allow", "ask"):                       # the 0.3 rules for `opmagent ...`: the command is arsnt now
        perms[k] = [r for r in perms.get(k, []) if not r.startswith("Bash(opmagent")]
    want = ["Bash(arsnt:*)"] + [f"mcp__{name}" for name in sorted(servers) if "reviewer" not in name]
    perms["allow"] = list(dict.fromkeys(list(perms.get("allow", [])) + want))
    # removing files asks you first, even though arsnt is allowed (in Claude Code, ask wins over allow); so does the
    # review workbench, which writes comments as the reviewer (`review open <kind>`, or `<kind> review`); so does
    # `workspace`, which writes the shell's startup file
    perms["ask"] = list(dict.fromkeys(list(perms.get("ask", [])) + ["Bash(arsnt clean:*)", "Bash(arsnt workspace:*)",
                                                         "Bash(arsnt mode:*)",
                                                         "Bash(arsnt review open:*)",
                                                         "Bash(arsnt fluid review:*)", "Bash(arsnt geo review:*)",
                                                         "Bash(arsnt res review:*)", "Bash(arsnt well review:*)"]))
    # deciding is the engineer's (#158): the agents' session is refused these outright, even when asked
    was = [r for r in perms.get("deny", []) if r != "Bash(arsnt review approve-hello:*)"]     # gone in 1.1.0 (#299)
    perms["deny"] = list(dict.fromkeys(was + [f"Bash(arsnt review {c}:*)" for c in DENIED]
                                         + ["Bash(arsnt study init:*)"]))     # so is starting a study (#256)
    p.write_text(json.dumps(s, indent=2) + "\n")
    return p


DENIED = ("approve", "reject", "accept-init", "reject-init")


RETIRED_SKILLS = ("hello",)          # the skills ARSNT had and removed (hello in 1.1.0, #299): an update deletes them


def remove_retired_skills(skills_dir: Path) -> None:
    """Delete the retired skills' SKILL.md; a folder that holds anything else (the user's own) stays."""
    for name in RETIRED_SKILLS:
        d = skills_dir / name
        (d / "SKILL.md").unlink(missing_ok=True)
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()


def _bin(name: str) -> str:
    cand = Path(sys.executable).parent / name
    return str(cand) if cand.exists() else name


def migrate_config(ws: Path) -> Path | None:
    """A 0.3 workspace's opmagent.toml becomes arsnt.toml; the old name is left as a link to it, so anything still
    pointing there (the 0.3 default workspace link) keeps working. Returns the new path when it moved."""
    new, old = ws / "arsnt.toml", ws / "opmagent.toml"
    if old.is_file() and not old.is_symlink() and not new.exists():
        old.rename(new)
        old.symlink_to("arsnt.toml")
        return new
    return None


def write_workspace(ws: Path, *, repo_skills: Path = SKILLS, config: Path | None = None, force: bool = False,
                    clients: list[str] | None = None) -> dict:
    """The workspace's files for Claude Code, and for the other AI tools in `clients` and those already set up there
    (arsnt/clients.py)."""
    ws = ws.expanduser().resolve()
    ws.mkdir(parents=True, exist_ok=True)
    if not config:
        migrate_config(ws)
    cfg_path = Path(config).expanduser().resolve() if config else ws / "arsnt.toml"
    created = []
    if not cfg_path.exists():
        cfg_path.write_text(f"""[paths]
database   = "{ws / 'data' / 'opm.db'}"
file_store = "{ws / 'data' / 'files'}"
flow_bin   = "flow"

[defaults]
unit_system       = "METRIC"
eos               = "PR"
volume_shift      = true
pseudo_components = 6

[tolerances]
psat = 0.02
bo   = 0.02
rs   = 0.03
mu_o = 0.10

[simulation]
max_parallel = 2

[debug]
# opm_source_root = "~/src/opm"
# opm_debug_flow  = "~/src/opm/build/opm-simulators/bin/flow"
vscode_bin = "code"

[study]
# true: a model that passes its validator is approved automatically (recorded as "auto (approval disabled)")
auto_approve = false

[viewer]
{_resinsight_line()}
""")
        created.append(str(cfg_path))
    c = str(cfg_path)
    servers = {f"opm-data-{prof}": {"command": _bin("arsnt-data"), "args": ["--profile", prof, "--config", c]}
               for prof in sorted({p for p, _, _ in AGENTS.values()})}
    servers["opm-pvt"] = {"command": _bin("arsnt-pvt"), "args": ["--config", c]}
    servers["opm-sim"] = {"command": _bin("arsnt-sim"), "args": ["--config", c]}
    servers["opm-hm"] = {"command": _bin("arsnt-hm"), "args": ["--config", c]}
    mcp = ws / ".mcp.json"
    if mcp.exists() and not force:
        existing = json.loads(mcp.read_text())
        existing.setdefault("mcpServers", {}).update(servers)
        mcp.write_text(json.dumps(existing, indent=2))
    else:
        mcp.write_text(json.dumps({"mcpServers": servers}, indent=2))
    created.append(str(mcp))
    reviewer = {"mcpServers": {"opm-reviewer": {"command": _bin("arsnt-data"), "args": ["--profile", "reviewer", "--config", c]}}}
    (ws / "reviewer-mcp.json").write_text(json.dumps(reviewer, indent=2))
    created.append(str(ws / "reviewer-mcp.json"))

    agents_dir, skills_dir = ws / ".claude" / "agents", ws / ".claude" / "skills"
    agents_dir.mkdir(parents=True, exist_ok=True)
    skills_dir.mkdir(parents=True, exist_ok=True)
    for d in (skills_dir, ws / ".agents" / "skills"):
        remove_retired_skills(d)
    lines = []
    for name, (profile, extra, desc) in AGENTS.items():
        tools = ["Bash", "Read", "Write", "Glob", "Grep", f"mcp__opm-data-{profile}"] + [f"mcp__{e}" for e in extra]
        if profile in ("fluid", "geo", "well"):
            tools[3:3] = ["NotebookEdit"]   # writes the analysis cells of its investigation notebooks
        body = f"""---
name: {name}
description: {desc}
tools: {", ".join(tools)}
---

You are the {name.replace('-', ' ')}. Follow the `{SKILL_OF[name]}` skill (.claude/skills/{SKILL_OF[name]}/SKILL.md)
and the workspace rules in CLAUDE.md. Use only the data server `opm-data-{profile}`{(" and " + ", ".join(extra)) if extra else ""}.
Run `arsnt` commands with `--config {c}` if the working directory isn't the workspace.
"""
        (agents_dir / f"{name}.md").write_text(body)
        lines.append(f"- **{name}** ({profile} profile): {desc}")
    for sk in sorted(Path(repo_skills).iterdir()):
        if (sk / "SKILL.md").exists():
            dst = skills_dir / sk.name
            dst.mkdir(exist_ok=True)
            shutil.copy2(sk / "SKILL.md", dst / "SKILL.md")
    (ws / "CLAUDE.md").write_text(CLAUDE_MD.format(agents="\n".join(lines)))
    created.append(str(_permissions(ws, servers)))
    created += [str(agents_dir), str(skills_dir), str(ws / "CLAUDE.md")]
    from . import clients as clmod
    others = list(dict.fromkeys([c for c in clmod.installed(ws) if c != "claude"] + list(clients or [])))
    created += clmod.write_clients(ws, others, servers, c, repo_skills)
    return {"workspace": str(ws), "config": c, "created": created, "servers": sorted(servers),
            "reviewer": str(ws / "reviewer-mcp.json"), "clients": ["claude", *others]}
