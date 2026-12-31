# Built Geological notebook source-emission scope audit (#788)

This is a read-only source coverage audit, following the geological source
inventory (#767) and separate imported-grid audit (#779). It does not run a
new acceptance policy or change notebook thresholds, findings, commands, the
database or existing gates. Its public helper
`arsnt.validators.geo_built_scope_audit.audit_built_scopes(capture, summary)`
requires a separately retained loader-shaped input from the built notebook
and its recorded summary; these are not authenticated or immutable simply
because the helper accepts them.

The audit uses the 20 pinned built finding definitions in
`geo_policy_review`, including revision-level aggregates and zone-specific
surface thickness findings. Passing zone findings need not carry an
`affects.zones` field: the source check label retains the exact zone name.
Identities are compared as sets (not counts alone), duplicate scope identities
are refused, and absent expected versus unexpected observations are reported
separately. The summary's identity and per-status counts must agree with the
captured revision and recorded findings.

Expected identities are derived from source population, not from the recorded
outcomes: tops and depth geometry, independently captured well/log populations
and comparable columns, arrays and optional volume-zone inputs. Source
placement, log comparison and reservoir-log primitives are reused to derive
emission conditions, not to validate numeric outcomes independently. For
example, all-unplaced upscaled rows are a well execution diagnostic of the
existing source, not an inferred pass or ordinary missing-logs finding.
Unexpected execution diagnostics do not erase expected findings; expected
diagnostics missing from the summary remain unresolved. Malformed or ambiguous
capture identities are refused. Arbitrary exceptions and corrupted source
data are not comprehensively predicted; unexpected execution diagnostics and
missing expected identities remain visible or invalid captures are rejected.

The coverage result does not validate the numerical status, thresholds,
policy applicability, severity, full engineering evidence, authenticity,
freshness, or eligibility. Imported-grid and legacy validator sources are
explicitly excluded (22 and 14 definitions respectively); a no-emission
definition does not mean passed. Only the observed findings retain their
source status and evidence. Engineering eligibility and full policy scope
completeness stay `not_evaluated` even on an exact scope match.

Test evidence: `tests/test_geo_built_scope_audit.py` exercises the actual
built notebook loader and summary writer against disposable SQLite/registered
file fixtures, all 20 definitions across source branches, pass/warn zone
identity, same-count substitutions, unavailable and conditional inputs,
execution diagnostics, duplicate and malformed capture refusal, and
nonmutation. This is source behaviour regression, not field accuracy or
engineering acceptance evidence.
