# D4 — captured laboratory tuning comparisons (#637)

The existing NeqSim tuner checks saturation pressure, differential
liberation (DL) Bo/Rs, and oil viscosity. When no DL is supplied, the measured
separator GOR and Bo at bubble point may be used instead. These are existing
tuning criteria, not new production policy or universally recommended limits.

The tuner now emits a versioned `arsnt.fluid_tuning_observation.v1` record
from the same inputs, copied effective tolerance configuration and final
reported checks that drive its existing decision. A completed build stores
this observation alongside its tuned fluid specification, sample label,
assumptions and checks in `fluid_model_versions.spec_json`; notebook builds
also retain it in the registered QC payload. The existing build return and
pre-write tolerance-miss response expose it. HTML builds retain it in the
specification without inventing a notebook payload. No database schema,
acceptance or tolerance changes are made.

## Comparison identity and applicability

| Check | Applied target | Configuration key |
| --- | --- | --- |
| Psat | Positive measured saturation pressure | psat |
| DL Bo | DL supplied; positive reference volume factor | bo |
| DL Rs | DL supplied; positive reference solution gas ratio | rs |
| Separator GOR | No DL; measured GOR supplied | gor if configured, else rs |
| Separator Bo at Pb | No DL; measured Bo supplied | bo |
| Oil viscosity | Viscosity series supplied; positive reference viscosity | mu_o |

Signed fractional errors are compared using the existing inclusive
`abs(error) <= tolerance` predicate. Actual configured values are retained;
there is no reconstruction from today's defaults. The actual used separator
stages and explicit/default source are captured for the summary tuning path.
When DL is selected, separator targets do not substitute for DL. When an
optional series or summary target was not supplied, a source-defined reason
records that the comparison was not applicable to this tuning run. A supplied
zero or invalid denominator or missing reported check remains not evaluated;
it is not treated as a passing comparison. Counts of positive, zero, missing
and invalid targets describe the supplied rows, not model pairing.

The record verifies the *reported* error against the captured threshold and
reported pass flag; invalid or contradictory records are not evaluated. A
comparison pass is not a fit acceptance decision. The actual engine may
exclude some experiment rows; neither these comparisons nor their target
counts establish complete model/observation pairing. The separate five
descriptive fit diagnostics remain unchanged; no CCE or DL density threshold
is introduced.

The record is detached from mutable input objects, serialized as strict JSON,
and bound to a SHA-256 digest of canonical bytes. If capture cannot be
serialized it records an unavailable state, preserving legacy tuning
behavior. `read_stored(spec)` distinguishes historical missing captures
from invalid/inconsistent records and checks the recorded digest and check
association; these are integrity observations, not authentication. The
caller cannot use a self-consistent record as a permission or acceptance
token. The legacy accept-tolerance-miss behavior is unchanged and the
recorded comparison still fails; that legacy choice is not authenticated
per-finding authority.

Raw workbook identity, sample compatibility, exact pair coverage, independent
EOS reproducibility, derivation of PVT tables, actual source/case dependency
binding and production policy/authority remain open. The record is not yet
part of the six-scope policy receipt or locked preflight. No paths to
workbooks are stored in the observation.

## Test and documentation evidence

Unit/regression tests use synthetic data and actual stored SQLite spec
readback. The real NeqSim test suite checks DL and summary tuning and the
legacy stop/continue behavior, including custom tolerance and separator
stages; see the PR for exact execution results and environment limitations.
No field-data validation or full-suite/production approval claim.

Developer Guide (capture contract), Engineering Methods (relative error,
applicability and experiment basis), Test Cases (actual synthetic
regressions), Troubleshooting (missing or outside-tolerance comparisons)
and User Guide (future acceptance flow) are planned for verified master
review. No master edits or release approval.

Local run: 646 passed across all available fluid modules except
`test_fluid_pipeline.py`, plus `test_qc_policy.py` (19 new pure observation
tests included). Installed NeqSim 3.32.0 and ran actual pipeline tests:
6 passed, 1 deselected (the existing real notebook test). The latter was
attempted separately but its Jupyter kernel failed to start because IPC
socket binding was denied in this execution environment. The real EOS
HTML path, summary tuning with custom tolerances and explicit/default
stages, both tolerance-miss decision paths and notebook-payload persistence
with the repository's notebook stand-in passed. No real executed notebook,
Flow or field-model evidence is claimed. Pytest plugin deprecation and JVM
shutdown signal-handler notices were observed.

Successor: [D4 actual comparison pair coverage](fluid-tuning-pair-coverage.md) extends capture for new tuning runs; the original v1 limitations remain historical.
