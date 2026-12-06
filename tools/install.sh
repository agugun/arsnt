#!/usr/bin/env bash
# Install arsnt on Ubuntu (24.04 or newer): system packages, OPM Flow, the repo's virtual environment, the open test decks.
# Run from a clone of this repo (or anywhere: it works on the repo it lives in). Safe to run again.
#
# Usage: tools/install.sh
#   SKIP_APT=1        skip the system packages and OPM Flow (no sudo); the rest still runs
#   SKIP_DATA=1       don't fetch the open decks (SPE1, SPE9, Norne: arsnt samples fetch opm-tests)
#   RUN_TESTS=1       run the test suite at the end (about 7 min; with the open decks, also SPE1/SPE9 round trips)
#   PYTHON=<python>   the interpreter for the virtual environment (default: the system's /usr/bin/python3, else
#                     python3 on PATH; needs 3.11 or newer). An existing .venv is kept: remove it to rebuild.
#   NO_LINK=1         don't link arsnt into ~/.local/bin (then activate .venv to use it)
#   SKIP_RESINSIGHT=1 don't install ResInsight (otherwise, if it isn't found: the latest release into
#                     ~/.local/opt/ResInsight, by tools/install_resinsight.sh)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# the system Python by default: a venv made from a conda or pyenv Python breaks when that Python is updated or removed
if [ -z "${PYTHON:-}" ]; then
  if [ -x /usr/bin/python3 ]; then PYTHON=/usr/bin/python3; else PYTHON=python3; fi
fi
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"

step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
ok()   { printf '\033[32mok\033[0m   %s\n' "$*"; }
warn() { printf '\033[33mwarn\033[0m %s\n' "$*"; }
die()  { printf '\033[31mFAIL\033[0m %s\n' "$*"; exit 1; }

# ------------------------------------------------------------------ 0.3's data folder (open decks, backups)
if [ -d "$DATA_HOME/opmagent" ] && [ ! -L "$DATA_HOME/opmagent" ] && [ ! -e "$DATA_HOME/arsnt" ]; then
  mv "$DATA_HOME/opmagent" "$DATA_HOME/arsnt" && ln -s arsnt "$DATA_HOME/opmagent"
  printf 'ok   %s moved to %s (the old name is a link to it)\n' "$DATA_HOME/opmagent" "$DATA_HOME/arsnt"
fi

# ------------------------------------------------------------------ system packages
if [ -z "${SKIP_APT:-}" ]; then
  # Ubuntu 24.04 or newer: the OPM PPA no longer builds OPM Flow for 22.04, whose own Flow (2021.10) is too old
  [ -r /etc/os-release ] && . /etc/os-release
  [ "${ID:-}" != ubuntu ] || [ "${VERSION_ID%%.*}" -ge 24 ] 2>/dev/null \
    || die "Ubuntu ${VERSION_ID:-?} isn't supported: ARSNT needs Ubuntu 24.04 or newer (or SKIP_APT=1, with Java 17 and OPM Flow 2025.10+ installed yourself)"
  step "System packages (sudo): Python venv, git, Java 17 (NeqSim), gdb"
  sudo apt-get update
  sudo apt-get install -y python3-venv python3-pip git openjdk-17-jdk gdb software-properties-common
  step "OPM Flow (release build) from the OPM packages"
  if command -v flow >/dev/null; then
    ok "flow already installed: $(command -v flow) ($(flow --version 2>/dev/null | head -1))"
  else
    sudo apt-add-repository -y ppa:opm/ppa
    sudo apt-get update
    sudo apt-get install -y mpi-default-bin libopm-simulators-bin
  fi
else
  step "System packages: skipped (SKIP_APT=1)"
fi
command -v java >/dev/null && ok "java: $(java -version 2>&1 | head -1)" || warn "java not found: the fluid modeler (NeqSim) needs Java 17+"
command -v flow >/dev/null && ok "flow: $(command -v flow)" || warn "flow not found: runs fall back to the opm.simulators Python bindings; static and initialisation views need flow"

# ------------------------------------------------------------------ the repo's virtual environment
step "Virtual environment: $REPO/.venv"
"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || die "$PYTHON is $("$PYTHON" --version 2>&1); arsnt needs Python 3.11 or newer (set PYTHON=...)"
[ -x "$REPO/.venv/bin/python" ] || "$PYTHON" -m venv "$REPO/.venv"
# shellcheck disable=SC1091
source "$REPO/.venv/bin/activate"
python -m pip install -q --upgrade pip
# 0.3 was the `opmagent` package: remove it (its editable finder and opmagent-* scripts) before installing arsnt
if python -m pip show -q opmagent >/dev/null 2>&1; then
  python -m pip uninstall -q -y opmagent
  ok "the old opmagent package removed from the venv (the package and command are arsnt now)"
fi
python -m pip install -q -e "$REPO[dev,geo,opm]"     # neqsim, mcp, lasio, gstools, segyio, opm, opm-simulators, nbclient ...
ok "$(arsnt --version 2>&1) in $REPO/.venv ($(python --version), from $(sed -n 's/^home = //p' "$REPO/.venv/pyvenv.cfg"))"

# ------------------------------------------------------------------ arsnt on PATH
if [ -z "${NO_LINK:-}" ]; then
  BIN="$HOME/.local/bin"
  mkdir -p "$BIN"
  # ~/.local/bin/arsnt is a standalone copy of tools/arsnt: it runs the right install's arsnt (the workspace you are
  # in, else the active mode's) and switches modes (arsnt mode), whichever version is on
  if [ -L "$BIN/arsnt" ]; then rm "$BIN/arsnt"; fi
  install -m 755 "$REPO/tools/arsnt" "$BIN/arsnt"
  ok "arsnt on PATH: $BIN/arsnt (runs $REPO/.venv/bin/arsnt unless another mode is on: arsnt mode)"
  case ":$PATH:" in *":$BIN:"*) ;; *) warn "$BIN isn't on PATH: add it (e.g. in ~/.profile), or activate .venv" ;; esac
  # opmagent, the 0.3 name, stays a link to an install's alias: the active mode's, else this one
  owner="$(python3 "$REPO/tools/arsnt" mode link-owner 2>/dev/null || true)"
  if [ -n "$owner" ] && [ "$(cd "$owner" 2>/dev/null && pwd -P)" != "$(cd "$REPO" && pwd -P)" ]; then
    ok "opmagent (the old name) left on $owner, the active mode's install"
  elif [ -e "$BIN/opmagent" ] && [ ! -L "$BIN/opmagent" ]; then
    warn "$BIN/opmagent exists and isn't a link: left as it is"
  else
    ln -sfn "$REPO/.venv/bin/opmagent" "$BIN/opmagent"
  fi
fi

# ------------------------------------------------------------------ ResInsight (the results viewer)
if [ -z "${SKIP_RESINSIGHT:-}" ]; then
  RI="$(python -c 'from arsnt.viewer import find_resinsight; print(find_resinsight() or "")')"
  if [ -n "$RI" ]; then
    step "ResInsight"; ok "ResInsight: $RI"
  else
    step "ResInsight: not found, installing the latest release"
    "$REPO/tools/install_resinsight.sh" || warn "ResInsight not installed: arsnt works without it, only the viewer needs it"
  fi
else
  step "ResInsight: skipped (SKIP_RESINSIGHT=1)"
fi

# ------------------------------------------------------------------ open test decks
if [ -z "${SKIP_DATA:-}" ]; then
  step "Open test decks (SPE1, SPE9, Norne from OPM's opm-tests, ODbL): arsnt samples fetch opm-tests"
  "$REPO/.venv/bin/arsnt" samples fetch opm-tests
  echo "  into $("$REPO/.venv/bin/arsnt" samples where opm-tests); the other sample data: arsnt samples list"
else
  step "Open test decks: skipped (SKIP_DATA=1)"
fi

# ------------------------------------------------------------------ check
step "Check"
for m in neqsim opm.io lasio gstools segyio nbclient mcp; do
  python -c "import $m" 2>/dev/null && ok "python: $m" || warn "python: $m does not import"
done
if [ -n "${RUN_TESTS:-}" ]; then
  step "Test suite"
  ( cd "$REPO" && OPM_TESTS_DIR="$("$REPO/.venv/bin/arsnt" samples where opm-tests)" pytest -q )
fi

cat <<EOF

Installed. Next:
  arsnt workspace create ~/opm-agents        # the agents' workspace (a new one)
  arsnt workspace update                     # or: refresh the current one after an upgrade
  (or $REPO/tools/create_workspace.sh [--update] ~/opm-agents, the same with this repo's environment)
EOF
