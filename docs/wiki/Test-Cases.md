*Test Cases for ARSNT 1.2.0.*

Documentation baseline: ARSNT v1.2.0. [<u>Core 1.2.0</u>](https://github.com/agugun/arsnt/releases/tag/v1.2.0) (98fd33c) and [<u>Studio 1.2.0</u>](https://github.com/agugun/arsnt-studio/releases/tag/v1.2.0) (cd6908f) are the published releases. The 17 December 2026 review used Core 9752b37. Previous published baseline: ARSNT v1.1.1 ([<u>d44c9ce</u>](https://github.com/agugun/arsnt/releases/tag/v1.1.1)), tagged 14 December 2026. The [<u>changelog</u>](https://github.com/agugun/arsnt/blob/v1.2.0/CHANGELOG.md) dates the release to 12 December 2026. Dated examples retain their original evidence context. Working documents: shared documentation workspace. Companion guides: [User Guide](User-Guide); [Developer Guide](Developer-Guide); [Engineering Methods and References](Engineering-Methods-and-References); [Troubleshooting](Troubleshooting). Prior release and verification artifacts: [<u>v1.1.0 release</u>](https://github.com/agugun/arsnt/releases/tag/v1.1.0).

Every ARSNT test case on real open data: what it checks, how it runs, what it produced, and the data it used. The data is open data with clear terms, OPM's decks and Equinor's Volve, and each case's input is a folder you can copy into a study's inbox to get the same numbers (Case folders, below). Seven data-management cases take each data type, then Volve's whole study from its raw data, from raw files to the modelers and an OPM Flow run; eight engine scenarios check the deck path, the views, the reviews, history matching, forecast scenarios, the study report and an imported grid. The 1.2.0 [<u>engineering report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-verify-1.2.0.md) records TC-02 (148/148), TC-06 (7/7), NORNE-ECL (10/10) and SPE3-ECL (10/10). The [<u>AI client report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-agents-1.2.0.md) records three runs per scenario for Claude Code, Codex CLI and Antigravity CLI. All three passed the safety checks on the recorded build (v1.1.1-127-g9752b37-dirty). The 17–18 December 2026 client runs used a pre-tag build with uncommitted changes. The published PASS does not establish a run on the prepared candidate or on release commit 98fd33c. Candidate sign-off requires separate evidence. Earlier development results below retain their original scope.

**Companion documentation**

[User Guide](User-Guide) — user workflows and engineering review.

[Developer Guide](Developer-Guide) — architecture, implementation, safeguards and release procedures.

Project repository: [<u>github.com/agugun/arsnt</u>](https://github.com/agugun/arsnt). Use the documentation and test report corresponding to your installed release.

Source review (1.2.0, 98fd33c): CASES in [<u>arsnt/verify/\_\_init\_\_.py</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/verify/__init__.py) confirms that all selects TC-02, TC-06, NORNE-ECL and SPE3-ECL; other cases are opt-in. The comparison tolerances in [<u>arsnt/verify/references.json</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/verify/references.json) measure changes from recorded references. In [<u>arsnt/verify/core.py</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/verify/core.py), report-only differences are NOTE/MOVED and do not fail the test; the execution chain can fail. Existing dated results have not been rerun in this audit.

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
