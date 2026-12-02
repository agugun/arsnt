#!/usr/bin/env bash
# Make a release of ARSNT. Installs follow releases (tools/get.sh, tools/upgrade.sh); main is the development
# channel. A release is a vX.Y.Z tag on a main commit; pushing the tag makes the GitHub release
# (.github/workflows/release.yml: checks, wheel and sdist, notes from CHANGELOG.md, get.sh attached).
#
# Usage:
#   tools/release.sh prepare X.Y.Z   on a branch: set the version (arsnt/__init__.py, README) and turn the
#                                    CHANGELOG's "## Unreleased" into "## X.Y.Z (date)"; then commit, PR, merge
#   tools/release.sh tag             on main after the merge: check, run the tests, tag vX.Y.Z and push the tag
#   tools/release.sh notes X.Y.Z     print the CHANGELOG section of X.Y.Z (the release notes)
#   tools/release.sh check X.Y.Z     the checks `tag` makes on the version files, without git (the workflow uses it)
#   tools/release.sh wiki-check X.Y.Z  docs/wiki/ is the documentation of X.Y.Z (the release publishes it to the wiki)
#   SKIP_TESTS=1   tag without running the test suite
#   YES=1          tag without asking
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
ok()   { printf '\033[32mok\033[0m   %s\n' "$*"; }
die()  { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }

version_of_package() { sed -n 's/^__version__ = "\(.*\)"$/\1/p' arsnt/__init__.py; }
valid() { [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "a version is X.Y.Z, not '$1'"; }

# the CHANGELOG section of a version: from its "## X.Y.Z" heading to the next "## " heading, heading left out
notes() {
  awk -v v="$1" '
    /^## / { if (found) exit; split($0, a, " "); if (a[2] == v) { found = 1; next } }
    found { print }
    END { if (!found) exit 1 }' CHANGELOG.md | sed -e '/./,$!d'
}

check() {
  local v="$1" heading
  [ "$(version_of_package)" = "$v" ] || die "arsnt/__init__.py says $(version_of_package), not $v"
  heading="$(grep -m1 -E "^## ${v//./\\.}( |$)" CHANGELOG.md || true)"
  [ -n "$heading" ] || die "CHANGELOG.md has no '## $v' section"
  ! grep -qi unreleased <<<"$heading" || die "CHANGELOG.md still says '$heading': run tools/release.sh prepare $v"
  [ -n "$(notes "$v" | tr -d '[:space:]')" ] || die "the CHANGELOG section of $v is empty"
  ok "version $v: package, CHANGELOG ($heading)"
}

# the release's documentation: docs/wiki/, built from the guides for this version (the publish-docs skill)
wiki_check() {
  local v="$1" built
  [ -f docs/wiki/_Footer.md ] \
    || die "no docs/wiki/: build the release's documentation from the guides on the release branch (ask Claude to publish the docs: the publish-docs skill)"
  built="$(sed -n 's/^ARSNT \([^ ]*\) .*/\1/p' docs/wiki/_Footer.md)"
  [ "$built" = "$v" ] \
    || die "docs/wiki/ is the documentation of ${built:-an unknown version}, not $v: build it again from the guides on the release branch (the publish-docs skill)"
  ok "docs/wiki/: the documentation of $v ($(find docs/wiki -name '*.md' ! -name '_*' | wc -l | tr -d ' ') pages, $(find docs/wiki/images -type f 2>/dev/null | wc -l | tr -d ' ') pictures)"
}

cmd="${1:-}"; shift || true
case "$cmd" in
  notes) valid "${1:-}"; notes "$1" || die "CHANGELOG.md has no '## $1' section" ;;

  check) valid "${1:-}"; check "$1" ;;

  wiki-check) valid "${1:-}"; wiki_check "$1" ;;

  prepare)
    v="${1:-}"; valid "$v"
    [ -z "$(git status --porcelain --untracked-files=no)" ] || die "local changes: commit or stash them first"
    [ "$(git symbolic-ref --short -q HEAD)" != main ] \
      || die "on main: make a branch first (git switch -c release/$v), the release goes in through a pull request"
    ! git rev-parse -q --verify "refs/tags/v$v" >/dev/null || die "v$v is already released"
    sed -i "s/^__version__ = \".*\"$/__version__ = \"$v\"/" arsnt/__init__.py
    sed -i -E "s/^Version [0-9]+\.[0-9]+\.[0-9]+:/Version $v:/" README.md
    today="$(date +%Y-%m-%d)"
    if grep -qE "^## ${v//./\\.} \(unreleased\)" CHANGELOG.md; then
      sed -i -E "0,/^## ${v//./\\.} \(unreleased\)/s//## $v ($today)/" CHANGELOG.md
    elif grep -qE "^## Unreleased" CHANGELOG.md; then
      sed -i -E "0,/^## Unreleased.*/s//## $v ($today)/" CHANGELOG.md
    elif ! grep -qE "^## ${v//./\\.} " CHANGELOG.md; then
      die "CHANGELOG.md has no '## $v (unreleased)' or '## Unreleased' section: write what changed first"
    fi
    check "$v"
    git --no-pager diff --stat
    cat <<EOF

Prepared $v. Next:
  git commit -am "Release $v" && git push -u origin HEAD      # then a pull request into main, and merge it
  git switch main && git pull && tools/release.sh tag         # tags v$v and pushes it: the release is made
EOF
    ;;

  tag)
    v="$(version_of_package)"; valid "$v"; t="v$v"
    [ "$(git symbolic-ref --short -q HEAD)" = main ] || die "releases are tagged on main: git switch main && git pull"
    [ -z "$(git status --porcelain --untracked-files=no)" ] || die "local changes: commit or stash them first"
    git fetch -q --tags origin
    [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "main isn't origin/main: git pull (or push) first"
    if git rev-parse -q --verify "refs/tags/$t" >/dev/null; then
      ! grep -qE "^## Unreleased" CHANGELOG.md \
        || die "$t is already released, and main has '## Unreleased': merge the release pull request first (tools/release.sh prepare X.Y.Z makes it)"
      die "$t already exists"
    fi
    check "$v"
    wiki_check "$v"                  # no release without its documentation (the release workflow checks it too)
    if [ -z "${SKIP_TESTS:-}" ]; then
      [ -x .venv/bin/pytest ] || die "no .venv/bin/pytest: run tools/install.sh, or SKIP_TESTS=1"
      .venv/bin/pytest -q
    fi
    printf '\n----- release notes of %s -----\n' "$t"; notes "$v"; printf -- '-----\n\n'
    if [ -z "${YES:-}" ]; then
      read -r -p "Tag $(git rev-parse --short HEAD) as $t and push it (makes the GitHub release)? [y/N] " a
      [ "$a" = y ] || [ "$a" = Y ] || die "not tagged"
    fi
    git tag -a "$t" -m "ARSNT $v"
    git push origin "refs/tags/$t"
    ok "$t pushed: the release workflow makes the GitHub release (gh run watch, or the Actions tab)"
    ;;

  *) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
