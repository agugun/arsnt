# Working on ARSNT

ARSNT runs the reservoir simulation workflow on open-source software and its own code, with agents as the
orchestrator. This file is for Claude sessions developing it (this clone); the agents' own rules are the workspace's
`CLAUDE.md`, written by `arsnt setup`.

## Changes

- Work on a branch and open a pull request into `main`; never commit to `main`. Each pull request adds its entry
  under `## Unreleased` at the top of `CHANGELOG.md`.
- Before pushing more commits to a pull request's branch, check the pull request is still open
  (`gh pr view <n> --json state`); if it was merged, put the commits on a new branch from `main`.
- Tests: `.venv/bin/pytest -q` (scratch databases only). Releases: `docs/releasing.md`.

## Documentation: the guides

The User Guide and the Developer Guide are written and reviewed in **Claude Docs**, and published to the
**GitHub wiki with each release** (`docs/wiki/`, built by the `publish-docs` skill; `docs/README.md` has the links).

- When a change alters what a user or developer would read in a guide (a command, an option, a step, a behaviour,
  an install or release detail), update the sections it affects **in the same session, as suggestions** in Claude
  Docs, so the user reviews them there: they accept, reject or comment, and you answer in the comment's thread.
- List those sections in the pull request's **Docs** line (`Docs: User Guide › Installation, suggested`), or
  `Docs: none` when nothing a reader sees changed.
- Never edit `docs/wiki/` or the wiki by hand: `docs/wiki/` is rebuilt from the guides on the release branch (ask
  for "publish the docs"), and the release workflow publishes it. A release is refused without it.
