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
- **Day to day.** The clone is installed editable, so the CLI runs your working tree at once. After you change skills, agents, `CLAUDE.md` or dependencies, or after a `git pull`: `arsnt mode sync`, then restart Claude Code in the dev workspace (the MCP servers start with the session). `arsnt --version` names the channel: `arsnt 0.4.0 (main, 3 commits after v0.4.0, abc1234)`.

## Testing

The suite runs against scratch databases and never sees a real workspace; at 0.4.0 it is 233 tests in about 12 minutes. `tools/release.sh tag` runs it before every release.

```bash
pytest -q                                   # the suite
pytest -q -m e2e                            # a whole study, every decision yours, history match and forecast (~1 min, needs Flow)
OPM_TESTS_DIR=~/.local/share/arsnt/open-data/opm-tests pytest -q                 # also the SPE1 and SPE9 round trips
ARSNT_SLOW=1 OPM_TESTS_DIR=~/.local/share/arsnt/open-data/opm-tests pytest -q -k norne   # Norne (~20 min)
```

The engineer-facing scenarios in `testing/` each run in a fresh temporary workspace and print PASS or FAIL per step (`NO_VIEWER=1` without a desktop): `spe9_loop.sh` (the SPE9 reverse loop, \~30 s), `geo_static_view.sh` (\~25 s), `init_view.sh` (\~45 s), `geo_review_loop.sh` (the geo, res and well review loops, 47 checks, \~50 s) and `hm_norne.py`.

## Releases

Installs follow releases; `main` is the development channel. A release is an annotated `vX.Y.Z` tag on a `main` commit and the GitHub release made from it. The full steps are in [docs/releasing.md](https://github.com/agugun/arsnt/blob/main/docs/releasing.md).

1. **Between releases, develop.** Each pull request adds its line under `## Unreleased` at the top of `CHANGELOG.md` (the first one after a release adds that heading). The version stays at the last release.
2. **Prepare** on a branch: `tools/release.sh prepare 0.5.0` turns `## Unreleased` into `## 0.5.0 (date)` and sets the version in `arsnt/__init__.py` and the README. Add an Upgrade line at the top of the notes when users have something to do. Then build the release's documentation: ask Claude in the clone to publish the docs (the publish-docs skill), which exports this guide and the User Guide into wiki pages in docs/wiki. Merge it.
3. **Tag** on `main`: `tools/release.sh tag` checks the version and notes, runs the tests, tags `v0.5.0` and pushes the tag.
4. **Publish.** The tag starts `.github/workflows/release.yml`: it checks the tag is on `main` and matches the version and a dated CHANGELOG section, builds the wheel and sdist, publishes the docs/wiki pages to the GitHub wiki, and publishes the release with that section as notes and `tools/get.sh` attached, so `releases/latest/download/get.sh` installs it.
5. **Users upgrade** when they choose: `tools/upgrade.sh`, or `arsnt mode upgrade`. Nothing is opened on `main`: back to 1.

The number is chosen at step 2: a patch for fixes only, a minor for features or anything that needs an upgrade step. A broken release is not re-tagged: fix it on `main` and release the next patch.

## Conventions

- Work on a branch and merge into `main` through a pull request; `main` is what `CHANNEL=main` installs follow.
- Every pull request adds its CHANGELOG entry under `## Unreleased`.
- The version is set in one place, `arsnt/__init__.py` (`pyproject.toml` reads it), and only by `tools/release.sh prepare`.
- Renames keep the old names working for a release: 0.4 still reads `opmagent.toml`, `~/.config/opmagent` and `OPMAGENT_*` after the new names, keeps `opmagent` as an alias, and keeps the `$OPWS` marker lines in the shell's startup file in their 0.3 text, which a 0.3 install still matches.
- An agent is a skill, a data-server profile, an entry in `setup.py`, its pipeline and validator, and its tests (How an agent is put together, above).
- The engineer's documentation is the [User Guide](User-Guide).
