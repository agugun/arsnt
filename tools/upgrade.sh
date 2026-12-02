#!/usr/bin/env bash
# Upgrade this clone of ARSNT to the newest release of its channel, reinstall, and refresh the current workspace.
#
#   release channel  (a checkout of a release tag, the default install): the newest vX.Y.Z release
#   main channel     (the main branch): git pull, the latest development
#
# Usage: tools/upgrade.sh
#   VERSION=vX.Y.Z   a given release (also to go back to an older one); implies the release channel
#   CHANNEL=release  move a main checkout to the latest release
#   CHANNEL=main     move a release checkout to the main branch (early adoption)
#   NO_WORKSPACE=1   don't run `arsnt workspace update` on the current workspace afterwards
# tools/install.sh runs with SKIP_APT=1 SKIP_DATA=1 SKIP_RESINSIGHT=1 unless you set them (to 0 to run that part).
set -euo pipefail
# in braces: bash reads all of it before running, since the checkout below replaces this file
{

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ok()   { printf '\033[32mok\033[0m   %s\n' "$*"; }
warn() { printf '\033[33mwarn\033[0m %s\n' "$*"; }
die()  { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }
g() { git -C "$REPO" "$@"; }
# the checkout's own names: arsnt from 0.4, opmagent in 0.3 (VERSION=v0.3.0 goes back to it)
pkg() { if [ -d "$REPO/arsnt" ]; then echo arsnt; else echo opmagent; fi; }
cli() { "$REPO/.venv/bin/$(pkg)" "$@"; }

[ -d "$REPO/.git" ] || die "$REPO isn't a git clone: install with tools/get.sh"
[ -z "$(g status --porcelain --untracked-files=no)" ] || die "$REPO has local changes: commit or stash them first"

branch="$(g symbolic-ref --short -q HEAD || true)"
if [ -n "${VERSION:-}" ]; then CHANNEL=release
elif [ -z "${CHANNEL:-}" ]; then
  case "$branch" in
    main) CHANNEL=main ;;
    "")   CHANNEL=release ;;
    *)    die "$REPO is on branch '$branch', not a release or main: set CHANNEL=release or CHANNEL=main" ;;
  esac
fi
# from inside $REPO: python -c imports from the current folder first, which could be another clone
before="$(cd "$REPO" && python3 -c "from $(pkg).release import describe; print(describe())" 2>/dev/null || g rev-parse --short HEAD)"

g fetch -q --tags --force origin
case "$CHANNEL" in
  release)
    tag="${VERSION:-$(g tag -l 'v*' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)}"
    [ -n "$tag" ] || die "no release yet: CHANNEL=main follows the main branch"
    g rev-parse -q --verify "refs/tags/$tag" >/dev/null || die "no release $tag"
    g -c advice.detachedHead=false checkout -q "refs/tags/$tag"
    ;;
  main)
    g checkout -q main
    g pull -q --ff-only origin main
    ;;
  *) die "CHANNEL is release or main, not '$CHANNEL'" ;;
esac

export SKIP_APT="${SKIP_APT-1}" SKIP_DATA="${SKIP_DATA-1}" SKIP_RESINSIGHT="${SKIP_RESINSIGHT-1}"
for v in SKIP_APT SKIP_DATA SKIP_RESINSIGHT; do [ "${!v}" != 0 ] || unset "$v"; done
"$REPO/tools/install.sh"

after="$(cli --version)"
printf '\nfrom: %s\nto:   %s\n' "$before" "$after"

if [ -z "${NO_WORKSPACE:-}" ]; then
  ws="$(cd "$REPO" && "$REPO/.venv/bin/python" -c "from $(pkg).workspace import current_workspace as c; print(c()[0] or '')" 2>/dev/null || true)"
  if [ -z "$ws" ]; then
    warn "no current workspace: run 'arsnt workspace update <folder>' for each workspace"
  elif ! grep -q "\"$REPO/.venv/bin/" "$ws/.mcp.json" 2>/dev/null; then
    # another install's workspace (the other of arsnt's user and dev modes): updating it would move it to this one
    warn "the current workspace $ws runs another install: not updated ('arsnt mode' shows which)"
  else
    cli workspace update "$ws" \
      || warn "workspace not updated: run 'arsnt workspace update $ws'"
  fi
fi
echo "Read what changed in $REPO/CHANGELOG.md (some releases need a fresh database), and restart Claude Code in the workspace."
exit
}
