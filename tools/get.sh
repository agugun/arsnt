#!/usr/bin/env bash
# Install ARSNT. Attached to every GitHub release, so this always installs the latest one:
#
#   curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
#
# On Ubuntu (22.04 or 24.04) it installs the apt package from ARSNT's own signed repository (#140): it adds the
# repository's key and source, and the OPM PPA, then `apt install arsnt` brings ARSNT (with its own Python, in
# /opt/arsnt), Java 17 and OPM Flow (on 22.04, which the PPA doesn't build for, ARSNT runs Flow through its OPM
# Python bindings). `sudo apt upgrade` upgrades it from then on; `sudo apt remove arsnt` removes
# it and leaves your workspaces alone.
#
#   VERSION=vX.Y.Z      a given release instead of the latest (apt then stays on it)
#   NO_PPA=1            don't add the OPM PPA (OPM Flow from elsewhere)
#   ARSNT_APT_URL=...   the apt repository (default: the latest release's files; the tests use a local folder)
#
# The clone install, for development and early adoption (as before 0.7): a clone at a release tag, or main, built
# by tools/install.sh.
#
#   INSTALL=clone       the clone install instead of the apt package
#   CHANNEL=main        the main branch (implies INSTALL=clone): the latest development (may break)
#   ARSNT_DIR=<folder>  where to clone (default: ~/arsnt); an existing clone there is moved to the release asked for
#   NO_INSTALL=1        only clone; don't run tools/install.sh
# tools/install.sh's own variables (SKIP_APT=1, SKIP_DATA=1, RUN_TESTS=1, ...) are passed on.
set -euo pipefail

REPO_URL="${ARSNT_REPO:-https://github.com/agugun/arsnt.git}"
RELEASES="https://github.com/agugun/arsnt/releases"
CHANNEL="${CHANNEL:-release}"
INSTALL="${INSTALL:-apt}"
[ "$CHANNEL" = release ] || INSTALL=clone

ok()   { printf '\033[32mok\033[0m   %s\n' "$*"; }
die()  { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

# ------------------------------------------------------------------ the apt package
install_apt() {
  [ -r /etc/os-release ] && . /etc/os-release
  [ "${ID:-}" = ubuntu ] && command -v apt-get >/dev/null \
    || die "the apt package is for Ubuntu (22.04 or 24.04); elsewhere: pipx install \"arsnt[geo,opm]\", or INSTALL=clone"
  case "${VERSION_ID:-}" in
    22.04|24.04) ;;
    *) printf 'warn Ubuntu %s: the package is tested on 22.04 and 24.04\n' "${VERSION_ID:-?}" ;;
  esac
  local sudo=""
  if [ "$(id -u)" -ne 0 ]; then
    command -v sudo >/dev/null || die "run as root, or install sudo"
    sudo=sudo
  fi
  local url="${ARSNT_APT_URL:-}"
  if [ -z "$url" ]; then
    if [ -n "${VERSION:-}" ]; then url="$RELEASES/download/$VERSION/"; else url="$RELEASES/latest/download/"; fi
  fi
  case "$url" in */) ;; *) url="$url/" ;; esac
  local keyring=/usr/share/keyrings/arsnt-archive-keyring.gpg

  $sudo apt-get update -q
  $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -yq ca-certificates curl software-properties-common
  curl -fsSL "${url}arsnt-archive-keyring.gpg" | $sudo tee "$keyring" >/dev/null \
    || die "couldn't download the repository's key from ${url}arsnt-archive-keyring.gpg"
  ok "the repository's key: $keyring ($(gpg --show-keys --with-colons "$keyring" 2>/dev/null | awk -F: '/^fpr:/ {print $10; exit}'))"
  printf 'Types: deb\nURIs: %s\nSuites: ./\nSigned-By: %s\n' "$url" "$keyring" \
    | $sudo tee /etc/apt/sources.list.d/arsnt.sources >/dev/null
  ok "the ARSNT apt source: $url"
  if [ "${VERSION_ID:-}" = 22.04 ]; then
    # the PPA builds OPM Flow for 24.04 and newer only, and 22.04's own (2021.10) is too old: ARSNT runs Flow
    # through the OPM Python bindings in its package instead
    ok "Ubuntu 22.04: OPM Flow runs through ARSNT's OPM Python bindings (the OPM PPA has no 22.04 builds)"
  elif [ -z "${NO_PPA:-}" ]; then
    $sudo add-apt-repository -y ppa:opm/ppa >/dev/null
    ok "the OPM PPA (OPM Flow)"
  fi
  $sudo apt-get update -q
  $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -yq arsnt
  ok "$(arsnt --version) in /opt/arsnt"
  cat <<'EOF'

Installed. Next:
  arsnt workspace create ~/opm-agents        # the agents' workspace (a new one)
  arsnt workspace update                     # or: refresh the current one after an upgrade
Upgrade later with: sudo apt update && sudo apt upgrade
EOF
}

# ------------------------------------------------------------------ the clone install
install_clone() {
  local dir="${ARSNT_DIR:-$HOME/arsnt}" ref
  command -v git >/dev/null || die "git is needed: sudo apt install -y git"

  # the newest vX.Y.Z tag on the remote (pre-releases such as v1.0.0-rc1 are skipped)
  latest_tag() {
    git ls-remote --tags --refs "$REPO_URL" 'v*' | sed 's#.*refs/tags/##' \
      | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1
  }

  case "$CHANNEL" in
    release)
      ref="${VERSION:-$(latest_tag)}"
      [ -n "$ref" ] || die "no release found at $REPO_URL (CHANNEL=main installs the main branch)"
      ;;
    main) ref=main ;;
    *) die "CHANNEL is release or main, not '$CHANNEL'" ;;
  esac

  if [ -d "$dir/.git" ]; then
    [ -z "$(git -C "$dir" status --porcelain --untracked-files=no)" ] \
      || die "$dir has local changes: commit or stash them, or set ARSNT_DIR to another folder"
    git -C "$dir" fetch --tags --force origin
  else
    [ ! -e "$dir" ] || [ -z "$(ls -A "$dir")" ] || die "$dir exists and isn't a clone of ARSNT: set ARSNT_DIR"
    git clone "$REPO_URL" "$dir"
  fi

  if [ "$ref" = main ]; then
    git -C "$dir" checkout -q main
    git -C "$dir" pull -q --ff-only origin main
    ok "ARSNT main ($(git -C "$dir" rev-parse --short HEAD)) in $dir: the development channel"
  else
    git -C "$dir" rev-parse -q --verify "refs/tags/$ref" >/dev/null || die "no release $ref at $REPO_URL"
    git -C "$dir" -c advice.detachedHead=false checkout -q "refs/tags/$ref"
    ok "ARSNT $ref in $dir"
  fi

  if [ -n "${NO_INSTALL:-}" ]; then
    echo "Cloned. Install with: $dir/tools/install.sh"
    exit 0
  fi
  exec "$dir/tools/install.sh"
}

case "$INSTALL" in
  apt)   install_apt ;;
  clone) install_clone ;;
  *)     die "INSTALL is apt or clone, not '$INSTALL'" ;;
esac
