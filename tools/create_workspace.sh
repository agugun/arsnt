#!/usr/bin/env bash
# Create an agents' workspace: config, database, file store, MCP servers (.mcp.json), agents and skills (.claude/),
# CLAUDE.md, and the reviewer server for your own client (reviewer-mcp.json). Then check it.
# A wrapper around `arsnt workspace create|update` (same steps; its flags match the variables below) that uses
# this repo's environment, so the workspace's MCP servers run this repo's code.
#
# Usage: tools/create_workspace.sh [workspace]          (default: ~/ars-agents; must not exist yet)
#        tools/create_workspace.sh --update [workspace]  after an upgrade: refresh the agents, skills, MCP servers
#                                                         and CLAUDE.md; keeps arsnt.toml, the database and the data
#                                                         (no folder: the current workspace, $ARSWS or the default)
#   AUTO_APPROVE=1     approve models that pass their validator ([study] auto_approve = true); default: you approve
#   RESINSIGHT=<path>  the ResInsight launcher, if it isn't on PATH, in /opt/ResInsight or ~/.local/opt/ResInsight
#   SKIP_HELLO=1       nothing since 1.1.0, which has no hello to skip (#299)
#   CLIENT=<tools>     the AI tools besides Claude Code (always set up): copilot, codex, antigravity, comma-separated
#                      (#288); unset, a new workspace asks at the terminal; CLIENT=claude: Claude Code only
#   NO_APPROVE_SERVERS=1  don't approve the workspace's MCP servers for Claude Code (.claude/settings.local.json):
#                      Claude Code asks once per server at its first start. (APPROVE_SERVERS=1, approving, is the
#                      default now.)
#   NO_DEFAULT=1       don't make it the default workspace (~/.config/arsnt/arsnt.toml links to its config, so
#                      arsnt works on it from any folder; set only when no default exists yet)
#   NO_ARSWS=1         don't add the workspace variables to your shell's startup file (~/.bashrc, or ~/.zshrc for
#                      zsh): ARSWS (the workspace) and ARSWS_FILES, ARSWS_INBOX, ARSWS_STUDIES, ARSWS_QC, ARSWS_RUNS,
#                      ARSWS_DECKS, for clean commands (cd $ARSWS_RUNS). An ARSWS pointing elsewhere is left as it is.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
die() { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

# always this repo's environment, so the workspace's MCP servers run this repo's code
[ -x "$REPO/.venv/bin/arsnt" ] || die "arsnt isn't installed in $REPO/.venv: run $REPO/tools/install.sh first"
# shellcheck disable=SC1091
source "$REPO/.venv/bin/activate"

if [ "${1:-}" = "--update" ]; then
  shift
  args=(update)
  [ -z "${1:-}" ] || args+=("$1")             # no folder: the current workspace ($ARSWS, else the default)
  [ -z "${NO_APPROVE_SERVERS:-}" ] || args+=(--no-approve-servers)
  [ -z "${NO_ARSWS:-${NO_OPWS:-}}" ] || args+=(--no-arsws)
else
  args=(create "${1:-$HOME/ars-agents}")
  [ -z "${AUTO_APPROVE:-}" ] || args+=(--auto-approve)
  [ -z "${RESINSIGHT:-}" ] || args+=(--resinsight "$RESINSIGHT")
  [ -z "${NO_APPROVE_SERVERS:-}" ] || args+=(--no-approve-servers)
  [ -z "${NO_DEFAULT:-}" ] || args+=(--no-default)
  [ -z "${NO_ARSWS:-${NO_OPWS:-}}" ] || args+=(--no-arsws)
  [ -z "${SKIP_HELLO:-}" ] || args+=(--skip-hello)
fi
[ -z "${CLIENT:-}" ] || args+=(--client "$CLIENT")
exec arsnt workspace "${args[@]}"
