# All pinned Rock/SCAL source-emission scope audit (#776)

Parent #439; extends #774/#775. The existing `audit_stored_scopes` schema
v1 and its 62-definition coverage remain unchanged. Internal
`audit_all_source_scopes` schema v2 uses the same independent stored table
capture, exact revision and pinned source catalog checks, extending the
comparison to all 86 source definitions. The new `source_scope_coverage`
field describes exact identity matching only.

| Added family | Definitions | Expected source-emission instances |
| --- | ---: | --- |
| Region | 18 | One per keyword/table definition regardless of read/result state |
| Notebook: SWOF presence | 1 | One global outcome |
| Notebook: detailed SCAL | 4 | One of each per selected valid seeded SATNUM with water rows |
| Notebook: ROCK compressibility | 1 | One per typed stored ROCK region key |

Region array bytes, constants and read states affect the source results but
not their instance identities; not read, refused, missing, wrong length and
absent sources retain their original outcomes. Do not infer a valid array
from matching identities. The notebook selects SWFN/SGFN/SOF3 if family 2
alone is present; mixed and empty populations use the SWOF/SGOF view.
Independent enumeration uses positive integer SATNUM seeds from selected
tables and raw equality for water-row selection, preserving the integer
seed identity even when a real-valued water key equals it. Gas-only,
unselected or unseeded invalid groups do not emit detailed notebook
diagnostics. Invalid cells in selected water groups do emit the four
not-evaluated diagnostics. ROCK keys are exact typed keys even when invalid.

No scientific comparator, threshold, severity, required policy scope,
rule-defined applicability or evidence authentication changes. The audit
does not recalculate endpoint interpolation, prove actual numeric results,
authenticate source bytes, provide immutable QC receipts or authorize a
decision. Matching all source scopes does not mean all engineering checks
are implemented or passed. Unsupported source populations, legacy-only
checks and policy/acceptance gates remain separate.

Tests compare against the actual dataset builder for both stored families
and units, absent/constant/unavailable/refused/verified arrays and wrong
length, empty/mixed populations, missing SOF3, gas-only/invalid groups,
typed seed and ROCK keys, unavailable values, duplicates, missing families,
same-count substitution and v1 compatibility. Run
`python -m unittest -v tests.test_rock_all_scope_audit tests.test_rock_scope_audit tests.test_rock_policy_review`.
No field-model validation claimed.

Docs: Engineering Methods (coverage limitations), Developer Guide (v2
identity audit), Test Cases (edge cases) planned. No public contract, UI,
Command Reference, schema migration, permissions or production acceptance
change. No working master edits.
