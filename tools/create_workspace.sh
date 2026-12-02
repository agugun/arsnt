#!/usr/bin/env bash
# Create an agents' workspace: config, database, file store, MCP servers (.mcp.json), agents and skills (.claude/),
# CLAUDE.md, and the reviewer server for your own client (reviewer-mcp.json). Then check it and run hello.
# A wrapper around `opmagent workspace create|update` (same steps; its flags match the variables below) that uses
# this repo's environment, so the workspace's MCP servers run this repo's code.
#
# Usage: tools/create_workspace.sh [workspace]          (default: ~/opm-agents; must not exist yet)
#        tools/create_workspace.sh --update [workspace]  after a git pull: refresh the agents, skills, MCP servers
#                                                         and CLAUDE.md; keeps opmagent.toml, the database and the data
#                                                         (no folder: the current workspace, $OPWS or the default)
#   AUTO_APPROVE=1     approve models that pass their validator ([study] auto_approve = true); default: you approve
#   RESINSIGHT=<path>  the ResInsight launcher, if it isn't on PATH, in /opt/ResInsight or ~/.local/opt/ResInsight
#   SKIP_HELLO=1       don't run hello (the end-to-end check)
#   APPROVE_SERVERS=1  pre-approve the workspace's MCP servers for Claude Code (.claude/settings.local.json);
#                      otherwise Claude Code asks once per server at its first start
#   NO_DEFAULT=1       don't make it the default workspace (~/.config/opmagent/opmagent.toml links to its config, so
#                      opmagent works on it from any folder; set only when no default exists yet)
#   NO_OPWS=1          don't add the workspace variables to your shell's startup file (~/.bashrc, or ~/.zshrc for
#                      zsh): OPWS (the workspace) and OPWS_FILES, OPWS_INBOX, OPWS_STUDIES, OPWS_QC, OPWS_RUNS,
#                      OPWS_DECKS, for clean commands (cd $OPWS_RUNS). An OPWS pointing elsewhere is left as it is.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
die() { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

# always this repo's environment, so the workspace's MCP servers run this repo's code
[ -x "$REPO/.venv/bin/opmagent" ] || die "opmagent isn't installed in $REPO/.venv: run $REPO/tools/install.sh first"
# shellcheck disable=SC1091
source "$REPO/.venv/bin/activate"

if [ "${1:-}" = "--update" ]; then
  shift
  args=(update)
  [ -z "${1:-}" ] || args+=("$1")             # no folder: the current workspace ($OPWS, else the default)
  [ -z "${APPROVE_SERVERS:-}" ] || args+=(--approve-servers)
  [ -z "${NO_OPWS:-}" ] || args+=(--no-opws)
else
  args=(create "${1:-$HOME/opm-agents}")
  [ -z "${AUTO_APPROVE:-}" ] || args+=(--auto-approve)
  [ -z "${RESINSIGHT:-}" ] || args+=(--resinsight "$RESINSIGHT")
  [ -z "${APPROVE_SERVERS:-}" ] || args+=(--approve-servers)
  [ -z "${NO_DEFAULT:-}" ] || args+=(--no-default)
  [ -z "${NO_OPWS:-}" ] || args+=(--no-opws)
  [ -z "${SKIP_HELLO:-}" ] || args+=(--skip-hello)
fi
exec opmagent workspace "${args[@]}"
