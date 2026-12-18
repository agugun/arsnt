#!/usr/bin/env bash
# A workspace made by a release, with a whole study in it, for the upgrade test (#157; tests/test_upgrade_releases.py).
#
# The release's own code, from its tag, in its own virtual environment, runs its end-to-end study test
# (tests/test_study_e2e.py: data, the four models with a rejection and a rebuild, approvals, the deck and its initial
# state, the run, the history match and its confirmation). The test's workspace becomes the fixture:
#
#   arsnt-upgrade-<version>.tar.gz   test_study_full_cycle0/{opm.db, files/, raw/} and manifest.json
#
# It is made under /tmp/arsnt-upgrade/<version>, the path its database stores and the upgrade test restores it at.
# Kept as an asset of the GitHub release `upgrade-fixtures` (gh release upload upgrade-fixtures <archive>).
#
# Usage: tools/upgrade_fixture.sh <tag|HEAD> [out folder]     needs OPM Flow and Java, as the e2e test does
#   PYTHON=python3.12   the Python for the virtual environment (default python3)
set -euo pipefail

TAG="${1:?usage: tools/upgrade_fixture.sh <tag|HEAD> [out folder]}"
OUT="$(mkdir -p "${2:-.}" && cd "${2:-.}" && pwd)"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
SRC="$(mktemp -d)"
trap 'git -C "$REPO" worktree remove --force "$SRC/src" 2>/dev/null || true; rm -rf "$SRC"' EXIT

git -C "$REPO" worktree add --detach -q "$SRC/src" "$TAG"
cd "$SRC/src"
VERSION="$("$PYTHON" -c 'import re; print(re.search(r"__version__ = \"(.+)\"", open("arsnt/__init__.py").read())[1])')"
ROOT="/tmp/arsnt-upgrade/$VERSION"

# 0.8.0 added the forecast task, and its e2e test still expected only view and match after the run (fixed in #157)
sed -i 's/result={"run_id": run1})\["unlocked"\] == \["view", "match"\]/result={"run_id": run1})["unlocked"] in (["view", "match"], ["view", "match", "forecast"])/' \
  tests/test_study_e2e.py
# and expected every task done at the end, the optional forecast too (fixed in #157)
sed -i 's/    assert all(s_ in ("done", "skipped") for s_ in tasks().values()), tasks()/    assert all(s_ in ("done", "skipped") for t_, s_ in tasks().items() if t_ != "forecast"), tasks()/' \
  tests/test_study_e2e.py

"$PYTHON" -m venv "$SRC/venv"
"$SRC/venv/bin/python" -m pip install -q --upgrade pip
"$SRC/venv/bin/python" -m pip install -q -e ".[dev,geo,opm]"

rm -rf "$ROOT" && mkdir -p "$(dirname "$ROOT")"
"$SRC/venv/bin/python" -m pytest -q -n 0 -m e2e -p no:cacheprovider -o tmp_path_retention_policy=all --basetemp="$ROOT" \
  tests/test_study_e2e.py::test_study_full_cycle

WS="$ROOT/test_study_full_cycle0"
STUDIES="$("$PYTHON" -c 'import json, sqlite3, sys; print(json.dumps([r[0] for r in sqlite3.connect(sys.argv[1]).execute("SELECT name FROM studies")]))' "$WS/opm.db")"
cat > "$SRC/manifest.json" <<EOF
{"arsnt": "$VERSION", "tag": "$TAG", "commit": "$(git rev-parse HEAD)", "root": "$WS", "studies": $STUDIES,
 "made_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"}
EOF
ARCHIVE="$OUT/arsnt-upgrade-$VERSION.tar.gz"
tar -czf "$ARCHIVE" -C "$ROOT" --exclude='test_study_full_cycle0/truth' --exclude='test_study_full_cycle0/resinsight' \
  test_study_full_cycle0 -C "$SRC" manifest.json
rm -rf "$ROOT" && mkdir -p "$(dirname "$ROOT")"
echo "ok   $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1)): ARSNT $VERSION, studies $STUDIES"
