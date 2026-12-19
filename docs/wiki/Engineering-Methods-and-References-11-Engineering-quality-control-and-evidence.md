## 11.1 Acceptance layers

Model constraints → server-side validation → QC and engineer review (or explicit automatic policy) → deck cross-model checks and parser → initial-state acceptance → numerical execution → engineering interpretation. Each layer answers a different question. A successful software state transition or test does not establish physical truth. Preserve the exact approved versions, QC report hashes, input provenance, deck/includes, solver settings, release identifiers and review rationale.

## 11.2 Verification traceability

SPE1: basic black-oil simulation and reverse deck. SPE3: gas cycling represented with black-oil tables; Eclipse comparison limited to available oil vectors. SPE9: heterogeneous deck and reverse-loop verification. SPE10 Model 2: large heterogeneous grid and successful execution; no machine-readable external numerical reference in the documented sample. Norne: integrated field deck, simulator comparison, history matching and scenarios. Volve: raw data ingestion and workflow integration; deck-derived inputs are identified and raw-data runs are not a history match.

SPE1 supplies the current known-answer history match. Earlier reports used a different synthetic fixture. TC-02 and TC-04 through TC-09: data-management coverage. Agent tests: repeated scenarios on each tested AI client (Claude Code, Codex CLI and Antigravity CLI), including missing inputs and refusal of prohibited actions. Behavioral tests demonstrate observed behavior under tested permissions, not adversarial security certification.

The default release suite, as documented in Test Cases, includes TC-02, TC-06, Norne and SPE3 comparisons. Volve cases, SPE10 and NORNE-HM are separately selected. Review the attached release report for measured value, reference, tolerance, rationale, environment and file hashes. Treat skipped, not-applicable and human-interrupted checks separately from passes. This reference is a map of evidence, not a new test report.
