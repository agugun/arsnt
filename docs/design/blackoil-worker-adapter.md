# Internal NeqSim black-oil worker adapter (#733)

After the joined native synthetic qualification in #731/#732,
`arsnt.pvt.blackoil_worker.compute_black_oil_draft` is a computation-only
candidate, not a deployed worker. It calls the existing
`arsnt.pvt.engine.generate_black_oil`, not an alternative solver. Core still
prepares the trusted immutable job, owns the database, independently validates
candidate rows and records only a draft. No acceptance is enabled.

## Developer Guide: explicit contract

The input is a single UTF-8 JSON object with schema
`arsnt.fluid-blackoil-input.v1` and exactly these additional fields:

- `spec`: all fields of the existing `FluidSpec.to_dict()`, including
  characterization and tuning parameters (explicit null for unset optional
  coefficients). Composition order is preserved for engine construction.
- `p_min`, `p_max`: bar, increasing positive range; `n`: integer 4–64.
- `stages`: 1–8 explicit objects with `pressure` (bar) and `temperature`
  (degrees C).
- `salinity_ppm`, `p_ref_water` (bar or explicit null for engine bubble-point
  reference).

All supplied numbers must be finite and not booleans. Inputs up to 64 KiB,
at most 64 named components and 64 TBP entries, 1–32 pseudocomponents,
bounded component names, and the existing characterization total of 99–101
mol percent are supported. These are adapter admission bounds, not a new
engineering acceptance policy or qualified resource ceiling. No paths,
model/workspace IDs, credentials, executable selectors, additional keys or
implicit caller defaults are accepted. NeqSim is imported after input checks.

Output is bounded single-region METRIC live-oil/dry-gas
`arsnt.fluid-draft.v1` JSON (maximum 4 MiB): PVTO, PVDG, PVTW and DENSITY
with the engine's existing numerical values and no added metadata.
The engine summary, tuning evidence, source linkage, RSVD/PBVD and acceptance
are intentionally not projected into this narrow envelope. There is no CLI,
MCP registration, launcher, subprocess, database or artifact-store access
in this module.

## Engineering Methods

Existing depletion/separator flash, undersaturated oil, dry-gas and McCain
water methods and their METRIC quantities are unchanged. In particular,
the existing engine enlarges the requested maximum pressure when needed
to at least 1.1 times bubble point. The adapter does not tune the fluid or
assert that the upstream characterization, lab match or engineering choices
are valid. It must not fabricate RSVD/PBVD. Core's independent legacy
validation is still required; full material review and acceptance are
not implied by a successful draft.

## Test Cases and Troubleshooting

Contract tests cover pass-through of explicit options, unknown keys, duplicate
JSON keys, bounds, nonfinite values, invalid engine rows and engine failures.
The mock-engine roundtrip uses real disposable Core prepare/submit, exact replay,
legacy validation, one draft and zero approvals. The NeqSim-dependent test
uses the existing built-in example with the same 20–400 bar, n=10 settings
as the established engine test; it runs when the real dependency is installed.
No JVM or native resource limits are qualified by this in-process test.

Invalid requests or engine failures return no artifact; never fall back to
synthetic tables. The owner must still qualify a fixed held-child bootstrap
with the actual JVM, including independent UID/scope, JVM output isolation
(only artifact bytes on the collector pipe), resource sizing, completion and
cleanup. Durable supervisor retention, installed authorization, provenance
admission and engineering acceptance remain separate work. User Guide
unchanged until a supported engineer-facing route exists.
