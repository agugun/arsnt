You develop on a clone of `main` in **dev mode**, beside the latest release in **user mode**; every change goes in through a pull request with its CHANGELOG entry, and users get it at the next release.

## Development setup and modes

Clone and install as in Installation details (Development install), then keep two installs side by side, each with its own workspace and database, and switch with `arsnt mode`:

| Mode | Install | Workspace | For |
| --- | --- | --- | --- |
| `user` | the latest release, `~/arsnt` | `~/opm-agents` (or `~/opm-agents-user` when that one is the dev workspace) | using it as an engineer would, real studies |
| `dev` | your clone, e.g. `~/repo/arsnt` (`main` or a branch) | `~/opm-agents-dev`, or the workspace the clone already runs | developing and trying changes |

```bash
arsnt mode                         # which mode is on; both installs, their versions and workspaces
arsnt mode dev                     # your clone: opmagent on PATH, the default workspace and $OPWS move together
arsnt mode user                    # the latest release (installed, with its workspace, the first time)
arsnt mode sync                    # dev: new dependencies, and the dev workspace's agents and skills from your tree
arsnt mode upgrade                 # the user install to the newest release, and its workspace (from either mode)
arsnt mode set dev-dir ~/repo/arsnt   # also user-dir, user-workspace, dev-workspace
```

- **How it works.** `~/.local/bin/arsnt` is a standalone launcher (`tools/arsnt`, standard library only): inside a workspace it runs that workspace's own install (the one its `.mcp.json` servers run), elsewhere the active mode's, and it handles `arsnt mode` itself, so it can switch back from a release that predates it (a 0.3 install runs as `opmagent`). Settings are in `~/.config/arsnt/modes.json`; on the first run it takes the clone behind `opmagent` on PATH, and the workspace that clone already runs, as the dev mode.
- **Guards.** With modes on, `tools/install.sh` leaves `opmagent` on PATH with the active mode; `tools/upgrade.sh` doesn't update a workspace that runs the other install; `arsnt workspace update` says when it moves a workspace to another install, and `arsnt mode` shows any workspace running the wrong one (`arsnt mode <mode>` fixes it).
- **Day to day.** The clone is installed editable, so the CLI runs your working tree at once. After you change skills, agents, `CLAUDE.md` or dependencies, or after a `git pull`: `arsnt mode sync`, then restart Claude Code in the dev workspace (the MCP servers start with the session). `arsnt --version` names the channel: ` arsnt  ``0.5.0 (main, 3 commits after v0.5.0``, abc1234)`.

## Testing

The suite runs against scratch databases and never sees a real workspace; at 0.5.0 it is 323 tests, run in parallel in about 2 minutes. `tools/release.sh tag` runs it before every release.

```bash
pytest -q                                   # the suite, in parallel (pytest-xdist, up to 8 workers; -n 0 for one process: one test, a debugger)
pytest -q -m e2e                            # a whole study, every decision yours, history match and forecast (~1 min, needs Flow)
OPM_TESTS_DIR=~/.local/share/arsnt/open-data/opm-tests pytest -q                 # also the SPE1 and SPE9 round trips
ARSNT_SLOW=1 OPM_TESTS_DIR=~/.local/share/arsnt/open-data/opm-tests pytest -q -k norne   # Norne (~20 min)
```

**QC notebooks in tests.** A test that builds a model but doesn't read its QC report gets a stand-in for the QC notebook (`tests/qc_stand_in.py`): the same files (the notebook, the HTML report, `qc_summary.json`), written without starting a kernel. Mark a test `@pytest.mark.qc` when it reads a QC report, its findings or its counts: it then runs the real notebook, as the QC notebook tests of every kind and the end-to-end study do. `pytest --real-qc` runs every notebook for real; CI's weekly run does that, over the whole suite.

**In GitHub Actions.** The `tests` workflow (`.github/workflows/tests.yml`) runs the suite (`pytest -q`) on every pull request and every push to `main`. It runs on Ubuntu 24.04 with Java 17 and OPM Flow from the OPM packages, installed as `tools/install.sh` does, so the tests that need `flow` run there too. The pull request shows the result before you merge, and a newer push to the same pull request cancels the older run. The end-to-end study (`-m e2e`) runs every Monday. To run any suite by hand, use the Actions tab: tests, Run workflow, then pick `unit`, `e2e` or `all`. The opm-tests decks (SPE1, SPE9, Norne) stay local.

**Docs-only changes and where OPM Flow comes from.** A pull request that changes only docs (`docs/`, Markdown at the top level, `testing/*.md`, `LICENSE`, the issue and pull request templates) passes its `pytest` check in seconds without installing anything. The job still runs, because the ruleset requires that check. Anything else runs the full suite: code, tests, skills, the `testing/` scripts, workflows. OPM Flow comes from OPM's own Docker image (the release pinned in .github/scripts/opm-flow-from-docker.sh: move it to each new OPM release in a pull request of its own), not from Launchpad; the OPM PPA is the fallback if Docker Hub fails. Java 17 comes from `actions/setup-java`.

The engineer-facing scenarios in `testing/` each run in a fresh temporary workspace and print PASS or FAIL per step (`NO_VIEWER=1` without a desktop): `spe9_loop.sh` (the SPE9 reverse loop, \~30 s), `geo_static_view.sh` (\~25 s), `init_view.sh` (\~45 s), `geo_review_loop.sh` (the geo, res and well review loops, 47 checks, \~50 s) and `hm_norne.py`.

## Releases

Installs follow releases; `main` is the development channel. A release is an annotated `vX.Y.Z` tag on a `main` commit and the GitHub release made from it. The full steps are in [docs/releasing.md](https://github.com/agugun/arsnt/blob/main/docs/releasing.md).

1. **Between releases, develop.** Each pull request adds its line under `## Unreleased` at the top of `CHANGELOG.md` (the first one after a release adds that heading). The version stays at the last release. When a change alters what a reader of the guides sees, Claude updates the sections it affects here in Claude Docs as suggestions, for review; the pull request's Docs line names them.
2. **Prepare** on a branch: `tools/release.sh prepare 0.5.0` turns `## Unreleased` into `## 0.5.0 (date)` and sets the version in `arsnt/__init__.py` and the README. Add an Upgrade line at the top of the notes when users have something to do. Then build the release's documentation: ask Claude in the clone to publish the docs (the publish-docs skill). It first checks the guides are ready (no unaccepted suggestions, no open comments, every CHANGELOG entry covered), then exports the User Guide, this guide, Troubleshooting and Test Cases into wiki pages in docs/wiki, fetching only new or changed pictures. A release is refused without docs/wiki for its version. Merge it.
3. **Tag** on `main`: `tools/release.sh tag` checks the version and notes, runs the tests, tags `v0.5.0` and pushes the tag.
4. **Publish.** The tag starts `.github/workflows/release.yml`: it checks the tag is on `main` and matches the version and a dated CHANGELOG section, builds the wheel and sdist, publishes the docs/wiki pages to the GitHub wiki, and publishes the release with that section as notes and `tools/get.sh` attached, so `releases/latest/download/get.sh` installs it.
5. **Users upgrade** when they choose: `tools/upgrade.sh`, or `arsnt mode upgrade`. Nothing is opened on `main`: back to 1.

The number is chosen at step 2: a patch for fixes only, a minor for features or anything that needs an upgrade step. A broken release is not re-tagged: fix it on `main` and release the next patch.

**Release checklist.** A release goes out with its documentation, in one workflow:

```bash
# 1. on a branch: the version and the CHANGELOG's date
git switch main && git pull && git switch -c release/0.5.0
tools/release.sh prepare 0.5.0
#    refused while milestone 0.5.0 has open issues (it lists them): finish each, or move it
#    to the next milestone (gh issue edit <n> --milestone 0.6.0)
# 2. in a Claude session in the clone, say "publish the docs": docs/wiki/ becomes the guides of 0.5.0
tools/release.sh wiki-check 0.5.0
git add -A && git commit -m "Release 0.5.0" && git push -u origin HEAD
#    open the pull request, review it (the CHANGELOG section and the docs/wiki/ diff), merge it
# 3. on main: tests, then tag v0.5.0 and push the tag
git switch main && git pull && tools/release.sh tag
# 4. the release workflow: checks, wheel and sdist, the GitHub release, then the wiki
gh run watch
# 5. try it as a user
arsnt mode upgrade
```

The workflow refuses a tag whose `docs/wiki/` isn't the documentation of that version, before anything is released. If only its `wiki` job fails (the wiki unreachable), the `wiki` workflow (Actions tab, Run workflow) publishes the latest release's docs again.

## Documentation

The User Guide and this guide are written and reviewed in Claude Docs, and published to the GitHub wiki with each release. Claude Docs is the guides' `main`; the wiki is their release.

| Copy | Where | Changed by |
| --- | --- | --- |
| Working copy | Claude Docs (links in `docs/README.md`) | you, and Claude as suggestions |
| Release snapshot | `docs/wiki/` in the repository | the `publish-docs` skill, on the release branch |
| Published | the [GitHub wiki](https://github.com/agugun/arsnt/wiki) | the release workflow |

**Updating a guide**

1. **With a code change.** When a pull request changes what a reader sees (a command, an option, a step, a behaviour, an install or release detail), the Claude session making it updates the sections it affects in the same session, as suggestions, and names them in the pull request's **Docs** line (`Docs: User Guide › Installation, suggested`; `Docs: none` when no reader sees a change). The repository's `CLAUDE.md` asks every session for this.
2. **On its own.** Edit the guide yourself, or ask Claude for the change; in Suggesting mode it lands as suggestions.
3. **Review.** Accept or reject the suggestions in the doc and comment on anything. A comment sent to Claude is answered in its thread, and the change it asks for is made there.
4. **Pictures.** Screenshots are uploaded images; diagrams are the doc's own drawings, whose labels you edit in place. Both reach the wiki as images.
5. **Structure.** Each `##` section becomes a wiki page: renaming or removing one renames or removes its page.

Never edit `docs/wiki/` or the wiki by hand: the next release replaces them.

**Publishing, at each release.** On the release branch, "publish the docs" (the `publish-docs` skill, `.claude/skills/publish-docs/SKILL.md`):

1. **Checks the guides are ready** and stops with a list if not: unaccepted suggestions, open comments, and the release's CHANGELOG entries that neither guide covers (it offers to add those as suggestions).
2. **Exports both guides** and writes them as wiki pages in `docs/wiki/` (`tools/wiki/build_wiki.py`): a page per section, Home, a sidebar, and a footer with the version.
3. **Fetches only new or changed pictures:** `docs/wiki/.sources.json` records each picture's source and version, and unchanged ones are reused.

The release pull request shows the `docs/wiki/` diff for review; `tools/release.sh wiki-check` and the release workflow refuse a release without its documentation; the workflow's `wiki` job publishes it.

**Between releases.** To correct the published docs without a release: rebuild `docs/wiki/` on a branch, merge it, and run the `wiki` workflow with that ref; otherwise the fix goes out with the next release. The wiki's first page had to be created once on GitHub (Wiki tab), and has been.

## Issues and planning

A bug, a feature or an idea starts as a conversation in a Claude session in the clone. Once it's agreed, it becomes a GitHub issue, and the work follows from that issue. The conversation is where it's discussed, and the issue is where the decision is kept: a pull request closes it, its CHANGELOG entry points to it, and its release's milestone collects it. The `issue` skill (`.claude/skills/issue/SKILL.md`) and the repository's `CLAUDE.md` hold the rules.

1. **Discuss, then draft.** When you agree, Claude writes the issue in the chat in the form of its template (`.github/ISSUE_TEMPLATE/`):
   - a **bug** (label `bug`): the problem, how to reproduce it, the agreed fix, done when, docs;
   - a **feature** (`enhancement`): why, what was agreed, done when (a checklist), docs;
   - an **idea** (`idea`), parked until it's agreed;
   - a **docs-only** change (`documentation`).

   It also gives a title and a milestone, the release the work is planned for.
2. **Publish on your word.** Say "publish" and Claude creates the issue with `gh issue create`, making the milestone if needed, and gives you the link. The repository is public, so nothing is published without your go-ahead.
3. **Work on it.** Say "work on 57" in any session, even a fresh one. Claude first reads the issue and its comments (`gh issue view 57 --comments`), so the decision comes from the issue, not from memory. Then:
   - it branches `fix/57-…` or `feat/57-…` from `main`;
   - the pull request says `Closes #57`, so merging closes the issue;
   - the CHANGELOG entry ends with `(#57)`, so the release notes link back to it;
   - the guide sections named in the issue's Docs field are updated as suggestions.

   A change of plan along the way goes into the issue as a comment.

Every pull request closes an issue, a small fix too: its issue can be three lines. The pr-issue workflow's issue check fails a pull request that closes none (Closes #n in its description, or an issue linked in its Development box); only release pull requests (release/X.Y.Z) are exempt. Issues opened on GitHub by others use the same templates, and Claude works on them the same way.

**Main is protected.** The "Main Branch Protection" ruleset applies to everyone, the owner included: no direct push, force push or deletion of `main`. A pull request merges only when the `issue` and `pytest` checks pass and its branch is up to date with `main`. Tags aren't covered, so `tools/release.sh tag` still pushes `vX.Y.Z`. If a required check itself breaks (a workflow bug, a GitHub outage), the owner turns the ruleset off in the repository's Settings › Rules, fixes it through a pull request, and turns it back on.

## Conventions

- Work on a branch and merge into `main` through a pull request; `main` is what `CHANNEL=main` installs follow.
- Every pull request adds its CHANGELOG entry under `## Unreleased`.
- The version is set in one place, `arsnt/__init__.py` (`pyproject.toml` reads it), and only by `tools/release.sh prepare`.
- Renames keep the old names working for a release: 0.4 still reads `opmagent.toml`, `~/.config/opmagent` and `OPMAGENT_*` after the new names, keeps `opmagent` as an alias, and keeps the `$OPWS` marker lines in the shell's startup file in their 0.3 text, which a 0.3 install still matches.
- An agent is a skill, a data-server profile, an entry in `setup.py`, its pipeline and validator, and its tests (How an agent is put together, above).
- The engineer's documentation is the [User Guide](User-Guide).
