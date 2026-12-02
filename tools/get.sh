#!/usr/bin/env bash
# Install ARSNT (opmagent) from its latest release: clone the repo at the release tag, then run tools/install.sh.
# Attached to every GitHub release, so this always installs the latest one:
#
#   curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
#
#   ARSNT_DIR=<folder>  where to clone (default: ~/arsnt); an existing clone there is moved to the release asked for
#   VERSION=vX.Y.Z      a given release instead of the latest
#   CHANNEL=main        the main branch instead of a release: early adoption, the latest development (may break)
#   NO_INSTALL=1        only clone; don't run tools/install.sh
# tools/install.sh's own variables (SKIP_APT=1, SKIP_DATA=1, RUN_TESTS=1, ...) are passed on.
set -euo pipefail

REPO_URL="${ARSNT_REPO:-https://github.com/agugun/arsnt.git}"
DIR="${ARSNT_DIR:-$HOME/arsnt}"
CHANNEL="${CHANNEL:-release}"

ok()   { printf '\033[32mok\033[0m   %s\n' "$*"; }
die()  { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

command -v git >/dev/null || die "git is needed: sudo apt install -y git"

# the newest vX.Y.Z tag on the remote (pre-releases such as v1.0.0-rc1 are skipped)
latest_tag() {
  git ls-remote --tags --refs "$REPO_URL" 'v*' | sed 's#.*refs/tags/##' \
    | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1
}

case "$CHANNEL" in
  release)
    REF="${VERSION:-$(latest_tag)}"
    [ -n "$REF" ] || die "no release found at $REPO_URL (CHANNEL=main installs the main branch)"
    ;;
  main) REF=main ;;
  *) die "CHANNEL is release or main, not '$CHANNEL'" ;;
esac

if [ -d "$DIR/.git" ]; then
  [ -z "$(git -C "$DIR" status --porcelain --untracked-files=no)" ] \
    || die "$DIR has local changes: commit or stash them, or set ARSNT_DIR to another folder"
  git -C "$DIR" fetch --tags --force origin
else
  [ ! -e "$DIR" ] || [ -z "$(ls -A "$DIR")" ] || die "$DIR exists and isn't a clone of ARSNT: set ARSNT_DIR"
  git clone "$REPO_URL" "$DIR"
fi

if [ "$REF" = main ]; then
  git -C "$DIR" checkout -q main
  git -C "$DIR" pull -q --ff-only origin main
  ok "ARSNT main ($(git -C "$DIR" rev-parse --short HEAD)) in $DIR: the development channel"
else
  git -C "$DIR" rev-parse -q --verify "refs/tags/$REF" >/dev/null || die "no release $REF at $REPO_URL"
  git -C "$DIR" -c advice.detachedHead=false checkout -q "refs/tags/$REF"
  ok "ARSNT $REF in $DIR"
fi

if [ -n "${NO_INSTALL:-}" ]; then
  echo "Cloned. Install with: $DIR/tools/install.sh"
  exit 0
fi
exec "$DIR/tools/install.sh"
