---
name: publish-docs
description: Build the GitHub wiki pages (docs/wiki/) from the ARSNT guides in Claude Docs, for a release. Use when asked to publish, export or update the documentation or the wiki, and when preparing a release (tools/release.sh prepare). Exports the User Guide and the Developer Guide, collects their diagrams and pictures, runs tools/wiki/build_wiki.py, and commits docs/wiki/ for a pull request; the release workflow then publishes it to the wiki.
---

# Publish the docs

The guides are written in Claude Docs; the GitHub wiki publishes them, one release at a time. You make
`docs/wiki/` match the guides; the tag's release workflow (`.github/workflows/release.yml`, job `wiki`) pushes it to
the wiki. Nothing here writes to the wiki itself.

| Guide | Claude Docs link | Doc id | Tab (file) id |
| --- | --- | --- | --- |
| User Guide | https://claude.ai/artifact/NY3YXVNUeaPvYQz9354zT9 | `ae658947-66ea-413f-8ed1-72fd35ac3a68` | `d8f72ea5-f300` |
| Developer Guide | https://claude.ai/artifact/YJTQpNy3WAjp16oEix3enY | `fd7b37fb-8f77-4029-908c-39ac5bba3f25` | `7b95c682-a9eb` |

## When

- **At a release:** on the release branch, after `tools/release.sh prepare X.Y.Z` and before the commit, so the
  release's `docs/wiki/` is the guides as they were released.
- **Between releases** only when asked: the wiki changes at the next release anyway.

## Steps

1. **Unaccepted suggestions.** The export takes the guides without unaccepted suggestions. Search each guide for
   them; if there are any, tell the user and ask whether to go on or wait until they are accepted.
2. **Export.** For each guide, the docs connector's `export` (`container` = the doc, `file` = the tab id,
   `format` = `markdown`). The result is large and is saved to a file: its `data.bytes_b64` is the Markdown. Decode
   it to `<scratch>/wiki-src/user-guide.md` and `<scratch>/wiki-src/developer-guide.md`.
3. **List the pictures.** Run
   `python3 tools/wiki/build_wiki.py --src <scratch>/wiki-src --out <scratch>/wiki-try --version <version>`.
   It exits 1 and prints, for every picture it needs, the file name to save under `<scratch>/wiki-src/images/`,
   with its kind and caption.
4. **Diagrams** (`embedded content: <caption>`). Find the embed whose `caption` is that text in the guide's
   outline (`read`, `projection: outline`); its `ref` is `node/<widget id>`. Take a screenshot read of the widget
   (`read`, `engine: widget`, `payload: {"kind": "screenshot"}`): the PNG is saved under the tool results; copy it
   to the file name the builder asked for.
5. **Pictures** (`image: <alt>`). Find the `media` block with that `alt` (`read` with `kind: search` on a word of
   the alt, or the outline): its `blob` is `blob/<id>`. `read` that blob (`ref` `{"object": "blob", "id": "<id>"}`)
   to get its `asset`, then the Artifact tool's `read` of the guide's link with `path` = the asset id saves the
   file; copy it to the file name the builder asked for.
6. **Build** into the repository with the version in `arsnt/__init__.py`:
   `python3 tools/wiki/build_wiki.py --src <scratch>/wiki-src --out docs/wiki --version <version>`. It must print
   `wiki: ... pages ... pictures` and exit 0.
7. **Look at it:** `git diff --stat docs/wiki`, and read `docs/wiki/Home.md`, `_Sidebar.md` and a page or two.
   Pages that disappear are sections removed or renamed in the guides.
8. **Commit** `docs/wiki/` (on the release branch, or a `docs/wiki-*` branch and a pull request) with a CHANGELOG
   line under `## Unreleased` only when it isn't part of a release.

The wiki is published when the release is tagged. To publish a release's docs again, or for the first time, the
`wiki` workflow (Actions tab, Run workflow) publishes `docs/wiki/` of the latest release, or of the tag or branch
given. The wiki must have its first page created once on GitHub (Wiki tab, Create the first page).
