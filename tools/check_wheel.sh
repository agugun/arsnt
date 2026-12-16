#!/usr/bin/env bash
# The package as a user gets it from PyPI, checked away from the source tree (#139): build the wheel (or take one),
# install it with its extras in a new virtual environment, and, from an empty folder, make a workspace with
# `arsnt setup`, run `arsnt doctor` and build the example fluid model up to its review; then the suite's tests that take the SPE1
# study through its deck, its initial state and an OPM Flow run, on the installed package. Needs Java 17 and OPM
# Flow, as a user's machine does.
#
#   tools/check_wheel.sh                 build the wheel from this checkout, then check it
#   tools/check_wheel.sh dist/arsnt-X.Y.Z-py3-none-any.whl
#   ONLY_CONTENTS=1                      only check what the wheel holds (the release workflow, the tests)
#   KEEP=1                               keep the scratch folder (its path is printed)
#   PYTHON=python3.12                    the Python for the virtual environment (default python3)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }

TMP="$(mktemp -d)"
if [ -z "${KEEP:-}" ]; then trap 'rm -rf "$TMP"' EXIT; else echo "scratch: $TMP"; fi

if [ $# -ge 1 ]; then
  WHEEL="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
else
  "$PYTHON" -m pip wheel -q --no-deps -w "$TMP/dist" "$REPO" >/dev/null
  WHEEL="$(ls "$TMP"/dist/arsnt-*.whl)"
fi
[ -f "$WHEEL" ] || die "no wheel at $WHEEL"
ok "wheel: $(basename "$WHEEL")"

# Only the arsnt package and its metadata: a stale build/ left by an earlier build is copied into the wheel as it is,
# whatever pyproject.toml's packages.find says (a 0.7.0 test build carried 0.3's opmagent/ that way, #225).
others="$("$PYTHON" - "$WHEEL" <<'PY'
import re, sys, zipfile
tops = sorted({n.split("/")[0] for n in zipfile.ZipFile(sys.argv[1]).namelist()})
print(" ".join(t for t in tops if t != "arsnt" and not re.fullmatch(r"arsnt-[^/]+\.dist-info", t)))
PY
)" || die "can't read $WHEEL as a wheel"
[ -z "$others" ] || die "the wheel holds $(printf '%s/ ' $others)besides the arsnt package: a stale build/? rm -rf build dist and build again"
ok "the wheel holds the arsnt package and its metadata, nothing else"
[ -z "${ONLY_CONTENTS:-}" ] || exit 0

"$PYTHON" -m venv "$TMP/venv"
"$TMP/venv/bin/python" -m pip install -q --upgrade pip
"$TMP/venv/bin/python" -m pip install -q "${WHEEL}[geo,opm]"
BIN="$TMP/venv/bin"

cd "$TMP"                                     # nothing from the source tree on sys.path
where="$("$BIN/python" -c 'import arsnt, pathlib; print(pathlib.Path(arsnt.__file__).parent)')"
case "$where" in "$REPO"*) die "arsnt imports from the source tree ($where), not the wheel" ;; esac
ok "$("$BIN/arsnt" --version) from $where"

skills="$(ls "$where/skills"/*/SKILL.md | wc -l)"
[ "$skills" -ge 12 ] || die "the wheel has $skills skills"
[ -f "$where/launcher.py" ] || die "the wheel has no launcher (arsnt/launcher.py)"
ok "the wheel holds the skills ($skills) and the launcher"

export HOME="$TMP/home"                       # no ~/.config/arsnt, no workspace of the machine's
mkdir -p "$HOME"
WS="$TMP/ws"
"$BIN/arsnt" setup "$WS" >/dev/null
[ "$(ls "$WS"/.claude/skills/*/SKILL.md | wc -l)" -eq "$skills" ] || die "setup didn't copy every skill"
grep -q "$BIN/arsnt-data" "$WS/.mcp.json" || die ".mcp.json doesn't run the installed servers"
ok "arsnt setup: a workspace with every skill, its servers from $BIN"

CFG="$WS/arsnt.toml"
"$BIN/arsnt" --config "$CFG" doctor --workspace "$WS" || die "arsnt doctor"
ok "arsnt doctor passes"

"$BIN/arsnt" mode >/dev/null || die "arsnt mode (the packaged launcher)"
ok "arsnt mode runs the packaged launcher"

cd "$WS"
"$BIN/arsnt" --config "$CFG" fluid template lab.xlsx --example >/dev/null || die "arsnt fluid template"
out="$("$BIN/arsnt" --config "$CFG" fluid build --input lab.xlsx --name EXAMPLE --origin demo 2>&1)" || die "arsnt fluid build: $out"
grep -q "waiting for your review" <<<"$out" || die "the fluid model did not reach the review: $out"
ok "arsnt fluid build: the template's example model built (NeqSim), QC'd and waiting for a person's review"

# the rest of the workflow needs a person to approve; the suite's own tests stand in for that person, so run the ones that
# take the SPE1 study through its deck, its initial state and an OPM Flow run, against the installed package: a
# copy of tests/ away from the source tree, so `import arsnt` is the wheel's
mkdir -p "$TMP/suite"
cp -r "$REPO/tests" "$TMP/suite/tests"
"$TMP/venv/bin/python" -m pip install -q pytest
cd "$TMP/suite"
"$BIN/python" -m pytest -q -p no:cacheprovider -o addopts="" \
  tests/test_spe1_template.py tests/test_init_gate.py tests/test_sim_server.py tests/test_setup.py \
  || die "the SPE1 study's deck, initial state and Flow run tests, on the installed package"
ok "the SPE1 study's deck, initial state and OPM Flow run pass on the installed package"
echo "PASS the wheel installs and works without the source tree"
