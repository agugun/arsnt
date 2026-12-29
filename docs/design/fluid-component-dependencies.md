# D5 — bind fluid component dependency observations (#640)

The existing draft stored presence/numeric scope now includes an
`arsnt.fluid_component_dependencies.v1` record in its hashed dependency
manifest. The raw fluid stored-data fingerprint, public QC-data v1,
six-scope envelope, rule catalog/profile versions and legacy validators
are unchanged. As before, neither a receipt nor a preflight grants acceptance.

## Captured component identity

A single SQLite snapshot captures the revision header, exact PVT rows,
registered lab artifact selection, component specification fields and
source registry relationships. The standalone stored-policy reader and
integrated workspace producer use the same component projection. File-byte
checks use the detached registration records, with no extra DB reads.
The public raw QC-data read does not perform the component file reads or
expose the new internal field.

The dependency manifest binds:

- The exact typed SQLite values of `spec_json`, `assumptions_json` and
  `user_description`, via SHA-256 of canonical type-tagged scalars. In
  particular, changes to stored tuning configuration/evidence inside the
  specification affect identity even if all PVT cells are unchanged. A
  missing value has its own typed digest, not a fabricated default.
- The source-deck file ID, linked source file IDs, roles, and exact typed
  hashes of each registration's path, kind, digest and size. Relinking
  identical bytes under another file ID or registry path changes identity.
- The source-byte integrity diagnostic from #635: observed digest and size,
  status and reasons, including missing or changed files and unverified
  configurations. A source linked in both roles is verified once.

No raw specification/assumption content or file paths are disclosed by
the added manifest. This captures identity, not the semantic correctness of
specification inputs, sample, raw workbook, or tuning record. A passing
registered-byte comparison does not prove the derivation of a PVT table.

The same existing stored-scope dependency digest now changes when any of
these identities or byte observations change; the aggregate inventory digest
changes too. Other scoped observations and the stored table fingerprint
do not change solely because a component dependency changes.

## Historical and current evidence

Current manual review registration, automatic submission capture/status
and read-only/locked preflight recompute the dependency manifest through the
same workspace capture. A stale receipt cannot be used against a new
current capture. The locked preflight reports a diagnostic blocker when
registered-source integrity fails or is not evaluated; it retains its
existing unconditional production-policy/coverage/authority blockers.
There is no warning acknowledgment or legacy waiver for these diagnostics.

A historical bundle from before the binding still loads exactly, including
existing v1/v2 policy results. Its displayed current inventory is stale and
must be refreshed. A refresh creates a new review identity; it never
overwrites the old bundle. For the exact automatic submission identity,
the existing lifecycle reports a captured-but-changed receipt as stale and
does not retry/overwrite it. The existing manual fresh-review path remains
available. No new acceptance or automatic resubmission is introduced.

## Boundaries

The SQLite snapshot or writer lock does not lock external file bytes.
The existing source-integrity check detects ordinary changes during reads,
not a complete immutable input snapshot. Hashing source files on current
capture has unmeasured performance cost. INCLUDE closure, parse-time source
binding, authenticated immutable artifact storage, source/workbook/sample
and tuning semantic verification, solver validity, full case dependencies
and M3 initialization acceptance remain separate work. This PR does not
modify deck/Flow, case adoption, approvals or accepted revision behavior.
No release or engineering activation is implied.

## Regression evidence

639 selected tests passed: all locally available `test_fluid*.py` modules
except the NeqSim-dependent fluid-generation pipeline, plus
`test_qc_policy.py`. Twelve new tests cover exact source/file/specification
drift, same-byte relinking/path changes, a concurrent SQLite writer,
unchanged raw data transport, historical v2 bundle readback and fresh
receipt refusal, automatic status and locked preflight. The exact gzip
fixture was captured from the pre-D5 #634 producer using synthetic rows.
Pytest plugin deprecation warnings only. This branch is based on merged
#634/#636; D4 PR #639 is deliberately independent. No field, solver or
full-suite execution claim.

Developer Guide (manifest identity/currentness), Engineering Methods
(component scope), Test Cases, Troubleshooting (stale refresh), User Guide
(future engineering acceptance flow) are planned for verified master review.
No master edits or approval.
