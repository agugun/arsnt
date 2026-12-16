#!/usr/bin/env bash
# ARSNT on Windows (#141), checked inside WSL after tools/windows/install-arsnt.ps1, as the Linux user it made:
# the workspace and `arsnt doctor` (ResInsight for Windows found), the suite's SPE1 deck, initial state and OPM Flow
# run tests on the installed package, `arsnt results open` handing ResInsight for Windows the run by its Windows
# path, and a file on the Windows side (C:\Users\...) catalogued from its Windows path and through a linked inbox.
#
#   tools/windows/check_wsl.sh <tests folder> [workspace]      (default workspace: ~/ars-agents)
set -euo pipefail

TESTS="$(cd "${1:?usage: check_wsl.sh <tests folder> [workspace]}" && pwd)"
WS="${2:-$HOME/ars-agents}"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }
PY=/opt/arsnt/bin/python

[ -n "${WSL_DISTRO_NAME:-}" ] || grep -qi microsoft /proc/sys/kernel/osrelease || die "not in WSL"
. /etc/os-release
ok "WSL ${WSL_DISTRO_NAME:-?}: Ubuntu $VERSION_ID, $(id -un), arsnt $(arsnt --version 2>&1 | awk '{print $NF}'), flow $(command -v flow)"

[ -f "$WS/arsnt.toml" ] || die "no workspace at $WS"
doc="$(arsnt --config "$WS/arsnt.toml" doctor --workspace "$WS")" || { printf '%s\n' "$doc"; die "arsnt doctor"; }
grep -q "ResInsight:.*ResInsight.exe (ResInsight for Windows)" <<<"$doc" \
  || { printf '%s\n' "$doc"; die "arsnt doctor doesn't find ResInsight for Windows"; }
ok "the workspace $WS, arsnt doctor, and ResInsight for Windows: $(grep -o '/mnt/.*ResInsight.exe' <<<"$doc")"

# the suite's tests on the installed package (pytest beside it, not in it: /opt/arsnt is root's)
SUITE="$HOME/suite"
rm -rf "$SUITE" && mkdir -p "$SUITE"
cp -r "$TESTS" "$SUITE/tests"
$PY -m pip install -q --target "$SUITE/lib" pytest
cd "$SUITE"
PYTHONPATH="$SUITE/lib" $PY -m pytest -q -p no:cacheprovider -o addopts="" --basetemp "$SUITE/tmp" \
  tests/test_spe1_template.py tests/test_init_gate.py tests/test_sim_server.py \
  || die "the SPE1 study's deck, initial state and Flow run tests, on the installed package"
ok "the SPE1 study's deck, initial state and OPM Flow run pass in WSL"

# arsnt results open: ResInsight for Windows, given the Flow run by its \\wsl.localhost path
egrid="$(find "$SUITE/tmp" -name '*.EGRID' -path '*run*' | head -1)"
[ -n "$egrid" ] || die "no Flow run output (EGRID) from the tests"
out="$(arsnt --config "$WS/arsnt.toml" results open --case "$egrid" --dry-run)" || die "arsnt results open: $out"
grep -q 'ResInsight.exe' <<<"$out" && grep -qF "\\\\wsl.localhost\\${WSL_DISTRO_NAME}\\" <<<"$out" \
  || die "arsnt results open doesn't hand ResInsight for Windows a Windows path: $out"
ok "arsnt results open: $(grep -o '\\\\wsl.localhost[^ '\'']*' <<<"$out" | head -1)"

# a file on the Windows side: catalogued from its C:\ path, and found through an inbox linked to its folder
$PY - <<'EOF' || die "a Windows file catalogued from its C:\\ path"
import tempfile
from pathlib import Path
from arsnt import wsl
from arsnt.core import db, files
profile = wsl._windows_env("USERPROFILE")
assert profile, "the Windows USERPROFILE isn't readable from WSL (interop off?)"
folder = Path(wsl.linux_path(profile)) / "arsnt-check" / "Exports"
folder.mkdir(parents=True, exist_ok=True)
(folder / "A1.las").write_text("~VERSION INFORMATION\n VERS. 2.0 :\n")
with tempfile.TemporaryDirectory() as t:
    db.init_db(Path(t) / "opm.db")
    con = db.connect(Path(t) / "opm.db")
    fid = files.register_file(con, profile + "\\arsnt-check\\Exports\\A1.las", "well_log")
    path = files.get_file(con, fid)["path"]
    assert path == str(folder / "A1.las"), path
    inbox = Path(t) / "inbox"
    inbox.mkdir()
    (inbox / "exports").symlink_to(folder)
    assert [p.name for p in files.walk_files(inbox)] == ["A1.las"]
print(f"ok   {profile}\\arsnt-check\\Exports\\A1.las catalogued as {path}, and found through a linked inbox")
EOF
echo "PASS ARSNT on Windows, through WSL"
