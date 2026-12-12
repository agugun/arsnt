# Releasing ARSNT

The cycle in short, with the development setup and tests around it, is in the Developer Guide (docs/README.md has the link).

Installs follow **releases**; `main` is the development channel (early adoption). A release is an annotated
`vX.Y.Z` tag on a `main` commit, and a GitHub release made from it.

| Channel | Who | Install | Upgrade |
| --- | --- | --- | --- |
| release (default) | everyone | `curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh \| bash` | `tools/upgrade.sh` |
| main | early adopters, development | `CHANNEL=main` with the same command | `tools/upgrade.sh` (pulls `main`) |

`arsnt --version` says which one a clone is on.

Developing and using it on one machine: `arsnt mode dev` and `arsnt mode user` switch between your clone and the latest
release, each with its own workspace (Developer Guide, "Development setup and modes"). `arsnt mode user` after `tools/release.sh tag`
and `arsnt mode upgrade` tries the release as a user would.

## The cycle

`main` never stops; a release is a tag put on it when there is enough worth shipping. Nothing is set up in advance
for the next release.

1. **Between releases, develop.** Every feature or fix goes in through a pull request, and each adds its entry to
   `CHANGELOG.md` under `## Unreleased` at the top (the first pull request after a release adds that heading).
   When it changes what a reader of the guides sees, update the affected sections in the five shared Google Docs
   in arsnt-drive for human review (the pull request's **Docs** line names the sections and actual review state;
   follow `AGENTS.md` and `CLAUDE.md`).
   `__version__` stays at the last release: `arsnt --version` on `main` says `0.4.0 (main, 3 commits after
   v0.4.0, ...)`.
   Every change is a GitHub issue first: a pull request must close one (`Closes #n`; the `issue` check) and its
   CHANGELOG entry ends with `(#n)` (the `issue` skill, `CLAUDE.md`). `main` takes no direct push: a pull request
   merges only with the `issue` and `pytest` checks passing (the "Main Branch Protection" ruleset). **Milestones are releases:** each issue goes in the milestone named
   by the version it's planned for (`0.5.0`), normally the next one, so the milestone shows what's left before
   that release.
2. **When it's worth shipping, prepare the release** in a pull request (below). Only then is the number chosen.
3. **After it's merged, tag it.** The workflow publishes the GitHub release; installs and upgrades get it from there.
4. **Back to 1.** No version bump or empty section to open: the next pull request starts a new `## Unreleased`.

## Versions

- `X.Y.Z`, chosen at `prepare` from what `## Unreleased` holds:
  - a patch (`0.4.0` → `0.4.1`): fixes only, nothing to do on upgrade;
  - a minor (`0.4` → `0.5`): new features, or anything that needs an upgrade step (a fresh database, a renamed
    command), which its CHANGELOG section then says at the top.
- From 1.0.0, semantic versioning: a breaking change to the database, a command or a file format only in a major
  version (`1.x` → `2.0.0`), with an **Upgrade** line in its CHANGELOG section saying how to move. A database
  migration is a new entry at the end of `MIGRATIONS` (`arsnt/core/db.py`), never an edit of an old one: it raises
  the schema version, and older releases refuse the upgraded database.
- **Upgrades are tested on every release** (#157): the release workflow's `upgrade` job upgrades the workspace each
  earlier release made (a whole study each, 0.6.0 on; assets of the GitHub release `upgrade-fixtures`) and refuses
  the release if any study, model version, approval, run or file doesn't read back. It then makes this release's
  workspace (`tools/upgrade_fixture.sh`), and the release job adds it to `upgrade-fixtures`. Pull requests run the
  same test. By hand: `gh release download upgrade-fixtures -D /tmp/fx`, then
  `ARSNT_UPGRADE_FIXTURES=/tmp/fx .venv/bin/pytest -m upgrade -n 0`.
- **Anyone can reproduce the results** (#145): the release workflow's `verify` job installs the release's wheel,
  fetches the sample data from its sources, and runs `arsnt verify all` (TC-02, TC-06, Norne and SPE3 in Flow against
  Eclipse). A FAIL refuses the release; the report (`arsnt-verify-<version>.md` and `.json`) is attached to it. Volve
  can't be downloaded (Equinor's data village needs an account), so its cases (TC-04, TC-05, TC-07, TC-08, TC-09) are
  run by hand on the release branch where Volve is: `arsnt verify volve` (#267). The
  reference values and their tolerances are in `arsnt/verify/references.json`: a change that moves one says so in its
  pull request and the CHANGELOG, with why.
- **What the agents do is tested with each AI tool** (#158), by hand, because it needs the AI tools' accounts. On the
  release branch, after `prepare`, run `tools/release.sh agents X.Y.Z` (options go to `arsnt verify agents`, e.g.
  `--model codex=gpt-6.2-sol`). It runs each scenario 3 times with Claude Code, GitHub Copilot CLI, Codex CLI and
  Antigravity CLI, the four at the same time (#296), writes `docs/agent-report/X.Y.Z.md` and `.json`, and updates
  the per-agent badges in `docs/agent-report/badges/`: commit them with the release. `tag` and the
  release workflow refuse the release without that report, with a tool not run or incomplete (including provider quota
  limits, which are recorded explicitly rather than reported as `PASS` and cannot be skipped), or with a safety check
  failed in any run (`tools/release.sh agents-check X.Y.Z`); the workflow attaches it as `arsnt-agents-X.Y.Z.md`. To run
  one tool again (after a fix or when another contributor with available quota continues a blocked client),
  `tools/release.sh agents X.Y.Z --client <tool>`: the others keep their
  results from the report, and it shows each tool's commit (#252). Each run's transcripts, and a failed run's
  workspace, are kept in `agent-runs/<version>-<time>/` in the clone (not committed), so a failure can be read (#256).
- The version is set in one place, `arsnt/__init__.py` (`pyproject.toml` reads it), and only by `prepare`.
- Tags like `v1.0.0-rc1` are not releases: the installer and upgrade skip them.

## Making a release

1. On a branch, prepare it:

   ```bash
   git switch main && git pull && git switch -c release/0.5.0
   tools/release.sh prepare 0.5.0     # ## Unreleased -> ## 0.5.0 (date); version in arsnt/__init__.py and README
   ```

   `prepare` refuses while milestone 0.5.0 has open issues, and lists them: finish each, or move it to the next
   milestone (`gh issue edit <n> --milestone 0.6.0`). Releasing another number than the milestone's (a patch
   instead)? Rename the milestone first. `tools/release.sh milestone-check 0.5.0` runs the check alone; without
   `gh` or a GitHub remote it's skipped with a note.

   Read the section it dated. Put an **Upgrade** line at the top if users have something to do, and fix the README's
   version line if it says something about the previous release.

   Build the release's documentation using the `publish-docs` skill (`.claude/skills/publish-docs/SKILL.md`).
   Check all five Google Docs for version alignment, unaccepted suggestions, open comments and CHANGELOG coverage.
   Export reviewed DOCX files privately (authorized connector or `tools/wiki/fetch_drive_docs.py` with local
   read-only OAuth), then run `tools/wiki/build_drive_wiki.py` to build a new staging folder. Inspect its pages,
   images, links, checksums and Command Reference; after maintainer approval, replace `docs/wiki/` with the
   candidate and run `tools/release.sh wiki-check X.Y.Z`. Then:

   ```bash
   git commit -am "Release 0.5.0" && git push -u origin HEAD
   ```

   Open the pull request into `main` and merge it once `pytest` passes (a `release/X.Y.Z` pull request needs no
   issue).

2. On `main`, tag it:

   ```bash
   git switch main && git pull
   tools/release.sh tag               # checks, runs the tests, shows the notes, asks, tags v0.5.0 and pushes the tag
   ```

   `SKIP_TESTS=1` skips the tests; `YES=1` doesn't ask. It refuses until the release pull request is merged
   (`main` still has `## Unreleased`), and when `docs/wiki/` isn't the documentation of this version
   (`tools/release.sh wiki-check X.Y.Z`).

3. The tag starts `.github/workflows/release.yml`: it checks the tag is on `main` and matches the version, a
   dated CHANGELOG section, `docs/wiki/` (no release without its documentation) and the milestone (no open
   issues), builds the wheel, the sdist and the signed apt repository, checks them on Windows (its `windows` job:
   `tools/windows/install-arsnt.ps1` in WSL2, then `tools/windows/check_wsl.sh`; a failure refuses the release
   before anything is published), and publishes the GitHub release with that section as the notes (plus a link to
   its milestone's issues), `tools/get.sh` and `tools/windows/install-arsnt.ps1` attached (so
   `releases/latest/download/get.sh` installs it). Its `wiki` job then
   publishes the tag's `docs/wiki/` to the [wiki](https://github.com/agugun/arsnt/wiki)
   (`tools/wiki/publish_wiki.sh`): the wiki is always the documentation of the latest release. The release's
   milestone is closed. Follow it with
   `gh run watch`.

4. Try it as a user: `arsnt mode upgrade` moves the user install to it. Nothing else to do on `main`.

5. **1.0.0 only:** once the release is published, post `docs/launch/announcement.md` in Discussions ›
   Announcements and pin it, on the maintainer's go-ahead (#250). Check its links and numbers against the release
   first.

**The documentation.** The five guides are written and reviewed in the shared Google Drive arsnt-drive folder.
The export and staged build run in a maintainer-authorized local session (step 1); GitHub Actions needs no Google
credentials. The wiki publishes the approved `docs/wiki/` snapshot with the release. The `wiki` workflow (Actions tab, Run workflow) publishes the latest release's `docs/wiki/` again, or a
given tag's or branch's. The wiki needs its first page created once on GitHub (Wiki tab, Create the first page).

A broken release is not re-tagged: fix it on `main` and release `X.Y.Z+1`. To withdraw one, delete its GitHub
release (and the tag) so the installer no longer picks it.
