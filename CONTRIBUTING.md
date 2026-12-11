# Contributing to ARSNT

Thank you for looking at ARSNT. Questions, reports from real studies and pull requests are all welcome. ARSNT has
one maintainer working on it as time allows (see [SUPPORT.md](SUPPORT.md)), so this page says how to make a
contribution easy to take in.

## Questions and ideas: Discussions first

- **A question** (how do I…, why does…): ask in [Discussions › Q&A](https://github.com/agugun/arsnt/discussions/categories/q-a).
- **An idea, or a study you ran**: [Ideas](https://github.com/agugun/arsnt/discussions/categories/ideas) or
  [Show and tell](https://github.com/agugun/arsnt/discussions/categories/show-and-tell).
- **A bug**: open an issue with the *Bug* form. Say what you ran, what you expected and what happened, and paste
  `arsnt --version` and `arsnt doctor`. Leave out confidential field data: a small made-up or open deck (SPE1,
  SPE9, Norne, Volve) that shows the problem is best.
- **A security problem**: not in public; see [SECURITY.md](SECURITY.md).

## Issues are agreed work

Every change starts as an issue, a small fix too (its issue can be three lines). A feature or a larger change is
discussed first, in Discussions or in the issue, so that the work fits where ARSNT is going (see
[ROADMAP.md](ROADMAP.md)). Once it's agreed, it is planned in the milestone of the release it's meant for.

Before you start on an issue, say so in it, so that two people don't do the same work.

## Making the change

1. **Set up a development clone.** The Developer Guide's
   [Development](https://github.com/agugun/arsnt/wiki/Developer-Guide-Development) page covers it. `arsnt mode`
   switches between your clone and a released install.
2. **Branch** from `main`: `fix/<issue>-<few-words>` or `feat/<issue>-<few-words>`. Never commit to `main`: it is
   protected, and changes reach it only through pull requests.
3. **Test.** `.venv/bin/pytest -q` runs the suite on scratch databases. Add a test for what you change: a bug
   fix comes with the test that would have caught it.
4. **CHANGELOG.** Add your entry under `## Unreleased` at the top of [CHANGELOG.md](CHANGELOG.md), ending with the
   issue number, `(#n)`.
5. **Open the pull request** into `main`, and fill in its template:
   - `Closes #n` for the issue it closes. The `issue` check fails a pull request that closes none.
   - **Docs:** record affected guide sections, evidence and actual review status, or `Docs: none — reason`.
     Follow [AGENTS.md](AGENTS.md). The original Google Docs are maintained privately; external contributors
     can propose exact text in the PR without access to Drive. Do not edit generated `docs/wiki/` pages.
     Maintainers reconcile and review proposals in the master documents before release.

A pull request merges when the `issue` and `pytest` checks pass and its branch is up to date with `main`.
Packaging changes also run the apt and Windows (WSL2) install checks.

## What makes a change easy to accept

- **Numbers come from the engines.** OPM Flow, NeqSim and ARSNT's tested Python compute every number. Agents and
  their instructions decide and explain; they never compute a result themselves.
- **Review boundaries.** Normal agents must not approve their own models or bypass review gates. Preserve
  human review by default and the explicit qualifying auto-approval policy; never expand it silently.
- **Small and focused.** One issue per pull request; a refactor apart from a behaviour change.
- **Open data in tests.** Use synthetic data or cataloged benchmarks under their own terms. Do not commit
  confidential data, third-party files or credentials. See [data and licensing](docs/data-and-licensing.md).
- **AI-assisted contributions.** Contributors remain accountable for the code and text they submit, including
  tests, provenance and license compliance. Report relevant AI-assisted changes and verify them independently.

## Licence

ARSNT is under the [GNU General Public License v3.0 or later](LICENSE). By contributing, you agree that your
contribution is licensed under the same terms.

## Conduct

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
