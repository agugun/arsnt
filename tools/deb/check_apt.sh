#!/usr/bin/env bash
# The apt package as a user gets it (#140), in a fresh Ubuntu 24.04 (as root: a container): install it
# with tools/get.sh from a local signed repository, with the workspace it makes (#239), `arsnt doctor` and
# the example fluid model up to its review, and the suite's SPE1 deck, initial state and OPM Flow run tests on the installed package; then upgrade to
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
  said="$(bash "$HERE/.github/scripts/ubuntu-azure-mirror.sh" 2>&1)" || die "$said"
  ok "$said (GitHub Actions)"
fi

SERVED=/srv/arsnt-apt                         # the apt source: the first repository now, the next one later
rm -rf "$SERVED" && cp -r "$REPO" "$SERVED"
USERHOME="$(mktemp -d)"
export HOME="$USERHOME"
WS="$HOME/ars-agents"
cd "$HOME"
CLIENT=claude ARSNT_APT_URL="file://$SERVED/" bash "$HERE/tools/get.sh"       # and the workspace, with doctor (#239)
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
arsnt --config "$WS/arsnt.toml" fluid template lab.xlsx --example >/dev/null || die "arsnt fluid template"
out="$(arsnt --config "$WS/arsnt.toml" fluid build --input lab.xlsx --name EXAMPLE --origin demo 2>&1)" || die "arsnt fluid build: $out"
grep -q "waiting for your review" <<<"$out" || die "the fluid model did not reach the review: $out"
ok "arsnt fluid build: the template's example model built (NeqSim), QC'd and waiting for a person's review"

# the rest of the workflow needs a person to approve; the suite's own tests stand in for that person (a copy of tests/,
# away from the source tree, run by the package's Python)
mkdir -p "$HOME/suite"
cp -r "$HERE/tests" "$HOME/suite/tests"
/opt/arsnt/bin/python -m pip install -q pytest
cd "$HOME/suite"
/opt/arsnt/bin/python -m pytest -q -p no:cacheprovider -o addopts="" \
  tests/test_spe1_template.py tests/test_init_gate.py tests/test_sim_server.py \
  || die "the SPE1 study's deck, initial state and Flow run tests, on the apt package"
ok "the SPE1 study's deck, initial state and OPM Flow run pass on the apt package"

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
