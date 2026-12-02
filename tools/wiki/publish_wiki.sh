#!/usr/bin/env bash
# Publish docs/wiki/ to the repository's GitHub wiki (the <owner>/<repo>.wiki git repository): its pages become
# exactly these. Run by .github/workflows/release.yml at each release and by .github/workflows/wiki.yml by hand.
#
# Usage: tools/wiki/publish_wiki.sh [wiki folder]      (default: docs/wiki)
#   GITHUB_REPOSITORY  owner/name (set in GitHub Actions)
#   GH_TOKEN           a token that may push to the repository (GITHUB_TOKEN with contents: write)
#   WIKI_VERSION       the release, for the commit message
#   WIKI_REMOTE        another git remote to publish to (a test; default: the repository's wiki)
# The wiki must exist: GitHub creates its git repository only when the first page is made on the Wiki tab.
set -euo pipefail

src="${1:-docs/wiki}"
repo="${GITHUB_REPOSITORY:?set GITHUB_REPOSITORY=owner/name}"
if [ -n "${WIKI_REMOTE:-}" ]; then remote="$WIKI_REMOTE"
else remote="https://x-access-token:${GH_TOKEN:?set GH_TOKEN}@github.com/${repo}.wiki.git"; fi
die() { echo "::error::$*" >&2; exit 1; }

[ -f "$src/Home.md" ] || die "no $src/Home.md: build the wiki first (the publish-docs skill, docs/releasing.md)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git clone -q "$remote" "$tmp/wiki" 2>/dev/null \
  || die "can't clone ${repo}.wiki: create the wiki's first page once on GitHub (Wiki tab, Create the first page), then run this again"
# the wiki becomes exactly the folder: pages removed from the guides go from the wiki too
find "$tmp/wiki" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -R "$src"/. "$tmp/wiki/"
cd "$tmp/wiki"
git add -A
if git diff --cached --quiet; then
  echo "wiki unchanged"
  exit 0
fi
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit -q -m "Documentation for ARSNT ${WIKI_VERSION:-(unversioned)}"
git push -q origin HEAD
echo "wiki published: https://github.com/${repo}/wiki ($(git diff --stat HEAD~1 HEAD | tail -1))"
