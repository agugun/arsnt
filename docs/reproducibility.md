# Reproducing ARSNT results

ARSNT is an orchestration and modeling workflow around OPM Flow, not a new numerical simulator.
For research and engineering reports, distinguish software execution, regression evidence and engineering validation.
Use a released version or record the exact source commit; do not compare an unreleased build with an unlabelled reference.

## 1. Identify the environment

For the documented v1.1.0 baseline use the [release](https://github.com/agugun/arsnt/releases/tag/v1.1.0)
and its attached arsnt-verify-1.1.0.json/.md and arsnt-agents-1.1.0.json/.md reports. The release reports are
recorded evidence, not an assurance for a new study. Install according to the version-matched User Guide.

```bash
arsnt --version
arsnt doctor
flow --version
arsnt samples list -v
arsnt verify list
```

Record OS/WSL, Python, OPM Flow, NeqSim, ARSNT version and commit, enabled AI client (if used), hardware
and relevant configuration. Use a new workspace and output folder; do not run tests in a production study.

## 2. Fetch and verify inputs

```bash
arsnt samples fetch all --derive
arsnt samples verify opm-tests norne-history
arsnt verify all
```

The default group runs TC-02 (deck ingestion/rebuild), TC-06 (history input), NORNE-ECL and SPE3-ECL
(comparisons with recorded Eclipse runs). Data sources are pinned in [the catalog](../arsnt/samples/catalog.py).
The verify report records the exact environment, sample state, checks and tolerances. Keep report.json and report.md.

## 3. Optional scenarios

| Command | Purpose | Prerequisites |
| --- | --- | --- |
| `arsnt verify SPE10` | SPE10 Model 2 rebuild and run at scale | Catalog data; adequate memory and runtime |
| `arsnt verify NORNE-HM` | History-matching workflow on Norne | Catalog data and sufficient runtime |
| `arsnt verify volve` | TC-04, TC-05, TC-07, TC-08, TC-09 | Authorized Volve deck/raw data and applicable review decisions |

With the Equinor Volve Data Village listing enabled in your Databricks workspace and a configured CLI profile:

```bash
arsnt samples fetch volve volve-raw --databricks <profile>
arsnt samples verify volve volve-raw
arsnt verify volve
```

Replace <profile> with the actual profile; use an authorized local copy with --from if needed.
Do not redistribute the data merely because it can be downloaded. See [data and licensing](data-and-licensing.md).
Case folders can be built and compared against pinned references using arsnt samples cases build --to <folder>
and arsnt samples cases check --to <folder>; replace the placeholder with your own output folder.

## 4. Interpret and report

- PASS/FAIL applies to the specific counted checks; report-only differences are recorded separately. NOT RUN and
  INCOMPLETE are not passes. Check all requested case IDs and the report status.
- Reference tolerances are in [references.json](../arsnt/verify/references.json). They describe regression
  comparisons, not universal physical accuracy or acceptance limits. Note intentionally dropped keywords and
  data derived or reverse-engineered from a deck. A successful run is not independent history-match validation.
- Preserve reports, input manifests/checksums, date, version/commit, environment, deviations and human decisions.
  Report failed and skipped cases as well as successful ones. Redact sensitive local paths and data before sharing.
- Review field model assumptions, pressure, contacts, fluid inventories, units, history match and forecast
  suitability separately. Do not treat the software as a certification or substitute for professional judgement.

For additional deterministic workflows see [testing scenarios](../testing/README.md). The agent verification
reports assess observed behavior in tested client configurations, not an absolute security guarantee.

## 5. Cite the software and inputs

Use [CITATION.cff](../CITATION.cff) to cite ARSNT. Identify the exact version (e.g. 1.1.0) or commit and a
stable release URL in the paper or report. Cite OPM Flow and other engineering libraries according to their
upstream citation instructions, and cite each dataset under its own attribution terms. No DOI or peer-reviewed
paper is asserted by this metadata.
