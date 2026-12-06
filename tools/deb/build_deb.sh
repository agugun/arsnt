#!/usr/bin/env bash
# Build arsnt_X.Y.Z_amd64.deb from a wheel (#140): ARSNT with its own Python under /opt/arsnt, so the one package
# installs on Ubuntu 22.04 and 24.04 alike (22.04's python3 is 3.10, too old). Inside it:
#
#   /opt/arsnt/python/   a standalone CPython (python-build-standalone, installed with uv)
#   /opt/arsnt/          a virtual environment on it, holding arsnt[geo,opm] from the wheel and its dependencies
#   /usr/bin/arsnt       -> /opt/arsnt/bin/arsnt
#
# Built in a scratch folder without root, then moved to /opt/arsnt: the paths the environment wrote (pyvenv.cfg,
# the scripts' first lines, the python links) are rewritten from the scratch folder to /opt/arsnt. The package
# depends only on the C library and Java 17, and recommends OPM Flow 2025.10 or newer (libopm-simulators-bin, from
# the OPM PPA). The PPA builds for 24.04 and newer only, and 22.04's own Flow (2021.10) is too old to satisfy that,
# so on 22.04 runs go through the opm.simulators Python bindings the package holds.
#
#   tools/deb/build_deb.sh dist/arsnt-X.Y.Z-py3-none-any.whl [outdir]      (default outdir: dist/)
#   PYTHON_VERSION=3.12   the standalone Python to bundle
#   VERSION_SUFFIX=...    appended to the package version (tests build a second version to upgrade to)
set -euo pipefail

WHEEL="${1:?usage: tools/deb/build_deb.sh <wheel> [outdir]}"
OUT="${2:-dist}"
PYTHON_VERSION="${PYTHON_VERSION:-3.12}"
PREFIX=/opt/arsnt
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }

[ -f "$WHEEL" ] || die "no wheel at $WHEEL"
WHEEL="$(cd "$(dirname "$WHEEL")" && pwd)/$(basename "$WHEEL")"
command -v uv >/dev/null || die "uv is needed (https://docs.astral.sh/uv/): it installs the standalone Python"
command -v dpkg-deb >/dev/null || die "dpkg-deb is needed (sudo apt install dpkg-dev)"
VERSION="$(basename "$WHEEL" | sed -E 's/^arsnt-([^-]+)-.*/\1/')${VERSION_SUFFIX:-}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ROOT="$TMP/root"
STAGE="$ROOT$PREFIX"
mkdir -p "$STAGE" "$ROOT/usr/bin" "$ROOT/DEBIAN"

# the standalone Python, then a virtual environment on it holding the wheel with every agent's extras
UV_PYTHON_INSTALL_DIR="$STAGE/python" uv python install --no-bin -q "$PYTHON_VERSION"
PY="$(ls "$STAGE"/python/cpython-"$PYTHON_VERSION"*/bin/python"$PYTHON_VERSION" | head -1)"
[ -x "$PY" ] || die "no standalone Python $PYTHON_VERSION in $STAGE/python"
"$PY" -m venv "$STAGE"
"$STAGE/bin/python" -m pip install -q --no-cache-dir --upgrade pip
"$STAGE/bin/python" -m pip install -q --no-cache-dir "${WHEEL}[geo,opm]"
ok "arsnt $VERSION and its dependencies on Python $("$PY" -c 'import platform; print(platform.python_version())')"

# from the scratch folder to /opt/arsnt: links, text files that name it (pyvenv.cfg, the scripts), no bytecode
# (postinst compiles it in place, so tracebacks show /opt/arsnt)
find "$STAGE" -type l | while read -r l; do
  t="$(readlink "$l")"
  case "$t" in "$ROOT"*) ln -sfn "${t#"$ROOT"}" "$l" ;; esac
done
grep -rlI --null -F "$ROOT" "$STAGE/pyvenv.cfg" "$STAGE/bin" | xargs -0 -r sed -i "s#$ROOT##g"
find "$STAGE" -name __pycache__ -type d -prune -exec rm -rf {} +
if grep -rqI -F "$ROOT" "$STAGE/pyvenv.cfg" "$STAGE/bin"; then die "the scratch path is still in the environment"; fi
ln -s "$PREFIX/bin/arsnt" "$ROOT/usr/bin/arsnt"

size="$(du -sk "$ROOT" | cut -f1)"
cat > "$ROOT/DEBIAN/control" <<EOF
Package: arsnt
Version: $VERSION
Architecture: amd64
Maintainer: ARSNT <arsnt@users.noreply.github.com>
Installed-Size: $size
Depends: libc6 (>= 2.31), openjdk-17-jre-headless | java17-runtime-headless
Recommends: libopm-simulators-bin (>= 2025.10), mpi-default-bin
Section: science
Priority: optional
Homepage: https://github.com/agugun/arsnt
Description: reservoir simulation workflow with AI agents as the orchestrator
 ARSNT takes a reservoir study from raw field data to a validated, simulated
 and history-matched model, on open-source software (OPM Flow, NeqSim) and its
 own code, with Claude Code's agents as the orchestrator; a person approves
 every model. This package holds ARSNT and its own Python in /opt/arsnt.
 OPM Flow comes from the OPM PPA (libopm-simulators-bin), else runs use the
 OPM Python bindings it holds.
EOF
cat > "$ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
# bytecode for the environment, written in place (the package ships none)
/opt/arsnt/bin/python -m compileall -q -j 0 /opt/arsnt/lib /opt/arsnt/python >/dev/null 2>&1 || true
EOF
cat > "$ROOT/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
# the bytecode postinst wrote isn't the package's: remove it so the package's folders can go (workspaces, in the
# users' folders, are never touched)
find /opt/arsnt -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
EOF
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm"

DEB="$OUT/arsnt_${VERSION}_amd64.deb"
dpkg-deb --root-owner-group -Zxz -z6 --build "$ROOT" "$DEB" >/dev/null
ok "$DEB ($(du -h "$DEB" | cut -f1), $((size / 1024)) MB installed)"
