#!/usr/bin/env bash
# Create an agents' workspace: config, database, file store, MCP servers (.mcp.json), agents and skills (.claude/),
# CLAUDE.md, and the reviewer server for your own client (reviewer-mcp.json). Then check it and run hello.
#
# Usage: tools/create_workspace.sh [workspace]          (default: ~/opm-agents; must not exist yet)
#        tools/create_workspace.sh --update [workspace]  after a git pull: refresh the agents, skills, MCP servers
#                                                         and CLAUDE.md; keeps opmagent.toml, the database and the data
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
UPDATE=""
if [ "${1:-}" = "--update" ]; then UPDATE=1; shift; fi
WS="${1:-$HOME/opm-agents}"
WS="${WS/#\~/$HOME}"

step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
ok()   { printf '\033[32mok\033[0m   %s\n' "$*"; }
die()  { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

# OPWS: the workspace and its busiest folders as shell variables, kept between marker lines in the shell's startup
# file: OPWS, OPWS_FILES, OPWS_INBOX, OPWS_STUDIES, OPWS_QC, OPWS_RUNS, OPWS_DECKS (all derived from OPWS)
OPWS_BEGIN="# >>> opmagent workspace (tools/create_workspace.sh) >>>"
OPWS_END="# <<< opmagent workspace <<<"
opws_block() {   # $1 workspace, $2 its file store
  local files="$2"
  case "$files" in "$1"/*) files="\$OPWS${files#"$1"}" ;; esac
  printf '%s\n' "$OPWS_BEGIN" \
    "export OPWS=\"$1\"" \
    "export OPWS_FILES=\"$files\"" \
    'export OPWS_INBOX="$OPWS_FILES/inbox"       # files for the data manager' \
    'export OPWS_STUDIES="$OPWS_FILES/studies"   # one folder per study, its inbox inside' \
    'export OPWS_QC="$OPWS_FILES/qc"             # QC reports' \
    'export OPWS_RUNS="$OPWS_FILES/runs"         # simulation runs' \
    'export OPWS_DECKS="$OPWS_FILES/decks"       # built decks' \
    "$OPWS_END"
}
register_opws() {
  [ -z "${NO_OPWS:-}" ] || return 0
  local ws="$1" rc="${OPWS_RC:-}" files current
  if [ -z "$rc" ]; then
    case "$(basename "${SHELL:-bash}")" in zsh) rc="$HOME/.zshrc" ;; *) rc="$HOME/.bashrc" ;; esac
  fi
  files=$(sed -n 's/^file_store *= *"\(.*\)"/\1/p' "$ws/opmagent.toml" | tail -1)
  files="${files:-$ws/data/files}"
  current=""
  [ -f "$rc" ] && current=$(sed -n 's/^export OPWS="\{0,1\}\([^"]*\)"\{0,1\}.*/\1/p' "$rc" | tail -1)
  if [ -n "$current" ] && [ "$current" != "$ws" ]; then
    printf '     OPWS unchanged: %s sets it to %s (to point it here, edit that line to %s)\n' "$rc" "$current" "$ws"
  elif [ -n "$current" ] && ! grep -qxF "$OPWS_BEGIN" "$rc"; then
    ok "OPWS=$ws (set in $rc by hand; the folder variables are not added)"
  elif [ -n "$current" ]; then          # ours: rewrite the block, so an older one gains the folder variables
    local tmp
    tmp=$(mktemp)
    awk -v b="$OPWS_BEGIN" -v e="$OPWS_END" '$0==b{skip=1} !skip{print} $0==e{skip=0}' "$rc" > "$tmp"
    opws_block "$ws" "$files" >> "$tmp"
    cat "$tmp" > "$rc" && rm -f "$tmp"
    ok "OPWS=$ws and its folders (OPWS_INBOX, OPWS_STUDIES, OPWS_QC, OPWS_RUNS, OPWS_DECKS) in $rc"
  else
    { printf '\n'; opws_block "$ws" "$files"; } >> "$rc"
    ok "OPWS=$ws and its folders (OPWS_INBOX, OPWS_STUDIES, OPWS_QC, OPWS_RUNS, OPWS_DECKS) added to $rc:"
    printf '     open a new terminal (or: source %s), then e.g. cd $OPWS, ls $OPWS_RUNS\n' "$rc"
  fi
}

# always this repo's environment, so the workspace's MCP servers run this repo's code
[ -x "$REPO/.venv/bin/opmagent" ] || die "opmagent isn't installed in $REPO/.venv: run $REPO/tools/install.sh first"
# shellcheck disable=SC1091
source "$REPO/.venv/bin/activate"
if [ -n "$UPDATE" ]; then
  [ -f "$WS/opmagent.toml" ] || die "$WS has no opmagent.toml: not a workspace (create it without --update)"
  step "Update workspace: $WS"
  opmagent setup "$WS"                       # keeps opmagent.toml (and so the database and data)
  export OPMAGENT_CONFIG="$WS/opmagent.toml"
  register_opws "$WS"
  step "Check (opmagent doctor)"
  opmagent doctor || true
  printf '\nWorkspace updated: %s (agents, skills, MCP servers, CLAUDE.md; opmagent.toml and the data kept).\n' "$WS"
  printf 'Restart Claude Code in it so the agents pick up the new skills and tools.\n'
  exit 0
fi
if [ -e "$WS" ] && [ -n "$(ls -A "$WS" 2>/dev/null)" ]; then
  die "$WS already exists and isn't empty: move it aside (e.g. mv $WS $WS.old) or pick another folder, or --update it"
fi

step "Workspace: $WS"
opmagent setup "$WS"
TOML="$WS/opmagent.toml"
if [ -n "${AUTO_APPROVE:-}" ]; then
  sed -i 's/^auto_approve = false/auto_approve = true/' "$TOML"
  ok "auto-approve on: models that pass their validator are approved, recorded as 'auto (approval disabled)'"
fi
if [ -n "${RESINSIGHT:-}" ]; then
  [ -x "$RESINSIGHT" ] || die "RESINSIGHT=$RESINSIGHT isn't an executable"
  sed -i "s|^#\? *resinsight_bin = .*|resinsight_bin = \"$RESINSIGHT\"|" "$TOML"
  ok "ResInsight: $RESINSIGHT"
fi
if [ -n "${APPROVE_SERVERS:-}" ]; then
  python - "$WS" <<'PY'
import json, sys
from pathlib import Path
ws = Path(sys.argv[1])
servers = sorted(json.loads((ws / ".mcp.json").read_text())["mcpServers"])
p = ws / ".claude" / "settings.local.json"
s = json.loads(p.read_text()) if p.exists() else {}
s["enabledMcpjsonServers"] = sorted(set(s.get("enabledMcpjsonServers", [])) | set(servers))
p.write_text(json.dumps(s, indent=2) + "\n")
print(f"ok   MCP servers pre-approved for Claude Code: {', '.join(servers)}")
PY
fi
DEFAULT="$HOME/.config/opmagent/opmagent.toml"
if [ -z "${NO_DEFAULT:-}" ]; then
  if [ ! -e "$DEFAULT" ] && [ ! -L "$DEFAULT" ]; then
    mkdir -p "$(dirname "$DEFAULT")"
    ln -s "$TOML" "$DEFAULT"
    ok "default workspace: $DEFAULT -> $TOML (opmagent works on it from any folder)"
  else
    printf '     default workspace unchanged: %s -> %s\n' "$DEFAULT" "$(readlink -f "$DEFAULT")"
    printf '     (to make this one the default: ln -sf %s %s)\n' "$TOML" "$DEFAULT"
  fi
fi
export OPMAGENT_CONFIG="$TOML"
register_opws "$WS"

step "Check (opmagent doctor)"
opmagent doctor || true
[ -n "${APPROVE_SERVERS:-}" ] || printf '     (agents warn "server not approved" until Claude Code approves them: it asks once per server at\n      its first start in %s; APPROVE_SERVERS=1 approves them now)\n' "$WS"

if [ -z "${SKIP_HELLO:-}" ]; then
  step "End-to-end check (opmagent hello)"
  cd "$WS"
  opmagent hello | grep -E "^\[(pass|FAIL|wait)\]" || true
  if grep -q '^auto_approve = true' "$TOML"; then
    ok "hello ran to the end (auto-approve)"
  else
    cat <<EOF
     The four hello models wait for your review. Approve them yourself (you type 'approve'), then run hello again;
     it stops once more at the deck's initial state, which you accept the same way before hello runs it:
       cd $WS && opmagent review approve-hello && opmagent hello      # models approved; the deck initialises
       opmagent review approve-hello && opmagent hello                 # initial state accepted; the deck runs
EOF
  fi
fi

cat <<EOF

Workspace ready: $WS
  cd $WS && claude                      # start Claude Code here: the agents, skills and MCP servers are picked up
  /agents                               # check: each agent sees only its own servers
  /opm-doctor                           # or: opmagent doctor (in the workspace)
Reviewer (approve / reject): add the server in $WS/reviewer-mcp.json to YOUR OWN client only, never to this workspace:
  claude mcp add-json opm-reviewer '<the opm-reviewer entry of reviewer-mcp.json>'   (in a session you use yourself)
EOF
