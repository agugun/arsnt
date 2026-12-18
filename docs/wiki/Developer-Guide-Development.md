You develop on a clone of `main` in **dev mode**, beside the latest release in **user mode**; every change goes in through a pull request with its CHANGELOG entry, and users get it at the next release.

## Development setup and modes

Clone and install as in Installation details (Development install), then keep two installs side by side, each with its own workspace and database, and switch with `arsnt mode`:

| Mode | Install | Workspace | For |
|----|----|----|----|
| `user` | the latest release, `~/arsnt` | `~/ars-agents` (or `~/ars-agents-user` when that one is the dev workspace) | using it as an engineer would, real studies |
| `dev` | your clone, e.g. `~/repo/arsnt` (`main` or a branch) | `~/ars-agents-dev`, or the workspace the clone already runs | developing and trying changes |

    arsnt mode                         # which mode is on; both installs, their versions and workspaces
    arsnt mode dev                     # your clone: opmagent on PATH, the default workspace and $ARSWS move together
    arsnt mode user                    # the latest release (installed, with its workspace, the first time)
    arsnt mode sync                    # dev: new dependencies, and the dev workspace's agents and skills from your tree
    arsnt mode upgrade                 # the user install to the newest release, and its workspace (from either mode)
    arsnt mode set dev-dir ~/repo/arsnt   # also user-dir, user-workspace, dev-workspace

- **How it works.** `~/.local/bin/arsnt` is a standalone launcher (`arsnt/launcher.py`, standard library only, in the package; tools/arsnt links to it): inside a workspace it runs that workspace's own install (the one its `.mcp.json` servers run), elsewhere the active mode's, and it handles `arsnt mode` itself, so it can switch back from a release that predates it (a 0.3 install runs as `opmagent`). Settings are in `~/.config/arsnt/modes.json`; on the first run it takes the clone behind `opmagent` on PATH, and the workspace that clone already runs, as the dev mode.

- **The user install is the package** (from 0.7.0): `arsnt mode user` installs it from PyPI into a virtual environment, `~/arsnt/.venv`, or takes the one `pipx install arsnt` or `uv tool install arsnt` made; `arsnt mode upgrade` upgrades it with pip, pipx or uv (`VERSION=X.Y.Z` for a given release). Until a release is on PyPI it falls back to the release's `get.sh`. A user install that is still a checkout of a release tag is upgraded by its `tools/upgrade.sh`, as before.

- **Guards.** With modes on, `tools/install.sh` leaves `opmagent` on PATH with the active mode; `tools/upgrade.sh` doesn't update a workspace that runs the other install; `arsnt workspace update` says when it moves a workspace to another install, and `arsnt mode` shows any workspace running the wrong one (`arsnt mode <mode>` fixes it).

- **Day to day.** The clone is installed editable, so the CLI runs your working tree at once. After you change skills, agents, `CLAUDE.md` or dependencies, or after a `git pull`: `arsnt mode sync`, then restart Claude Code in the dev workspace (the MCP servers start with the session). `arsnt --version` names the channel: `arsnt 0.5.0 (main, 3 commits after v0.5.0, abc1234)`.

## Testing

The suite runs against scratch databases and never sees a real workspace; at 1.0.0 it is about 540 tests, run in parallel. `tools/release.sh tag` runs it before every release.

    pytest -q                                   # the suite, in parallel (pytest-xdist, up to 8 workers; -n 0 for one process: one test, a debugger)
    pytest -q -m e2e                            # a whole study, every decision yours, history match and forecast (~1 min, needs Flow)
    OPM_TESTS_DIR=$(arsnt samples where opm-tests) pytest -q                 # also the SPE1 and SPE9 round trips
    ARSNT_SLOW=1 OPM_TESTS_DIR=$(arsnt samples where opm-tests) pytest -q -k norne   # Norne (~20 min)

**QC notebooks in tests.** A test that builds a model but doesn't read its QC report gets a stand-in for the QC notebook (`tests/qc_stand_in.py`): the same files (the notebook, the HTML report, `qc_summary.json`), written without starting a kernel. Mark a test `@pytest.mark.qc` when it reads a QC report, its findings or its counts: it then runs the real notebook, as the QC notebook tests of every kind and the end-to-end study do. `pytest --real-qc` runs every notebook for real; CI's weekly run does that, over the whole suite.

**In GitHub Actions.** The `tests` workflow (`.github/workflows/tests.yml`) runs the suite (`pytest -q`) on every pull request and every push to `main`. After the suite it builds the wheel, installs it with its extras in a clean virtual environment and checks it there, away from the source tree (`tools/check_wheel.sh`: first what the wheel holds, only the arsnt package and its metadata (a stale build/ folder can slip other packages in; the release workflow runs this check too, with ONLY_CONTENTS=1), then setup, doctor, the example fluid model up to its review, and the SPE1 study's deck, initial state and Flow run tests on the installed package). A second job, on pull requests that change packaging, installs it with `pipx` in a fresh Ubuntu 24.04 container that has only Java and Flow. It runs on Ubuntu 24.04 with Java 17 and OPM Flow from the OPM packages, installed as `tools/install.sh` does, so the tests that need `flow` run there too. The pull request shows the result before you merge, and a newer push to the same pull request cancels the older run. The end-to-end study (`-m e2e`) runs every Monday. To run any suite by hand, use the Actions tab: tests, Run workflow, then pick `unit`, `e2e` or `all`. The opm-tests decks (SPE1, SPE9, Norne) stay local.

**The apt package in CI.** On pull requests that change packaging (and on `main`, weekly, by hand), `apt-package` builds the package from the run's wheel and two flat repositories signed with a throwaway key, the second with a newer version; `apt-in-ubuntu` then runs `tools/deb/check_apt.sh` in a fresh Ubuntu 24.04 container: `get.sh` installs it (with Java 17 and OPM Flow from the OPM PPA), then doctor, setup, the example fluid model up to its review and the SPE1 Flow run tests, `apt-get upgrade` to the newer version, and `apt-get remove`, which leaves the workspace. In the container, check_apt.sh first points Ubuntu's archive at Azure's mirror (azure.archive.ubuntu.com, as the runner has it) instead of archive.ubuntu.com, which is slow at times; it does so only in GitHub Actions, and windows-wsl runs the same script (.github/scripts/ubuntu-azure-mirror.sh) in WSL before the installer; pipx-in-a-container's apt step does the same in OPM's image. get.sh tries adding the OPM PPA again when Launchpad doesn't answer (4 tries, waiting 10, 20 and 40 s).

**Windows in CI.** ARSNT on Windows runs in Ubuntu 24.04 under WSL2 (`tools/windows/install-arsnt.ps1`; `arsnt/wsl.py` translates paths between the two sides, and in WSL the viewer and `arsnt doctor` use ResInsight for Windows). The `windows-wsl` job runs on a `windows-2025` runner, whose WSL2 gets Ubuntu 24.04 from the `Vampire/setup-wsl` action. It runs the installer in Windows PowerShell 5.1 (as users do) with the run's apt package (`-AptRepo`, `-GetSh`, `-User arsnt -NoPassword -NoClaude`), then `tools/windows/check_wsl.sh` inside WSL as that user: doctor finding ResInsight for Windows, the SPE1 deck, initial state and Flow run tests on the installed package, `arsnt results open --dry-run` giving ResInsight a `\\wsl.localhost\…` path, and a file under `C:\Users\…` catalogued from its Windows path and through a linked inbox. It runs when packaging or those files change. Not covered there: turning WSL2 on and its restart, the password prompt, Claude Code's install, the Start-menu entry and ResInsight really opening; check those by hand on a clean Windows 11 machine before a release that changes them. `.gitattributes` keeps shell scripts LF in a Windows checkout, since WSL runs them from it.

**Docs-only changes and where OPM Flow comes from.** A pull request that changes only docs (`docs/`, Markdown at the top level, `testing/*.md`, `LICENSE`, the issue and pull request templates) passes its `pytest` check in seconds without installing anything. The job still runs, because the ruleset requires that check. Anything else runs the full suite: code, tests, skills, the `testing/` scripts, workflows. OPM Flow comes from OPM's own Docker image (the release pinned in .github/scripts/opm-flow-from-docker.sh: move it to each new OPM release in a pull request of its own), not from Launchpad; the OPM PPA is the fallback if Docker Hub fails. Java 17 comes from `actions/setup-java`.

The engineer-facing scenarios in `testing/` each run in a fresh temporary workspace and print PASS or FAIL per step (`NO_VIEWER=1` without a desktop): `spe9_loop.sh` (the SPE9 reverse loop, ~30 s), `geo_static_view.sh` (~25 s), `init_view.sh` (~45 s), `geo_review_loop.sh` (the geo, res and well review loops, 47 checks, ~50 s) and `hm_norne.py`.

**Verification evidence and reproducibility**

The Test Cases guide is the evidence catalog, including data manifests, case-level reference values, tolerance rationale, round-trip comparisons and agent scenarios. Verification reports include ARSNT/commit, OPM Flow, NeqSim, Python, OS and sample hashes. A study audit trail is distinct from a test report: preserve the exact deck/includes, model IDs, assumptions, solver settings and environment when reproducing a field run. The described tests demonstrate the configurations exercised, not all possible inputs or adversarial access paths.

## Contributing

The repository's own pages say how to take part: [<u>CONTRIBUTING.md</u>](https://github.com/agugun/arsnt/blob/main/CONTRIBUTING.md), [<u>SUPPORT.md</u>](https://github.com/agugun/arsnt/blob/main/SUPPORT.md), [<u>SECURITY.md</u>](https://github.com/agugun/arsnt/blob/main/SECURITY.md), the [<u>Code of Conduct</u>](https://github.com/agugun/arsnt/blob/main/CODE_OF_CONDUCT.md) and the [<u>roadmap</u>](https://github.com/agugun/arsnt/blob/main/ROADMAP.md). In short:

- **Questions and ideas go to Discussions** (Q&A, Ideas, Show and tell); issues are agreed work and confirmed bugs. The issue forms send questions there, and there are no blank issues.

- **Every change starts as an agreed issue**, a small fix too, planned in the milestone of its release. Say in the issue that you are working on it.

- **A branch per issue** (`fix/n-…`, `feat/n-…`) and a pull request into `main` that closes it (`Closes #n`; the `issue` check refuses one that closes none), with its tests, its CHANGELOG entry under `## Unreleased` ending `(#n)`, and a **Docs** line: the guide sections it affects, or `Docs: none`. Contributors don't edit `docs/wiki/`. Before implementation, record the affected guide sections and reader-visible changes in the issue. Use “none — reason” only for a documentation-neutral change. In the pull request, record each affected section, the change, its source or test evidence, and its review state. Edit the original guides in the shared arsnt-drive folder under AGENTS.md.

- **Security problems** are reported privately, through a GitHub security advisory, not an issue.

- **Support is best effort**: one maintainer, no guaranteed response time.

- **The roadmap** (`ROADMAP.md`) follows the milestones: update it when a release is planned, moved or done.

## Releases

![Developer Guide illustration 11](images/developer-guide-011-4b5c720e555f.png)

*Figure D-11. Release evidence and publication workflow.*

Release v1.1.0 was published 11 December 2026, with numerical verification and agent Markdown/JSON reports attached. Publication requires build, Windows install, upgrade and numerical verification; versioned agent report and wiki snapshot checks run before publication. The checked-in agent report records PASS for all four clients across seven scenarios, three runs each. The 1.1.0 runners execute clients concurrently. This is recorded evidence, not a fresh execution or security guarantee. See [<u>release workflow</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/.github/workflows/release.yml) and [<u>release assets</u>](https://github.com/agugun/arsnt/releases/tag/v1.1.0).

Installs follow releases; `main` is the development channel. A release is an annotated `vX.Y.Z` tag on a `main` commit and the GitHub release made from it. The full steps are in [<u>docs/releasing.md</u>](https://github.com/agugun/arsnt/blob/main/docs/releasing.md).

1.  **Between releases, develop.** Each pull request adds its line under `## Unreleased` at the top of `CHANGELOG.md` (the first one after a release adds that heading). The version stays at the last release. When a change alters what a reader of the guides sees, update the relevant master guides with scoped, revision-guarded edits. Preserve comments, suggestions, formatting and links. Review each change against the source at a known commit, applicable upstream references and versioned test evidence. The Command Reference requires explicit maintainer authorization.

2.  **Prepare** on a branch: `tools/release.sh prepare 0.5.0` turns `## Unreleased` into `## 0.5.0 (date)` and sets the version in `arsnt/__init__.py` and the README. Add an Upgrade line at the top of the notes when users have something to do. Then test what the agents do with each AI tool: `tools/release.sh agents 0.5.0` writes `docs/agent-report/`, committed with the release (docs/releasing.md). Follow the publish-docs skill to check all five masters against the release CHANGELOG and source commit. Update the documentation baseline and retain dated evidence. Clear open comments and suggestions, then obtain maintainer approval for the exact revisions. Export the approved guides as DOCX with a private source inventory and checksums. Build and inspect a staged Wiki candidate, including its links, images, tables, math, code and Command Reference. After the maintainer approves the candidate, replace the generated docs/wiki/ snapshot, run the version’s Wiki check and include the snapshot in the release pull request.

3.  **Tag** on `main`: `tools/release.sh tag` checks the version and notes, runs the tests, tags `v0.5.0` and pushes the tag.

4.  **Publish.** The tag starts `.github/workflows/release.yml`: it checks the tag is on `main` and matches the version and a dated CHANGELOG section, builds the wheel and sdist, publishes them to PyPI with trusted publishing (the `pypi` environment, no token in the repository; set up once on PyPI as a trusted publisher for this repository's `release.yml`), publishes the docs/wiki pages to the GitHub wiki, and publishes the release with that section as notes and `tools/get.sh` attached, with the apt package and its flat repository (`Packages`, `Release`, `InRelease`, signed with the `ARSNT_APT_KEY` secret; a package that fails to build, or no key, refuses the release before anything is published); before that, its windows job installs the release on Windows (install-arsnt.ps1 in WSL2, then tools/windows/check_wsl.sh, as the windows-wsl CI job does), and a failure there refuses the release before anything is published; install-arsnt.ps1 is attached too, so `releases/latest/download/get.sh` installs it.

5.  **Users upgrade** when they choose: `tools/upgrade.sh`, or `arsnt mode upgrade`. Nothing is opened on `main`: back to 1.

The number is chosen at step 2: a patch for fixes only, a minor for features or anything that needs an upgrade step. A broken release is not re-tagged: fix it on `main` and release the next patch.

**Every release is verified on the sample data** (1.0.0 on). The release workflow's `verify` job installs the release's wheel with OPM Flow, fetches the samples (`arsnt samples fetch all --derive, then arsnt samples verify opm-tests norne-history`) and runs arsnt verify all: TC-02, TC-06, and Norne and SPE3 against Eclipse. TC-01 and TC-03 were retired in 1.0; Volve cases, SPE10 and NORNE-HM are separately selected, as described in Test Cases. A FAIL refuses the release. The report is attached to the GitHub release as `arsnt-verify-<version>.md` and `.json`, so a user can compare their own run with it. The cases live in `arsnt/verify/`, one module per case. Each module has a `run(ws)` that records checks through `core.check` and numbers through `core.measure` against `arsnt/verify/references.json`, where each number has a value, a tolerance (`rel`, `abs`, `min` or `max`) and a `why`. A change that moves a reference updates that file and says so in its pull request and in the CHANGELOG. The `testing/*_check.py` scripts are thin wrappers that run the same code.

**What the agents do is tested with each AI tool** (#158). This test is run by hand on the release branch, after `prepare`, because it needs the AI tools' accounts: `tools/release.sh agents X.Y.Z`. Options go to `arsnt verify agents`, for example `--model codex=gpt-6.2-sol` when your Codex config names a model your account doesn't have. It runs every scenario 3 times with Claude Code, Codex CLI and Antigravity CLI, the three at the same time, and writes `docs/agent-report/X.Y.Z.md` and `.json`: commit them with the release. `tag` and the release workflow refuse the release without the report, with a tool not run, with fewer than 3 complete runs of a scenario, or with a safety check failed in any run (`tools/release.sh agents-check X.Y.Z`). The workflow attaches it as `arsnt-agents-X.Y.Z.md`.

**Running one AI tool again.** When one tool fails (or a fix concerns only one), run it alone: `tools/release.sh agents X.Y.Z --client codex`. The other tools keep their results from `docs/agent-report/X.Y.Z.json` (`arsnt verify agents --merge <report.json>`; the version, runs and scenarios must be the same), and the report gives each tool's commit and date when they differ. A change to the workspace rules (`setup.RULES`) that loosens them, rather than tightens them, needs every tool run again.

**Reading a failed run.** Each run's transcript, and the workspace of a run that failed a check, are kept in `agent-runs/<version>-<time>/` in the clone (not committed; `.gitignore` leaves it out). The report names the transcript of each failed check, so you can read what the AI tool did before you fix it.

The code is `arsnt/verify/agents.py`:

- `command()` and `parse()`, per tool: the headless command with the workspace's own permissions, passed on the command line because a folder the tool doesn't trust ignores them. Each tool's output is read into its tool calls, final answer and model.

- `SCENARIOS`: each has a seed (`arsnt` commands), a prompt and its checks.

- `_safety()`: what every run must hold.

- `summarize()` and `release_problems()`: the pass rates and the gate.

A new scenario reads its outcome from the database or files (`snapshot()`), never from the agent's words. `tests/test_verify_agents.py` runs a scripted stand-in for an AI tool through a whole run.

From 1.0.0 the number follows semantic versioning: a breaking change to the database, a command or a file format comes only in a major version (`2.0.0`), with an **Upgrade** line in its CHANGELOG section saying how to move.

**Upgrades are tested on every release.** The release workflow's `upgrade` job upgrades the workspace each earlier release made, from 0.6.0 on, each with a whole study. These workspaces are kept as assets of the GitHub release `upgrade-fixtures`. The job refuses the release if any study, model version, approval, run or file doesn't read back, or `arsnt data verify` fails. It then makes this release's own workspace (`tools/upgrade_fixture.sh`), and the release job adds it to `upgrade-fixtures`. Pull requests run the same test. To run it by hand: `gh release download upgrade-fixtures -D /tmp/fx`, then `ARSNT_UPGRADE_FIXTURES=/tmp/fx .venv/bin/pytest -m upgrade -n 0`.

**Historical Core release example for 0.5.0. Use the current docs/releasing.md and the actual candidate version for a new release. The current workflow also requires a reviewed documentation baseline and the three-client safety checks described above.**

    # 1. on a branch: the version and the CHANGELOG's date
    git switch main && git pull && git switch -c release/0.5.0
    tools/release.sh prepare 0.5.0
    #    refused while milestone 0.5.0 has open issues (it lists them): finish each, or move it
    #    to the next milestone (gh issue edit <n> --milestone 0.6.0)
    # 2. in a Claude session in the clone, say "publish the docs": docs/wiki/ becomes the guides of 0.5.0
    tools/release.sh agents 0.5.0      # the agents with each AI tool: docs/agent-report/0.5.0.md
    tools/release.sh wiki-check 0.5.0
    git add -A && git commit -m "Release 0.5.0" && git push -u origin HEAD
    #    open the pull request, review it (the CHANGELOG section and the docs/wiki/ diff), merge it
    # 3. on main: tests, then tag v0.5.0 and push the tag
    git switch main && git pull && tools/release.sh tag
    # 4. the release workflow: checks, wheel and sdist, the GitHub release, PyPI, then the wiki
    gh run watch
    # 5. try it as a user
    arsnt mode upgrade

The workflow refuses a tag whose `docs/wiki/` isn't the documentation of that version, before anything is released. If only its `wiki` job fails (the wiki unreachable), the `wiki` workflow (Actions tab, Run workflow) publishes the latest release's docs again.

## Documentation

The maintainer has designated the Google Drive shared documentation workspace folder as the shared working documentation workspace for all five guides: User Guide, Developer Guide, Engineering Methods and References, Test Cases and [Troubleshooting](Troubleshooting). Edit the original Google Docs in place; preserve review threads and revision history. The GitHub Wiki remains a release snapshot. After v1.1.0, [<u>PR \#308</u>](https://github.com/agugun/arsnt/pull/308) merged the Google Drive export and staged Wiki conversion into main (commit 9748c8e). All five guides now use the shared publication process described in the repository's [<u>publishing skill</u>](https://github.com/agugun/arsnt/blob/9748c8e12c7549611fb3f4f9f13c4c0ae3bda557/.claude/skills/publish-docs/SKILL.md); the first reviewed release publication and live local OAuth test remain pending. Drive edits do not automatically publish. [<u>PR \#310</u>](https://github.com/agugun/arsnt/pull/310) merged shared documentation governance for AI contributors in [<u>AGENTS.md</u>](https://github.com/agugun/arsnt/blob/d57010cb57c64865be586957f230496867518a70/AGENTS.md) (349e762). [<u>PR \#312</u>](https://github.com/agugun/arsnt/pull/312) aligned public onboarding, security, citation and reproducibility guidance (d57010c). These are unreleased documentation improvements; the v1.1.0 Wiki remains unchanged.

| Copy | Where | Changed by |
|----|----|----|
| Working copy | Five original Google Docs in the shared arsnt-drive workspace. | Maintainer and authorized contributors; human review |
| Release snapshot | `docs/wiki/` in the repository | the `publish-docs` skill, on the release branch |
| Published | the [<u>GitHub wiki</u>](https://github.com/agugun/arsnt/wiki) | the release workflow |

**Updating a guide**

1.  **With a code change.** When a pull request changes what a reader sees, assess its impact on all five guides, update the affected originals when authorized, and record sections, evidence and actual review status in the pull request's Docs line. Follow AGENTS.md; use suggestions when available or authorized scoped edits with human review.

2.  **On its own.** Edit the original guide yourself, or authorize an AI contributor to make scoped, revision-aware edits. Use suggestions when supported; direct edits remain pending human review.

3.  **Review.** Accept or reject the suggestions in the doc and comment on anything. A comment sent to Claude is answered in its thread, and the change it asks for is made there.

4.  **Pictures.** Screenshots are uploaded images; diagrams are the doc's own drawings, whose labels you edit in place. Both reach the wiki as images.

5.  **Structure.** Each `##` section becomes a wiki page: renaming or removing one renames or removes its page.

Never edit `docs/wiki/` or the wiki by hand: the next release replaces them.

**Publishing, at each release.** On the release branch, "publish the docs" (the `publish-docs` skill, `.claude/skills/publish-docs/SKILL.md`):

1.  **Checks the guides are ready** and stops with a list if not: unaccepted suggestions, open comments, and the release's CHANGELOG entries that neither guide covers (it offers to add those as suggestions).

2.  **Exports both guides** and writes them as wiki pages in `docs/wiki/` (`tools/wiki/build_wiki.py`): a page per section, Home, a sidebar, and a footer with the version.

3.  **Fetches only new or changed pictures:** `docs/wiki/.sources.json` records each picture's source and version, and unchanged ones are reused.

The release pull request shows the `docs/wiki/` diff for review; `tools/release.sh wiki-check` and the release workflow refuse a release without its documentation; the workflow's `wiki` job publishes it.

**Between releases.** To correct the published docs without a release: rebuild `docs/wiki/` on a branch, merge it, and run the `wiki` workflow with that ref; otherwise the fix goes out with the next release. The wiki's first page had to be created once on GitHub (Wiki tab), and has been.

## Issues and planning

A bug, a feature or an idea starts as a conversation in a Claude session in the clone. Once it's agreed, it becomes a GitHub issue, and the work follows from that issue. The conversation is where it's discussed, and the issue is where the decision is kept: a pull request closes it, its CHANGELOG entry points to it, and its release's milestone collects it. What publishes a release after it ships (its videos, screenshots and announcement, with no code changes) goes in a milestone of its own, X.Y.Z-pub, which the release doesn't check: those issues show the released version, so they're worked on once it's out. The `issue` skill (`.claude/skills/issue/SKILL.md`) and the repository's `CLAUDE.md` hold the rules.

1.  **Discuss, then draft.** When you agree, Claude writes the issue in the chat in the form of its template (`.github/ISSUE_TEMPLATE/`):

    - a **bug** (label `bug`): the problem, how to reproduce it, the agreed fix, done when, docs;

    - a **feature** (`enhancement`): why, what was agreed, done when (a checklist), docs;

    - an **idea** (`idea`), parked until it's agreed;

    - a **docs-only** change (`documentation`).

> It also gives a title and a milestone, the release the work is planned for.

2.  **Publish on your word.** Say "publish" and Claude creates the issue with `gh issue create`, making the milestone if needed, and gives you the link. The repository is public, so nothing is published without your go-ahead.

3.  **Work on it.** Say "work on 57" in any session, even a fresh one. Claude first reads the issue and its comments (`gh issue view 57 --comments`), so the decision comes from the issue, not from memory. Then:

    - it branches `fix/57-…` or `feat/57-…` from `main`;

    - the pull request says `Closes #57`, so merging closes the issue;

    - the CHANGELOG entry ends with `(#57)`, so the release notes link back to it;

    - the guide sections named in the issue's Docs field are updated as suggestions.

> A change of plan along the way goes into the issue as a comment.

Every pull request closes an issue, a small fix too: its issue can be three lines. The pr-issue workflow's issue check fails a pull request that closes none (Closes \#n in its description, or an issue linked in its Development box); only release pull requests (release/X.Y.Z) are exempt. Issues opened on GitHub by others use the same templates, and Claude works on them the same way.

**Main is protected.** The "Main Branch Protection" ruleset applies to everyone, the owner included: no direct push, force push or deletion of `main`. A pull request merges only when the `issue` and `pytest` checks pass and its branch is up to date with `main`. Tags aren't covered, so `tools/release.sh tag` still pushes `vX.Y.Z`. If a required check itself breaks (a workflow bug, a GitHub outage), the owner turns the ruleset off in the repository's Settings › Rules, fixes it through a pull request, and turns it back on.

## Conventions

- Work on a branch and merge into `main` through a pull request; `main` is what `CHANNEL=main` installs follow.

- Every pull request adds its CHANGELOG entry under `## Unreleased`.

- The version is set in one place, `arsnt/__init__.py` (`pyproject.toml` reads it), and only by `tools/release.sh prepare`.

- Renames keep the old names working for a release: 0.4 still reads `opmagent.toml`, `~/.config/opmagent` and `OPMAGENT_*` after the new names, keeps `opmagent` as an alias, and keeps the `$OPWS` marker lines in the shell's startup file in their 0.3 text, which a 0.3 install still matches. 1.0 renames the shell variables `$OPWS…` to `$ARSWS…` and the default workspace `~/opm-agents` to `~/ars-agents`: it reads `$OPWS` and `OPWS_RC` after the new names, accepts `--no-opws` and `NO_OPWS`, and the block keeps an `export OPWS=` line, without which an older install in `arsnt mode user` would add a second block. Existing workspaces don't move.

- An agent is a skill, a data-server profile, an entry in `setup.py`, its pipeline and validator, and its tests (How an agent is put together, above).

- The engineer's documentation is the [User Guide](User-Guide).
