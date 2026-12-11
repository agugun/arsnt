---
name: publish-docs
description: Prepare the five reviewed ARSNT Google Docs for the versioned GitHub Wiki release. Export, convert, validate, stage and review the snapshot; never publish directly.
---

# Publish the docs

The five original Google Docs in the maintainer's shared `arsnt-drive` folder are the working guides. Use the folder already authorized by the maintainer; do not create copies or disclose private links. The GitHub Wiki is a release snapshot, not an editing workspace. ChatGPT and Claude must use the same masters. Follow the canonical shared governance in [AGENTS.md](../../../AGENTS.md), including impact tracking, revision-safe edits and human review.

## 1. Review before export

On the release branch after `tools/release.sh prepare X.Y.Z`, inspect the release's CHANGELOG entries and affected guide sections. Stop for unresolved comments, unaccepted suggestions, missing changes or a mismatched documentation baseline. Update only the relevant master sections and preserve the Command Reference unless the maintainer explicitly approves a command-documentation change. Obtain human review before staging. A zero-comment document alone is not an approval.

## 2. Export privately

Install Pandoc and the local tools' dependencies (`python -m pip install -r tools/wiki/requirements-drive.txt`). In a private scratch directory outside the clone, either use the authorized Google Docs connector to export all five reviewed originals as DOCX or use the local read-only exporter:

```bash
python tools/wiki/fetch_drive_docs.py --folder-id "$ARSNT_DRIVE_FOLDER_ID" \
  --client-secrets "$GOOGLE_OAUTH_CLIENT_FILE" --out "$SCRATCH/exports"
```

Use a desktop OAuth client with Drive and Docs APIs enabled. The local exporter requires one exact title per guide, checks comments and suggestions before and after export, compares revisions/metadata, and writes an inventory of hashes. Never commit OAuth files, tokens, DOCX exports, or private folder/document links. If exporting with a connector instead, check all comments, pending suggestions and revisions before and after, and keep an equivalent private review record.

## 3. Build a new staging folder

```bash
python tools/wiki/build_drive_wiki.py --src "$SCRATCH/exports" \
  --out "$SCRATCH/wiki-candidate" --version "$VERSION" --reviewed
```

The flag is an explicit human-review attestation, not automated approval. The converter processes all five guides, including embedded media, tables and monospace content. It rewrites known guide links, checks local image and navigation targets and private URLs, and writes `.drive-sources.json`. Missing documents, version mismatches and invalid outputs stop the build without replacing `docs/wiki/`. The folder must not exist beforehand.

## 4. Review and stage the release snapshot

Compare the candidate with `docs/wiki/`. Inspect Home, sidebar, all renamed/deleted pages, image captions, complex HTML tables, code formatting, math, internal anchors and the Command Reference text. Verify external links as appropriate. Check for private data and unresolved release notes, and obtain maintainer approval. Only then replace the generated `docs/wiki/` with the candidate (including hidden manifest). Keep the original available via Git. Run:

```bash
tools/release.sh wiki-check "$VERSION"
git diff --stat -- docs/wiki
git diff -- docs/wiki
```

Commit the reviewed snapshot on the release branch and use the existing release PR and verification gates. Do not merge, retag, or publish directly on behalf of the maintainer. The existing release workflow publishes the tagged snapshot. The legacy Markdown builder remains available for historical use; new releases use the Drive staging builder.
