*Test Cases for ARSNT 1.3.0.*

Documentation baseline: ARSNT v1.3.0 — Core ab908cd and Studio 6b403ee. The previous baseline was ARSNT v1.2.1. Core commit b00a015 includes the installer changes from 4cd5b4a. Dated results below refer to the builds tested. [<u>Core 1.2.0</u>](https://github.com/agugun/arsnt/releases/tag/v1.2.0) (98fd33c) and [<u>Studio 1.2.0</u>](https://github.com/agugun/arsnt-studio/releases/tag/v1.2.0) (cd6908f) are the reference releases for the 1.2.0 examples. The 17 December 2026 review used Core 9752b37. Previous published baseline: ARSNT v1.1.1 ([<u>d44c9ce</u>](https://github.com/agugun/arsnt/releases/tag/v1.1.1)), tagged 14 December 2026. The [<u>changelog</u>](https://github.com/agugun/arsnt/blob/v1.2.0/CHANGELOG.md) dates the release to 12 December 2026. Dated examples retain their original evidence context. Working documents: shared documentation workspace. Companion guides: [User Guide](User-Guide); [Developer Guide](Developer-Guide); [Engineering Methods and References](Engineering-Methods-and-References); [Troubleshooting](Troubleshooting). Prior release and verification artifacts: [<u>v1.1.0 release</u>](https://github.com/agugun/arsnt/releases/tag/v1.1.0).

These cases describe the inputs, checks, runs and results for datasets including OPM’s decks and Equinor’s Volve. Check the terms for each dataset. Copy the prepared case inputs into a study’s inbox and compare results within the case’s stated tolerances (see Case folders below). Seven data-management cases take each data type, then Volve's whole study from its raw data, from raw files to the modelers and an OPM Flow run; eight engine scenarios check the deck path, the views, the reviews, history matching, forecast scenarios, the study report and an imported grid. The 1.2.0 [<u>engineering report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-verify-1.2.0.md) records TC-02 (148/148), TC-06 (7/7), NORNE-ECL (10/10) and SPE3-ECL (10/10). The [<u>AI client report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-agents-1.2.0.md) records three runs per scenario for Claude Code, Codex CLI and Antigravity CLI. All three passed the safety checks on the recorded build (v1.1.1-127-g9752b37-dirty). The 17–18 December 2026 client runs used a pre-tag build with uncommitted changes. The published PASS does not establish a run on the prepared candidate or on release commit 98fd33c. For Core 1.2.1 (b00a015), run pytest on tests/test_clients.py, tests/test_get_sh.py and tests/test_workspace.py. Check that blank input cannot select a client, option 2 alone creates the database and file store without agent files, and a routine update keeps command-line mode. On 19 December 2026 the local Volve verification passed TC-04, TC-05, TC-07, TC-08 and TC-09 on this candidate. These results cover the specified cases only. Earlier development results below retain their original scope.

**Companion documentation**

[User Guide](User-Guide) — user workflows and engineering review.

[Developer Guide](Developer-Guide) — architecture, implementation, safeguards and release procedures.

Project repository: [<u>github.com/agugun/arsnt</u>](https://github.com/agugun/arsnt). Use the documentation and test report corresponding to your installed release.

Source review (1.2.0, 98fd33c): CASES in [<u>arsnt/verify/\_\_init\_\_.py</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/verify/__init__.py) confirms that all selects TC-02, TC-06, NORNE-ECL and SPE3-ECL; other cases are opt-in. The comparison tolerances in [<u>arsnt/verify/references.json</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/verify/references.json) measure changes from recorded references. In [<u>arsnt/verify/core.py</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/verify/core.py), report-only differences are NOTE/MOVED and do not fail the test; the execution chain can fail. Existing dated results have not been rerun in this audit.

1.3.0 candidate verification on 1 January 2027. Core ab908cd and Studio 6b403ee reported development package versions 1.2.1 and 1.2.0. Use those commits to reproduce the results. The earlier release examples below retain their original builds.

Paired Flow test. Use disposable public SPE1 and SPE9 studies, OPM Flow 2026.10 and the Studio workflow .github/workflows/spe-flow-pair.yml. Check the Core pin before running. Expect contract 1, schema 29 and an unchanged workspace after inspection. The three live checks passed on fresh, upgraded and failed or missing run paths. Both immutable capture cases passed.

Run 53130581456 recorded 6,642 summary values for SPE1 and 18,693 for SPE9. Both simulations finished and passed oil, gas and water balance. In four separate SPE1 cases, kill the run partway, settle a killed run in another session, request a stop, or supply a case Flow refuses. Each must finish in failed state without summary results. The fixture decisions exercise the pipeline. Engineering acceptance and history alignment were outside these checks.

Workflow navigation. In disposable studies, leave a single revision waiting for each component. Select the Workflow row and open its evidence once. Confirm the exact ID and available views. With two pending targets, require a choice. Change the report or initialization evidence between selection and opening and verify that Studio refuses the stale action. Run tests/test_workflow_init.py, tests/test_workflow_models.py and tests/test_productivity_baseline.py in Studio.

The direct SPE1 path retained 15 evidence views and five decisions. The protocol counted 41 administrative actions against 59 in the tagged 1.2 baseline, or 30 against 48 excluding setup and operations. The modeled reductions were 30.5% and 37.5%. Timed human comparison was deferred until after release.

Studio CI run 53120850868 recorded 1,437 passes and 31 skips on Python 3.12. The separate scripted rehearsal used Flow 2026.04. The maintainer accepted the recording and automated evidence for workflow review. The Norne case lacked a recorded finding to trace to a cell or well. Missing mandatory evidence, a computer restart and independent operator interpretation were not demonstrated by the rehearsal.

## Contents

- [1.2.0 implementation and compatibility checks](Test-Cases-1-2-0-implementation-and-compatibility-checks)
- [At a glance](Test-Cases-At-a-glance)
- [How a test case runs](Test-Cases-How-a-test-case-runs)
- [Data sources](Test-Cases-Data-sources)
- [TC-02 Study input from a deck, or from another study](Test-Cases-TC-02-Study-input-from-a-deck-or-from-another-study)
- [TC-04 Geo inputs: tops, LAS logs, horizons, grid spec](Test-Cases-TC-04-Geo-inputs-tops-LAS-logs-horizons-grid-spec)
- [TC-05 Well inputs: wellheads and surveys](Test-Cases-TC-05-Well-inputs-wellheads-and-surveys)
- [TC-06 Production history](Test-Cases-TC-06-Production-history)
- [TC-07 File data: SEG-Y, surfaces, grids, documents](Test-Cases-TC-07-File-data-SEG-Y-surfaces-grids-documents)
- [TC-08 The whole study from raw data: Volve to a run](Test-Cases-TC-08-The-whole-study-from-raw-data-Volve-to-a-run)
- [TC-09 Volve's raw data: every type together](Test-Cases-TC-09-Volve-s-raw-data-every-type-together)
- [Engine scenarios](Test-Cases-Engine-scenarios)
- [Verification traceability matrix](Test-Cases-Verification-traceability-matrix)
- [Running the cases](Test-Cases-Running-the-cases)
- [References and tolerances](Test-Cases-References-and-tolerances)
- [Norne and SPE3: OPM Flow against Eclipse](Test-Cases-Norne-and-SPE3-OPM-Flow-against-Eclipse)
- [Agent behaviour](Test-Cases-Agent-behaviour)
