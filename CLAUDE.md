# Working on ARSNT

ARSNT runs the reservoir simulation workflow on open-source software and its own code, with agents as the
orchestrator. This file is for Claude sessions developing it (this clone); the agents' own rules are the workspace's
`CLAUDE.md`, written by `arsnt setup`.

## Issues

Bugs, features and ideas are discussed in the conversation first; once agreed, they become GitHub issues, and the
work follows from the issue (the `issue` skill, `.claude/skills/issue/SKILL.md`).

- Draft the issue in chat; publish it (`gh issue create`) only when the user says so in chat. The repository is
  public.
- Working on issue `#n`: read it with its comments first (`gh issue view n --comments`), branch `fix/n-…` or
  `feat/n-…`, write `Closes #n` in the pull request and end the CHANGELOG entry with `(#n)`. Record changes of plan
  as issue comments.
- Milestones are releases, named by version (`0.5.0`): an agreed issue goes in the milestone of the release it's
  planned for, normally the next one. `tools/release.sh prepare` and `tag` refuse while it has open issues; the
  release workflow closes it.
- **Every pull request closes an issue**, a small fix too (its issue can be three lines). The `pr-issue` check fails a
  pull request that closes none; only `release/X.Y.Z` pull requests are exempt.

## Changes

- Work on a branch and open a pull request into `main`; never commit to `main`. Each pull request adds its entry
  under `## Unreleased` at the top of `CHANGELOG.md`.
- `main` is protected (the "Main Branch Protection" ruleset, no bypass): no direct push or force push; a pull request
  merges only with the `issue` and `pytest` checks passing and its branch up to date with `main`.
- Before pushing more commits to a pull request's branch, check the pull request is still open
  (`gh pr view <n> --json state`); if it was merged, put the commits on a new branch from `main`.
- Tests: `.venv/bin/pytest -q` (scratch databases only; in parallel, `-n 0` for one process). QC notebooks run for
  real only in tests marked `qc` (the others get a stand-in, `tests/qc_stand_in.py`): mark a test `qc` when it reads
  a QC report, its findings or counts; `--real-qc` runs them all. Releases: `docs/releasing.md`.

## Documentation: the guides

The User Guide, the Developer Guide, Troubleshooting and Test Cases are written and reviewed in **Claude Docs**, and
published to the **GitHub wiki with each release** (`docs/wiki/`, built by the `publish-docs` skill; `docs/README.md`
has the links).

- When a change alters what a user or developer would read in a guide (a command, an option, a step, a behaviour,
  an install or release detail), update the sections it affects **in the same session, as suggestions** in Claude
  Docs, so the user reviews them there: they accept, reject or comment, and you answer in the comment's thread.
- List those sections in the pull request's **Docs** line (`Docs: User Guide › Installation, suggested`), or
  `Docs: none` when nothing a reader sees changed.
- Never edit `docs/wiki/` or the wiki by hand: `docs/wiki/` is rebuilt from the guides on the release branch (ask
  for "publish the docs"), and the release workflow publishes it. A release is refused without it.
