#!/usr/bin/env bash
# Install ARSNT. Attached to every GitHub release, so this always installs the latest one:
#
#   curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
#
# On Ubuntu 24.04 or newer it installs the apt package from ARSNT's own signed repository (#140): it adds the
# repository's key and source, and the OPM PPA, then `apt install arsnt` brings ARSNT (with its own Python, in
# /opt/arsnt), Java 17 and OPM Flow. `sudo apt upgrade` upgrades it from then on;
# `sudo apt remove arsnt` removes it and leaves your workspaces alone. (22.04 isn't supported: the OPM PPA no longer
# builds OPM Flow for it.)
#
#   VERSION=vX.Y.Z      a given release instead of the latest (apt then stays on it)
#   NO_PPA=1            don't add the OPM PPA (OPM Flow from elsewhere)
#   ARSNT_APT_URL=...   the apt repository (default: the latest release's files; the tests use a local folder)
#   ARSNT_OS_RELEASE=   the os-release file to read (default: /etc/os-release; for the tests)
#   ARSNT_APT_PREFIX=   where the package installs (default: /opt/arsnt; for the tests)
#   ARSNT_APT_SOURCES_DIR=  apt sources.list.d folder to inspect for an enabled OPM PPA (default: /etc/apt/sources.list.d; for the tests)
#   ARSNT_PPA_TRIES=    tries at adding the OPM PPA when Launchpad doesn't answer (default 4), ARSNT_PPA_WAIT= the
#                       first wait between them in seconds (default 10, then doubled; the tests use 0)
#
# Then it makes the agents' workspace, ~/ars-agents (#239): `arsnt workspace create`, checked by `arsnt doctor`;
# or `arsnt workspace update` when it's there already (after an upgrade, say).
#
#   WORKSPACE=<folder>  the workspace (default: ~/ars-agents)
#   NO_WORKSPACE=1      only install; no workspace
#   CLIENT=<tools>      required without a terminal for new workspaces: none for command line only,
#                       or claude, codex, antigravity (comma-separated)
#   ARSNT_TTY=          where the questions are asked (default: /dev/tty; for the tests)
#
# ARSNT Studio, the desktop workbench (#402), is optional, like OPM Flow: it has its own releases and apt repository
# (agugun/arsnt-studio, signed with ARSNT's key). get.sh adds that source and installs `arsnt-studio` after ARSNT;
# if that fails, ARSNT stays installed and get.sh says so. `arsnt doctor` reports it.
#
#   WITH_STUDIO=1       install it too; WITH_STUDIO=0: don't. Unset: asked at the terminal (Enter: no); without a
#                       terminal, not installed. `sudo apt remove arsnt-studio` removes it alone.
#   ARSNT_STUDIO_APT_URL=  Studio's apt repository (default: its latest release's files; the tests use a folder)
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
STUDIO_APT_URL="${ARSNT_STUDIO_APT_URL:-https://github.com/agugun/arsnt-studio/releases/latest/download/}"
CHANNEL="${CHANNEL:-release}"
INSTALL="${INSTALL:-apt}"
[ "$CHANNEL" = release ] || INSTALL=clone

ok()   { printf '\033[32mok\033[0m   %s\n' "$*"; }
die()  { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

# ------------------------------------------------------------------ the apt package
# Check whether an enabled official OPM PPA source already exists for the current Ubuntu suite (#437),
# covering both deb822 (.sources) and legacy (.list) apt source files. Prints the matching path if found.
find_opm_ppa_source() {
  local suite="$1" sources_dir="${ARSNT_APT_SOURCES_DIR:-/etc/apt/sources.list.d}"
  [ -n "$suite" ] || return 1
  local f list_files=()
  if [ -z "${ARSNT_APT_SOURCES_DIR:-}" ] && [ -r /etc/apt/sources.list ]; then
    list_files+=(/etc/apt/sources.list)
  fi
  if [ -d "$sources_dir" ]; then
    for f in "$sources_dir"/*.sources; do
      [ -r "$f" ] || continue
      if awk -v suite="$suite" '
        function reset() { seen = 0; enabled = 1; has_deb = 0; has_uri = 0; has_suite = 0; field = "" }
        function check() { if (seen && enabled && has_deb && has_uri && has_suite) found = 1 }
        function handle(fld, val,    n, a, i, u) {
          if (fld == "enabled") {
            sub(/^[[:space:]]+/, "", val); sub(/[[:space:]]+$/, "", val)
            if (tolower(val) == "no" || tolower(val) == "false") enabled = 0
          } else if (fld == "types") {
            n = split(val, a, /[[:space:]]+/)
            for (i = 1; i <= n; i++) if (a[i] == "deb") has_deb = 1
          } else if (fld == "uris") {
            n = split(val, a, /[[:space:]]+/)
            for (i = 1; i <= n; i++) {
              u = a[i]; sub(/\/+$/, "", u)
              if (u ~ /^https?:\/\/ppa\.launchpad(content)?\.net\/opm\/ppa\/ubuntu$/) has_uri = 1
            }
          } else if (fld == "suites") {
            n = split(val, a, /[[:space:]]+/)
            for (i = 1; i <= n; i++) if (a[i] == suite) has_suite = 1
          }
        }
        BEGIN { found = 0; reset() }
        /^[[:space:]]*#/ { next }
        /^[[:space:]]*$/ { check(); reset(); next }
        /^[[:space:]]+/ && field != "" { handle(field, $0); next }
        {
          seen = 1
          pos = index($0, ":")
          if (pos == 0) { field = ""; next }
          field = tolower(substr($0, 1, pos - 1))
          sub(/^[[:space:]]+/, "", field); sub(/[[:space:]]+$/, "", field)
          handle(field, substr($0, pos + 1))
        }
        END { check(); exit (found ? 0 : 1) }
      ' "$f"; then
        printf '%s' "$f"
        return 0
      fi
    done
    for f in "$sources_dir"/*.list; do
      [ -r "$f" ] && list_files+=("$f")
    done
  fi
  if [ "${#list_files[@]}" -gt 0 ]; then
    for f in "${list_files[@]}"; do
      if awk -v suite="$suite" '
        BEGIN { found = 0 }
        {
          line = $0
          sub(/#.*/, "", line)
          sub(/^[[:space:]]+/, "", line)
          if (line == "" || line !~ /^deb[[:space:]]/) next
          sub(/^deb[[:space:]]+/, "", line)
          if (line ~ /^\[/) {
            pos = index(line, "]")
            if (pos == 0) next
            line = substr(line, pos + 1)
            sub(/^[[:space:]]+/, "", line)
          }
          n = split(line, a, /[[:space:]]+/)
          if (n >= 2) {
            u = a[1]; sub(/\/+$/, "", u)
            if (u ~ /^https?:\/\/ppa\.launchpad(content)?\.net\/opm\/ppa\/ubuntu$/ && a[2] == suite) {
              found = 1; exit 0
            }
          }
        }
        END { exit (found ? 0 : 1) }
      ' "$f"; then
        printf '%s' "$f"
        return 0
      fi
    done
  fi
  return 1
}

is_transient_ppa_error() {
  printf '%s' "$1" | grep -qiE \
    'http error 5[0-9][0-9]|502|503|504|429|gateway time-?out|bad gateway|service unavailable|too many requests|timed out|timeout|temporary failure|connection reset|connection refused|could not resolve|network is unreachable|failed to establish a new connection|urlopen error'
}

# The OPM PPA, tried again when Launchpad doesn't answer (#276): add-apt-repository asks launchpad.net about the
# PPA, which at times answers 504 for a few minutes. The waits double: 10, 20, 40 s by default. Non-transient errors
# fail immediately with the underlying diagnostic instead of blaming Launchpad (#437).
add_ppa() {
  local tries="${ARSNT_PPA_TRIES:-4}" wait="${ARSNT_PPA_WAIT:-10}" n=1 err rc
  while :; do
    rc=0
    err="$($sudo add-apt-repository -y ppa:opm/ppa 2>&1 >/dev/null)" || rc=$?
    [ "$rc" -eq 0 ] && return 0
    if ! is_transient_ppa_error "$err"; then
      [ -n "$err" ] && printf '%s\n' "$err" | tail -n 5
      die "couldn't add the OPM PPA (add-apt-repository exited $rc; see above). Fix the error and run this again, or set NO_PPA=1 if OPM Flow is already available"
    fi
    if [ "$n" -ge "$tries" ]; then
      [ -n "$err" ] && printf '%s\n' "$err" | tail -n 3
      die "couldn't add the OPM PPA after $tries tries: Launchpad (launchpad.net), which serves it, didn't answer. It is sometimes busy for a few minutes: run this again later"
    fi
    printf "warn the OPM PPA: Launchpad didn't answer (try %s of %s); trying again in %ss\n" "$n" "$tries" "$wait"
    sleep "$wait"
    n=$((n + 1)) wait=$((wait * 2))
  done
}

install_apt() {
  # Only ID, VERSION_ID and suite codename, read in a subshell: sourcing os-release here would set its VERSION
  # ("24.04.1 LTS (Noble Numbat)") over ours, the release tag, and the apt URL with it (#220).
  local os="${ARSNT_OS_RELEASE:-/etc/os-release}" ID="" VERSION_ID="" SUITE=""
  if [ -r "$os" ]; then
    ID="$(. "$os"; printf '%s' "${ID:-}")"
    VERSION_ID="$(. "$os"; printf '%s' "${VERSION_ID:-}")"
    SUITE="$(. "$os"; printf '%s' "${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}")"
  fi
  [ "${ID:-}" = ubuntu ] && command -v apt-get >/dev/null \
    || die "the apt package is for Ubuntu 24.04 or newer; elsewhere: pipx install \"arsnt[geo,opm]\", or INSTALL=clone"
  [ "${VERSION_ID%%.*}" -ge 24 ] 2>/dev/null \
    || die "Ubuntu ${VERSION_ID:-?} isn't supported: ARSNT needs Ubuntu 24.04 or newer (the OPM PPA builds OPM Flow for those)"
  [ "$VERSION_ID" = 24.04 ] || printf 'warn Ubuntu %s: the package is tested on 24.04\n' "$VERSION_ID"
  # a new workspace: which AI tools (#288), asked now, before the install's long steps; an existing one keeps its own
  if [ -z "${NO_WORKSPACE:-}" ] && [ -z "${CLIENT+x}" ]; then
    local w="${WORKSPACE:-$HOME/ars-agents}"
    w="${w/#\~/$HOME}"
    [ -f "$w/arsnt.toml" ] || CLIENT="$(ask_clients)" || die "Choose CLIENT=claude, none, codex or antigravity"
  fi
  if [ -z "${NO_WORKSPACE:-}" ] && [ -n "${CLIENT+x}" ]; then
    CLIENT="${CLIENT,,}"
    [[ "$CLIENT" =~ ^(none|(claude|codex|antigravity)(,(claude|codex|antigravity))*)$ ]] || die "Choose CLIENT=claude, none, codex or antigravity"
  fi
  [ -n "${WITH_STUDIO:-}" ] || WITH_STUDIO="$(ask_studio)"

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
  if [ -z "${NO_PPA:-}" ]; then
    local opm_source=""
    if opm_source="$(find_opm_ppa_source "$SUITE")"; then
      ok "the OPM PPA (OPM Flow): already enabled ($opm_source)"
    else
      add_ppa
      ok "the OPM PPA (OPM Flow)"
    fi
  fi
  $sudo apt-get update -q
  $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -yq arsnt
  local prefix="${ARSNT_APT_PREFIX:-/opt/arsnt}"
  ok "$("$prefix/bin/arsnt" --version) in $prefix"
  [ "$WITH_STUDIO" = 1 ] && install_studio "$keyring"
  refresh_launcher "$prefix"
  if [ -n "${NO_WORKSPACE:-}" ]; then
    cat <<'EOF'

Installed. Next:
  arsnt workspace create ~/ars-agents        # the agents' workspace (a new one)
  arsnt workspace update                     # or: refresh the current one after an upgrade
Upgrade later with: sudo apt update && sudo apt upgrade
EOF
    return
  fi
  make_workspace "$prefix/bin/arsnt" "${WORKSPACE:-$HOME/ars-agents}"
}

# The agents' workspace (#239), as the Windows installer makes it: created, or updated when it's there, either way
# checked by `arsnt doctor`. A failure says so, with the command to run again.
make_workspace() {
  local arsnt="$1" ws="${2/#\~/$HOME}" verb=create clients c
  [ -f "$ws/arsnt.toml" ] && verb=update
  clients="${CLIENT-}"                         # the AI tools besides Claude Code: asked in install_apt (#288)
  printf '\nThe agents'"'"' workspace: arsnt workspace %s %s%s\n' "$verb" "$ws" "${clients:+ --client $clients}"
  "$arsnt" workspace "$verb" "$ws" ${clients:+--client "$clients"} </dev/null \
    || die "ARSNT is installed, but the workspace wasn't ${verb}d (see above). Again: arsnt workspace $verb $ws"
  if [ "$clients" = none ] || [ -f "$ws/.arsnt-cli" ]; then
    printf 'Command-line workspace ready. Run cd %q && arsnt --help\n' "$ws"
    return
  fi
  printf '\nInstalled, with the agents'"'"' workspace: %s\n' "$ws"
  printf 'Open your AI tool in that folder: the agents, their tools and the skills are there.\n'
  printf '  %-43s# %s\n' "cd $ws && claude" "Claude Code"
  for c in ${clients//,/ }; do
    case "$c" in
      codex) printf '  %-43s# %s\n' "cd $ws && codex" "Codex CLI" ;;
      antigravity) printf '  %-43s# %s\n' "cd $ws && agy" "Antigravity CLI" ;;
    esac
  done
  [ -n "$clients" ] || printf '  %s   # or: antigravity; then open the folder in it\n' \
    "arsnt workspace update $ws --client codex"
  printf 'Upgrade later with: sudo apt update && sudo apt upgrade, then: arsnt workspace update\n'
}

# Read from the terminal because curl | bash uses stdin.
ask_clients() {
  local tty="${ARSNT_TTY:-/dev/tty}" a w out tries=0
  { exec 3<"$tty"; } 2>/dev/null || return 1
  printf '\nChoose a workspace option (comma-separate AI clients, choose 2 alone)\n' >&2
  printf '  1 Claude Code   2 Command line only (no AI client)   3 Codex CLI   4 Antigravity CLI\n' >&2
  while [ "$tries" -lt 3 ]; do
    tries=$((tries + 1))
    printf '> ' >&2
    IFS= read -r a <&3 || break
    out=""
    for w in ${a//,/ }; do
      case "${w,,}" in
        1|claude) out="$out,claude" ;;
        2|none) out="$out,none" ;;
        3|codex) out="$out,codex" ;;
        4|antigravity) out="$out,antigravity" ;;
        *) out="?"; break ;;
      esac
    done
    case "$out," in
      *,none,*) [ "$out" = ",none" ] || out="?" ;;
    esac
    if [ -n "$out" ] && [ "$out" != "?" ]; then exec 3<&-; printf '%s' "${out#,}"; return 0; fi
    printf '  choose 1 to 4, or the tools'"'"' names\n' >&2
  done
  exec 3<&-
  return 1
}

# ARSNT Studio from its own apt source (#402), signed with ARSNT's key (the keyring just installed): optional, so a
# failure warns and leaves ARSNT installed.
install_studio() {
  local keyring="$1" url="$STUDIO_APT_URL"
  case "$url" in */) ;; *) url="$url/" ;; esac
  printf 'Types: deb\nURIs: %s\nSuites: ./\nSigned-By: %s\n' "$url" "$keyring" \
    | $sudo tee /etc/apt/sources.list.d/arsnt-studio.sources >/dev/null
  if $sudo apt-get update -q && $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -yq arsnt-studio; then
    ok "ARSNT Studio (arsnt-studio, from $url): open it from your applications, or run arsnt-studio"
  else
    printf 'warn ARSNT Studio did not install (see above); ARSNT is installed. Later: sudo apt install arsnt-studio\n'
  fi
}

# ARSNT Studio too? (#402) Asked as ask_clients asks: prints 1 for yes, 0 otherwise (Enter, no terminal).
ask_studio() {
  local tty="${ARSNT_TTY:-/dev/tty}" a
  { exec 3<"$tty"; } 2>/dev/null || { printf 0; return 0; }
  printf '\nInstall ARSNT Studio too, the desktop workbench for your studies? [y/N] ' >&2
  IFS= read -r a <&3 || a=""
  exec 3<&-
  case "${a,,}" in y|yes) printf 1 ;; *) printf 0 ;; esac
}

# A launcher in ~/.local/bin/arsnt (`arsnt mode`; tools/install.sh put it there) comes first on PATH. 0.6's knows
# only checkouts, so the package would show as "not installed" and `arsnt` would run the old install: replace it with
# the package's (a link, a development clone's, is left alone), and say how to make the package the user install
# when another one is set (#222).
refresh_launcher() {
  local prefix="$1" launcher="$HOME/.local/bin/arsnt" user_dir
  [ -f "$launcher" ] || return 0
  if [ ! -L "$launcher" ] && grep -q 'runs the right install' "$launcher" && ! grep -q 'def venv_bin(' "$launcher"; then
    "$prefix/bin/python" -c 'import importlib.util as u, shutil, sys; shutil.copyfile(u.find_spec("arsnt.launcher").origin, sys.argv[1])' "$launcher" \
      && chmod +x "$launcher" \
      && ok "the arsnt launcher ($launcher): the package's, in place of an older one that knew only checkouts"
  fi
  user_dir="$("$prefix/bin/python" -c 'import json, sys; print(json.load(open(sys.argv[1]))["user"]["dir"])' \
    "$HOME/.config/arsnt/modes.json" 2>/dev/null)" || return 0
  if [ -n "$user_dir" ] && [ "$user_dir" != "$prefix" ]; then
    printf 'note your user install is %s; to make it this package:\n' "$user_dir"
    printf '       arsnt mode set user-dir %s && arsnt mode user\n' "$prefix"
  fi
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
