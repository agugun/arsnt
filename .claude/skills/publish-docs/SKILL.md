---
name: publish-docs
description: Build the release's documentation (docs/wiki/) from the ARSNT guides in Claude Docs. Use when asked to publish, export or update the documentation or the wiki, and on every release branch after tools/release.sh prepare (a release is refused without docs/wiki/ for its version). Checks the guides are ready (no unaccepted suggestions, no open comments, every CHANGELOG entry covered), exports them, fetches only new or changed pictures, and runs tools/wiki/build_wiki.py; the release workflow publishes docs/wiki/ to the wiki with the release.
---

# Publish the docs

The guides are written and reviewed in Claude Docs (suggestions, comments, the back and forth); the GitHub wiki
publishes them with each release. You make `docs/wiki/` the guides as they are released; the release workflow
(`.github/workflows/release.yml`) refuses a tag whose `docs/wiki/` is for another version, and its `wiki` job
publishes it. Nothing here writes to the wiki.

| Guide | Claude Docs link | Doc id | Tab (file) id | Body node |
| --- | --- | --- | --- | --- |
| User Guide | https://claude.ai/artifact/NY3YXVNUeaPvYQz9354zT9 | `ae658947-66ea-413f-8ed1-72fd35ac3a68` | `d8f72ea5-f300` | `efa6c0e1-e5d7` |
| Developer Guide | https://claude.ai/artifact/YJTQpNy3WAjp16oEix3enY | `fd7b37fb-8f77-4029-908c-39ac5bba3f25` | `7b95c682-a9eb` | `b7d70670-d3a1` |
| Troubleshooting | https://claude.ai/artifact/VXCxMWY48BjV9Ks91Gynhq | `e6f7900e-a63a-4291-bb15-6d87785a9644` | `79f1037c-bb60` | `be66d2f7-3de4` |
| Test Cases | https://claude.ai/artifact/PrccNBZ4Nm9dKjkJGcBKJq | `b91670c6-e372-4e1f-a771-a7bc8eaa9f72` | `d8c1bbd3-8c9a` | `bf679b46-9c72` |

## When

On the release branch, after `tools/release.sh prepare X.Y.Z`, before the release commit. Between releases only
when asked.

## 1. Ready? (stop and report if not)

Report everything found, in one list, and ask the user how to go on; don't export over open review.

- **Unaccepted suggestions.** A guide `read` (outline or a view) starts with `<pending-suggestions>` while any are
  open; list them (`topic.suggestions` says how). The export takes the text without them.
- **Open comments.** `query( object = "utterance", container = <doc>, payload = {"under": {"object": "node", "id":
  <body node>}} )`: threads not resolved, with their first words and who wrote them.
- **The CHANGELOG is covered.** Read the release's section in `CHANGELOG.md` (just dated by `prepare`). For each
  entry a user or developer would look for in the guides (a command, an option, a step, a changed behaviour), search
  the guide that should have it (`read`, `kind: search`). List the ones no guide mentions; offer to add them,
  as suggestions, before going on.

## 2. Export

For each guide, the docs connector's `export` (`container` = the doc, `file` = the tab id, `format` = `markdown`).
The result is saved to a file; its `data.bytes_b64` is the Markdown. Decode it to `<scratch>/wiki-src/user-guide.md`,
`<scratch>/wiki-src/developer-guide.md`, `<scratch>/wiki-src/troubleshooting.md` and
`<scratch>/wiki-src/test-cases.md`.

## 3. Sources of the pictures

Write `<scratch>/wiki-src/sources.json`: for every picture, by its caption as the export prints it
(`[embedded content: <caption>]`, `[image: <alt>]`):

- **diagram**: the embed with that `caption` in the guide's outline has `ref` `node/<widget id>`; `read` the widget
  (no engine) for its `pub`. Entry: `{"kind": "diagram", "source": "node/<widget id>", "rev": "pub <n>"}`.
- **image**: the `media` block with that `alt` has `blob` `blob/<id>` (blobs don't change).
  Entry: `{"kind": "image", "source": "blob/<id>", "rev": ""}`.

## 4. Fetch only what changed

Run `python3 tools/wiki/build_wiki.py --src <scratch>/wiki-src --out docs/wiki --version <version>` (the version in
`arsnt/__init__.py`). Pictures whose source and rev match the previous build (`docs/wiki/.sources.json`) are reused;
the rest are printed as missing, with the file name to save under `<scratch>/wiki-src/images/`, and the build exits
1 leaving `docs/wiki/` as it was. Fetch those:

- **diagram**: a screenshot `read` of the widget (`engine: widget`, `payload: {"kind": "screenshot"}`); the PNG is
  saved under the tool results: copy it to the file name asked for.
- **image**: `read` the blob (`ref` `{"object": "blob", "id": "<id>"}`) for its `asset`, then the Artifact tool's
  `read` of the guide's link with `path` = the asset id (one per call) saves it: copy it to the file name asked for.

Run the build again: it must print `wiki: ... pictures (N unchanged, reused)` and exit 0.

## 5. Look, then commit with the release

`tools/release.sh wiki-check <version>`; `git diff --stat docs/wiki`, and read `Home.md`, `_Sidebar.md` and the
pages that changed (pages that disappear are sections removed or renamed in the guides). Commit `docs/wiki/` with
the release (the release PR shows its diff for review). The wiki is published when the release is tagged; the `wiki`
workflow (Actions tab, Run workflow) publishes a release's docs again by hand. The wiki's first page must exist on
GitHub once (Wiki tab, Create the first page).
