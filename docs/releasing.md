# Releasing ARSNT

Installs follow **releases**; `main` is the development channel (early adoption). A release is an annotated
`vX.Y.Z` tag on a `main` commit, and a GitHub release made from it.

| Channel | Who | Install | Upgrade |
| --- | --- | --- | --- |
| release (default) | everyone | `curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh \| bash` | `tools/upgrade.sh` |
| main | early adopters, development | `CHANNEL=main` with the same command | `tools/upgrade.sh` (pulls `main`) |

`arsnt --version` says which one a clone is on.

Developing and using it on one machine: `arsnt mode dev` and `arsnt mode user` switch between your clone and the latest
release, each with its own workspace (README, "User and developer modes"). `arsnt mode user` after `tools/release.sh tag`
and `arsnt mode upgrade` tries the release as a user would.

## Versions

- `X.Y.Z`. A minor (`0.3` → `0.4`) can need a fresh database or other upgrade steps, which its CHANGELOG section
  says at the top. A patch (`0.3.0` → `0.3.1`) needs none.
- The version is set in one place, `arsnt/__init__.py` (`pyproject.toml` reads it).
- On `main`, the next version's section is `## X.Y.Z (unreleased)` at the top of `CHANGELOG.md`, and every pull
  request adds its entry there. Tags like `v1.0.0-rc1` are not releases: the installer and upgrade skip them.

## Making a release

1. On a branch, prepare it:

   ```bash
   git switch -c release/0.3.0
   tools/release.sh prepare 0.3.0     # version in arsnt/__init__.py and README, CHANGELOG "## 0.3.0 (2026-12-02)"
   git commit -am "Release 0.3.0" && git push -u origin HEAD
   ```

   Open the pull request into `main` and merge it.

2. On `main`, tag it:

   ```bash
   git switch main && git pull
   tools/release.sh tag               # checks, runs the tests, shows the notes, asks, tags v0.3.0 and pushes the tag
   ```

   `SKIP_TESTS=1` skips the tests; `YES=1` doesn't ask.

3. The tag starts `.github/workflows/release.yml`: it checks the tag is on `main` and matches the version and a
   dated CHANGELOG section, builds the wheel and sdist, and publishes the GitHub release with that section as the
   notes and `tools/get.sh` attached (so `releases/latest/download/get.sh` installs it). Follow it with
   `gh run watch`.

4. Back on `main`, start the next section: `## 0.4.0 (unreleased)` in `CHANGELOG.md` and `__version__ = "0.4.0"`.

A broken release is not re-tagged: fix it on `main` and release `X.Y.Z+1`. To withdraw one, delete its GitHub
release (and the tag) so the installer no longer picks it.
