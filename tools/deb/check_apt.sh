#!/usr/bin/env bash
# The apt package as a user gets it (#140), in a fresh Ubuntu 24.04 (as root: a container): install it
# with tools/get.sh from a local signed repository, with the workspace it makes (#239), `arsnt doctor` and
# `arsnt hello` up to its review, and the suite's hello deck, initial state and OPM Flow run tests on the installed package; then upgrade to
# the next version with `apt-get upgrade`, and remove it, which leaves the workspace alone.
#
#   tools/deb/check_apt.sh <repo> <next-repo>
#
# <repo> and <next-repo>: flat repositories made by tools/deb/make_repo.sh, the second with a newer version of the
# package. Needs network for the OPM PPA (OPM Flow) and Ubuntu's archive (Java 17).
set -euo pipefail

REPO="$(cd "${1:?usage: check_apt.sh <repo> <next-repo>}" && pwd)"
NEXT="$(cd "${2:?usage: check_apt.sh <repo> <next-repo>}" && pwd)"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "run as root, in a throwaway Ubuntu (a container): it installs system packages"
. /etc/os-release

# In GitHub Actions, Ubuntu's archive from Azure's mirror, as the runner itself has it (#276): the container's own,
# archive.ubuntu.com, is reached over the internet and is slow at times. Elsewhere the sources stay as they are.
if [ "${GITHUB_ACTIONS:-}" = true ]; then
  mirrored=""
  for f in /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list; do
    [ -f "$f" ] || continue
    sed -i 's#http://archive\.ubuntu\.com/#http://azure.archive.ubuntu.com/#g' "$f"
    if grep -q "azure.archive.ubuntu.com" "$f"; then mirrored="$f"; fi
  done
  [ -n "$mirrored" ] || die "found no archive.ubuntu.com source to point at Azure's mirror"
  ok "Ubuntu's archive: azure.archive.ubuntu.com, in $mirrored (GitHub Actions)"
fi

SERVED=/srv/arsnt-apt                         # the apt source: the first repository now, the next one later
rm -rf "$SERVED" && cp -r "$REPO" "$SERVED"
USERHOME="$(mktemp -d)"
export HOME="$USERHOME"
WS="$HOME/ars-agents"
cd "$HOME"
ARSNT_APT_URL="file://$SERVED/" bash "$HERE/tools/get.sh"       # and the workspace, with doctor and hello (#239)
v1="$(dpkg-query -W -f '${Version}' arsnt)"
ok "Ubuntu $VERSION_ID: arsnt $v1 installed by get.sh; java $(java -version 2>&1 | head -1 | cut -d'"' -f2), flow $(command -v flow)"
command -v flow >/dev/null || die "no OPM Flow: the package recommends it, from the OPM PPA"
[ "$(readlink -f /usr/bin/arsnt)" = /opt/arsnt/bin/arsnt ] || die "/usr/bin/arsnt isn't /opt/arsnt/bin/arsnt"

[ -f "$WS/arsnt.toml" ] && [ -f "$WS/.mcp.json" ] || die "get.sh made no workspace in $WS"
arsnt --config "$WS/arsnt.toml" doctor --workspace "$WS" || die "arsnt doctor"
ok "get.sh made the workspace; doctor"
modes="$(arsnt mode)" || die "arsnt mode"          # captured: grep -q in a pipe would break arsnt's output
grep -q "install    /opt/arsnt" <<<"$modes" || die "arsnt mode doesn't take /opt/arsnt as the user install: $modes"
ok "arsnt mode takes /opt/arsnt as the user install"

cd "$WS"
out="$(arsnt --config "$WS/arsnt.toml" hello --json 2>/dev/null)" || die "arsnt hello: $out"
printf '%s\n' "$out" | /opt/arsnt/bin/python -c '
import json, sys
r = json.loads(sys.stdin.read())
if r.get("stage") != "waiting_for_approval":
    sys.exit("hello did not reach the review: " + str(r.get("spoken_summary")))' || die "arsnt hello"
ok "arsnt hello: the demo models built, QC'd and waiting for a person's review"

# the rest of hello needs a person to approve; the suite's own tests stand in for that person (a copy of tests/,
# away from the source tree, run by the package's Python)
mkdir -p "$HOME/suite"
cp -r "$HERE/tests" "$HOME/suite/tests"
/opt/arsnt/bin/python -m pip install -q pytest
cd "$HOME/suite"
/opt/arsnt/bin/python -m pytest -q -p no:cacheprovider -o addopts="" \
  tests/test_deck_hello.py tests/test_init_gate.py tests/test_sim_server.py \
  || die "the hello deck, initial state and Flow run tests, on the apt package"
ok "the hello study's deck, initial state and OPM Flow run pass on the apt package"

rm -rf "$SERVED" && cp -r "$NEXT" "$SERVED"
apt-get update -q >/dev/null
DEBIAN_FRONTEND=noninteractive apt-get upgrade -yq >/dev/null
v2="$(dpkg-query -W -f '${Version}' arsnt)"
[ "$v2" != "$v1" ] || die "apt-get upgrade left arsnt at $v1"
arsnt --version >/dev/null || die "arsnt after the upgrade"
[ -f "$WS/arsnt.toml" ] && [ -f "$WS/data/opm.db" ] || die "the upgrade touched the workspace"
ok "apt-get upgrade: arsnt $v1 -> $v2, the workspace kept"

DEBIAN_FRONTEND=noninteractive apt-get remove -yq arsnt >/dev/null
[ ! -e /usr/bin/arsnt ] || die "/usr/bin/arsnt is still there after apt-get remove"
[ -f "$WS/arsnt.toml" ] && [ -f "$WS/data/opm.db" ] || die "apt-get remove touched the workspace"
ok "apt-get remove: arsnt gone, the workspace kept"
echo "PASS the apt package on Ubuntu $VERSION_ID"
