## 11.1 Acceptance layers

Model constraints → server-side validation → QC and engineer review (or explicit automatic policy) → deck cross-model checks and parser → initial-state acceptance → numerical execution → engineering interpretation. Each layer answers a different question. A successful software state transition or test does not establish physical truth. Preserve the exact approved versions, QC report hashes, input provenance, deck/includes, solver settings, release identifiers and review rationale.

For each phase, compare the decrease in surface-equivalent inventory since the first aligned report with cumulative production less injection over the same interval. Subtract aquifer influx for water when FAQT is available. Use consistent surface units and exact matching timestamps. For example, if oil in place falls by 100 STB, production rises by 110 STB and injection rises by 10 STB, the residual is zero. This example illustrates the accounting only.

Core evaluates FOIP/FOPT, FWIP/FWPT and FGIP/FGPT, with FOIT, FWIT, FGIT and FAQT where stored. An absent optional term contributes zero to the calculation. Verify that omission is physically appropriate for the case. A missing required inventory or production vector, or fewer than two aligned times, yields not_tested. Do not interpret that state as a pass.

In arsnt/validators/sim_qc_dataset.py, evaluate_material_balance divides the absolute residual at each time by a fixed scale. The scale is the largest of the absolute starting inventory, absolute end-to-start changes in cumulative production, injection and influx, and 10⁻¹². The default relative tolerance is 0.001 (0.1%). Inspect the worst step and the input vectors. Passing this check does not validate the history match, phase behavior or local saturation distribution.

## 11.2 Verification traceability

SPE1: basic black-oil simulation and reverse deck. SPE3: gas cycling represented with black-oil tables; Eclipse comparison limited to available oil vectors. SPE9: heterogeneous deck and reverse-loop verification. SPE10 Model 2: large heterogeneous grid and successful execution; no machine-readable external numerical reference in the documented sample. Norne: integrated field deck, simulator comparison, history matching and scenarios. Volve: raw data ingestion and workflow integration; deck-derived inputs are identified and raw-data runs are not a history match.

SPE1 supplies the current known-answer history match. Earlier reports used a different synthetic fixture. TC-02 and TC-04 through TC-09: data-management coverage. Agent tests: repeated scenarios on each tested AI client (Claude Code, Codex CLI and Antigravity CLI), including missing inputs and refusal of prohibited actions. Behavioral tests demonstrate observed behavior under tested permissions, not adversarial security certification.

The default release suite, as documented in Test Cases, includes TC-02, TC-06, Norne and SPE3 comparisons. Volve cases, SPE10 and NORNE-HM are separately selected. Review the attached release report for measured value, reference, tolerance, rationale, environment and file hashes. Treat skipped, not-applicable and human-interrupted checks separately from passes. This reference is a map of evidence, not a new test report.
