# Draft fluid warning acknowledgment intents (#589)

M0A / #446 and #439. This internal Core prerequisite uses the merged
single-capture review and envelope (#575/#577/#580), independently of the
pending immutable bundle store (#585). Neither code path makes an engineering
decision. The draft rule catalog/profile still requires engineering review.

## Contract within Core

`WarningIntent(scope, finding_sha256, justification, confirmed)` describes
one selected warning. Require an explicit boolean true and nonblank
justification; preserve justification text exactly, including whitespace
around nonblank text. No actor, approval, or caller-provided severity.
`read_warning_intents(cfg, version_id, review_id, expected_inventory_sha256,
intents)` recaptures the selected review once, compares the displayed
inventory hash and validates every intent against Core's recorded assessments.
The pure `bind_warning_intents(review, expected_inventory_sha256, intents)`
helper also accepts a historical typed capture for association checks; this
does not verify current sources.

Rebuild the inventory and validate exact evidence and anchors from the
underlying policy snapshots; refuse mismatched or incomplete captures. Only
the existing evaluator's unacknowledged material-warning assessments with
recorded evidence can be referenced. No duplicate finding identities,
unknown/wrong-scope findings, mandatory failure, advisory, pass, not evaluated
or N/A can be submitted as a warning. The entire selection is validated or
refused, never partially submitted.

Return an immutable `WarningIntentBatch` bound to revision ID, review ID,
revision fingerprint and inventory digest. Each item retains its selection,
scope, finding SHA-256, rule ID/version, run identity and run snapshot hashes,
and original evidence references. Canonical digest is domain separated,
independent of selection order, sensitive to the exact justification. Empty
or partial selection merely represents a draft selection; it does not make a
model eligible. No actual acknowledgments, human authority, persistence,
automatic acceptance, CLI, schema or validation-policy change.

## Future authorized transaction

Only a trusted human decision service may authenticate the actor and
construct the actual `qc_policy.WarningAcknowledgment` records. It must
revalidate the current source and dependency identity, bind the registered
bundle receipt, use engineering-approved catalogs/profiles, verify nonblank
justifications and mandatory/legacy gates, and commit all selected decisions
atomically. A valid intent or its hash is not a trusted approval record.
Regeneration, changed review IDs or changed captured evidence require a
fresh review. No Studio change or extra mandatory engineer action in this slice.

## Verification

Base Core `c9c63dbaae93184883063d29d0f0af052a25a563`; Studio PR #245
and Core PR #588 independent. Python 3.12.16, pytest 8.4.2, pytest-xdist
3.9.0, Plotly 7.3.0, mcp 2.4.1, NumPy 2.3.5, SciPy 1.17.0.

Synthetic Core fixture: initialize a disposable DB, use
`tests.test_fluid_qc_dataset.version/populate`,
`tests.test_fluid_qc_contract._notebook` and
`tests.test_fluid_lab_policy_preview.raw_for` to capture stored tables and
lab payload. Exercise real warning findings across multiple scopes,
incorrect classifications/identities, per-finding justifications, stale
stored/lab/review identities, incomplete/forged captures and exact unchanged
DB and file-store bytes. No real field data or simulator run.

`python -m pytest -q -n 0 tests/test_fluid_warning_intents.py tests/test_qc_policy.py
tests/test_fluid_review_envelope.py tests/test_fluid_review_inventory.py
tests/test_fluid_review_transport.py`: **86 passed**, no skips.

Broader regression: `python -m pytest -q -n 2 $(printf '%s\n' tests/test_fluid*py | grep -v '/test_fluid_pipeline.py$') tests/test_qc_snapshot.py tests/test_qc_policy.py tests/test_review_readiness.py tests/test_m5_core_contract_gates.py`: **439 passed**, no skips. The NeqSim-dependent pipeline module was excluded because NeqSim is unavailable locally; full CI pending.

Docs impact: Developer Guide (draft intent binding and limitations), Test
Cases (integrity checks), Troubleshooting (refresh and refusal), all planned.
No original guides or Command Reference edits. Independent review,
full CI, production authorization, SPE1 UAT and field validation remain open.
