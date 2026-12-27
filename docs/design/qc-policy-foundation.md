# Versioned QA/QC eligibility foundation (#451)

Parent #439 / #446. This is a Core-internal foundation, not the public Core–Studio wire contract,
a released rule catalog, a numerical tolerance standard, or a new approval command. It does not
modify existing model creation, report contents, legacy approval or initialization/run gates.

## Existing rule audit

Source baseline: Core commit `013205ee9ebb7d41dfedfdce863fd0b643c42cbe`. The source below
continues to own existing deterministic calculations and gates; do not reimplement them in Studio.

| Scope | Existing producer | Examples and adaptation gap |
|---|---|---|
| Fluid | `validators/fluid.py:validate`; `notebooks/qc_lib.py:lab_checks, match_checks, table_checks, run_all_checks` | Phase-dependent PVT tables, ordering/regions, PVT properties and lab/model comparisons. Validator short keys such as `required`, `regions` and `range` are not unique checks. Notebook findings have human-readable labels. Informational CCE/SEP constants are not approved acceptance thresholds. Pairing, finite samples, experiment/branch identity, units and reference conditions need explicit engineering rules. |
| Geo | `validators/geo.py:validate`; `notebooks/geo_qc_lib.py:run_all_checks`; `geo_import_qc_lib.py:run_all_checks` | Required grid geometry and arrays, length, regions, faults, distribution/surface/well/volume checks. Different imported and built evidence; applicability and masks must be explicit. One-sided ranges and region conversions need finite-input tests. |
| Rock/SCAL (res) | `validators/res.py:validate`; `notebooks/res_qc_lib.py:run_all_checks` | SCAL family and monotonicity/endpoints, contacts, ROCK, region arrays and aquifers. `regions` can issue both errors and warnings; not safe to classify solely by the short key. Some checks depend on the selected geo revision; prove that compatibility. |
| Wells | `validators/well.py:validate`; `notebooks/well_qc_lib.py:run_all_checks` | Required well/completion/events and grid references, trajectory, history/control diagnostics; distinguish absent optional measured data from not running an applicable required check. |
| Initialization | `deck/init_review.py` | Existing view and launch gate remain authoritative. Exact initialization identity and dependency carry-over are #441; no reuse from approximate FIP comparisons. |
| Run | Simulation and result services; #442 | Execution/result integrity and engineering checks remain a separate scope: no simulation success implied by model QC eligibility. |

`validators._util.Issues` emits error/warning rows only; `validators.run`/ `split`
does not enumerate every successful check, and some repeated keys have different meanings.
`notebooks/qc_lib.finding` returns display strings and pass/warn/fail/n/a;
`runner.py` executes notebook and stores payload, summary, executed notebook and report.
A missing finding is not evidence that a rule passed or was inapplicable. Legacy import
exceptions and AUTO behavior are not changed by this PR. Related existing tests:
`test_data_server.py`, `test_validators_geo_well.py`, `test_schema.py`,
`test_qc_notebook.py`, `test_geo_qc_notebook.py`, `test_res_qc.py`,
`test_well_qc_notebook.py`, `test_decision_rules.py`, `test_unit_systems.py`.
Their presence is not a claim they were executed.

## Domain records and boundaries

`arsnt/core/qc_policy.py` defines frozen records using plain Python, with canonical,
domain-separated, schema-1 SHA-256 identities (sorted JSON keys, sorted catalog rules,
overrides, observations and anchors, no mutable nested lists). There is no default catalog.
The future trusted Core producer must select an engineering-reviewed, nonempty catalog for an
exact scope and enumerate one observation per rule. A rule ID/version describes a specific check
and applicability, with source metadata, category and severity. Under this initial profile model
only a rule explicitly permitting configurable materiality may switch between material and
advisory; mandatory severity is fixed. Profile author and rationale and per-override
justification are recorded. The exact catalog digest is part of the profile digest. No
threshold-configuration interface is exposed until rule-specific comparator, bounds, units,
reference conditions, normalization and tolerance provenance are settled.

The caller provides the expected current `RunIdentity` (run ID, scope, subject, exact revision,
dependency and profile digests) and matching `QCRun` with global execution and per-rule
observations. A separate snapshot digest covers every observation and overall execution;
changing an observation changes it even if an erroneous producer reuses the run ID.
Per-observation finding identity binds the run identity, rule version, applicability,
execution, result, reason and all evidence references. An evidence reference specifies an
exact Core source identifier, content SHA-256 and anchor; multiple anchors of one source must
agree on its digest. The source registration/manifest, anchor resolution and content verification
are producer responsibilities. The evaluator does not open files or infer source trust from a
digest. The future persistence layer must enforce immutable run publication and a new run ID
for regeneration; an identity string supplied by a caller isn't proof of those invariants. The internal
publication primitive below provides the file-level portion, not the authority boundary.

| Input/state | Eligibility handling |
|---|---|
| Applicable, complete, pass with evidence | Pass. No acknowledgment. |
| Mandatory failure or not evaluated (including unknown applicability or execution error) | Blocking; cannot be acknowledged away. |
| Complete applicability determination with catalog-defined N/A code and evidence | N/A, not pass. No acknowledgment. Invalid/undeclared N/A refused. |
| Material failure with evidence | Material warning; blocks until exact finding is explicitly acknowledged with nonblank justification. |
| Advisory failure | Advisory diagnostic; nonblocking. |
| Optional explicitly not evaluated with reason | Visible unavailable, nonblocking if the overall run is complete. |
| Omitted expected observation | Incomplete record, blocking even for optional rules: producer must explicitly report unavailability. |
| Pending/running/interrupted/error overall run | Blocks, even if some recorded outcomes pass. A complete run with a pending/running observation is inconsistent and refused. |
| Unknown/stale/duplicate rule, profile, run, conflicting source hash, or unrelated/stale/duplicate acknowledgment | PolicyError; no eligibility verdict. Caller must fail closed and present the reason. |

The outcome and underlying applicability, execution, result, category and effective severity stay
distinct. `Eligibility.eligible` means **the supplied trusted evidence passes this policy
aggregation only**. It is not an engineering approval, identity-authentication result,
submission, case selection, run authorization or readiness under existing guards. An explicit
acknowledgment's digest binds the exact warning hash, reviewer, justification and affirmative
flag. The evaluator can check association but cannot authenticate the person, enforce human-only
authority, or record a timestamp; the authorized decision transaction must do that. No warnings
are inferred from absence, no user-facing controls or new API/MCP tool are exposed.

## Internal snapshot publication (#548)

`arsnt/core/qc_snapshot.py` publishes a canonical schema/version-1 JSON record of
the full catalog, profile and complete run under
`<file_store>/qc-policy-v1/<run_identity_sha256>.json`. All expected rules must
have explicit records; failures and unavailable checks are preserved, not treated
as accepted. A same-directory temporary file is flushed before an atomic hard-link
create-if-absent; identical retries are allowed, different bytes for the same
identity are refused (regeneration needs a new run ID). Unsupported filesystems
fail without an overwrite fallback. There is no crash-recovery or directory-entry
durability guarantee yet.

`publish` returns the SHA-256 of the entire file. `load` requires both the exact
expected run identity and independently retained file digest, verifies the bytes,
reconstructs typed records, refuses unknown/noncanonical schemas and revalidates
the policy associations. This is distinct from the run's domain-separated
observation snapshot digest. The file store is assumed Core-controlled; the
caller must still verify the source files, anchors, revision and dependency
identity and bind the publication digest transactionally in an authoritative
database record. No actual producer calls this module yet; no acknowledgment,
approval, readiness or CLI change is authorized by a stored snapshot.

## Integration follow-up (partially implemented)

1. Map actual validators and notebook checks to stable IDs and versions, with reviewed scope,
   applicability predicates, mandatory constraints, materiality, evidence/row/cell anchors,
   units/reference conditions, threshold sources and independent numerical tests. Address
   nonfinite, zero denominators, branch matching and excluded samples explicitly. Never
   generate passes by interpreting an empty legacy findings list.
2. Generate and verify revision/dependency and content hashes from the actual Core sources with
   #438's versioned schema, including file manifests and recovery. Persist expected rule
   coverage, immutable run snapshots and historical profile versions; bind the internal
   file publication (#548) to an authoritative Core transaction, including crash recovery
   and approval checks.
3. Add server-authenticated acknowledgment persistence with actor/timestamp, exact
   snapshot/finding identity, validated warning justifications and rollback. Revalidate the
   current exact engineering identity, existing stricter gates and all selected components
   in the transaction; preserve historical decisions and explicitly adopt a candidate only
   when asked. Retire production AUTO carefully under #446.
4. Declare a versioned read-only engineering finding/eligibility contract only after those
   pieces exist. Until then the M0A.1 readiness projection (separate PR #450) must remain
   `not_evaluated` for the new policy. Native Studio displays Core results, never classifies
   rules or writes decisions. Keep #441 initialization and #442 run gates separate.

Tests in `tests/test_qc_policy.py` use synthetic classifications and dummy content digests,
not actual engineering evidence. They exercise deterministic identity and policy behavior,
not reservoir numerical accuracy, real-QC execution, UAT or productivity.
