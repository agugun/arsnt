# Automatic structured fluid QC on submission (#613)

M0A (#446) requires routine QC without another engineer action. This increment
runs the existing six-scope structured draft projection after successful legacy
fluid submission (generated fluid, deck-source rebuild and direct import). It
does not replace the existing validator, report, or review/approval gates.

## Identity and state

The Core-owned review ID is `auto-qc-v1:` plus SHA-256 of canonical JSON
containing version_id, qc_report_file_id and qc_ready_at. The submission returns
its own transaction's header. The registry holds the DB writer lock, verifies
that the exact version is still qc_ready with the same report and timestamp,
verifies the legacy report bytes, and publishes/registers the exact fresh
inventory by the established immutable bundle mechanism. Same-submission
identical retries are idempotent; a resubmission creates a different identity,
even when the report is reused. Explicit review registration cannot create
reserved automatic IDs. Historical receipt lookup is unchanged.

The additive `structured_qc` result contains the trigger, version, report and
submission timestamp and either:

- captured: review ID, file ID, inventory digest and file digest;
- failed: a diagnostic message, no receipt claim. In-process capture exceptions
  are logged; the legacy submission has already committed.

Both states say engineering_acceptance = not_evaluated. Captured does not mean
all checks passed: the existing draft inventory includes failures, warnings,
unknowns and absent laboratory evidence. An automatic receipt is not an
engineer's review, acknowledgment or authorization; eligibility remains
unimplemented. No rule severity/tolerance change or database migration.

The result is carried through generated fluid, deck-source and import results;
failure is also included in their spoken summaries. Non-fluid submissions do
not run the hook. Legacy settings (including explicitly configured auto-approval)
retain their behavior until a separately authorized replacement is implemented.

## Read-only discovery

`arsnt fluid auto-review <version_id> --json` discovers only the exact current
submission receipt. Captured means the complete inventory matches the recorded
receipt at the read snapshot; stale, not_submitted and not_registered return no
receipt or summary. Missing registration cannot distinguish old Core from failed
capture. Corrupt evidence refuses. No registry writes or acceptance.

## Boundaries and next steps

Legacy validation/report-generation failure still returns/keeps a draft before
the hook. A failed build before submission has no current-submission lifecycle
or retry target. Studio #273 integrates automatic receipt discovery; lifecycle
display and retry control are a separate Studio increment. Existing explicit
review registration remains available for refreshed evidence. Historical
captures do not imply current source freshness.
A failed multi-component import can leave historical QC file records, just as
existing report artifacts may remain; these are not model acceptance records.

## Capture lifecycle and exact retry (#624)

The schema already freezes a qc_ready model header, including its QC metadata.
Rather than weaken that guard or add a migration, Core appends observations to
the existing append-only audit log. Tool `fluid_auto_qc_capture_v1`, profile
`core`, and the same SHA-256 submission tuple used by the reserved review ID
identify the observation. Pending is appended in the legacy fluid submission
transaction. Captured is appended atomically with receipt registration; a
failed capture appends failed under a writer lock only while the same qc_ready
submission remains current and no receipt is registered. The registered,
verified immutable receipt remains authoritative. Identical repeated
observations do not append duplicate rows. A storage failure may prevent
persisting a failure, leaving the pending observation; pending means no
confirmed outcome, not confirmation of a running worker. Historical
submissions are not updated or reassigned.

The original `fluid auto-review` v1 contract and states are unchanged.
`arsnt fluid auto-qc-status <version_id> --json` reads the lifecycle and
current identity (report file ID, submission timestamp and review ID) from
one snapshot. It distinguishes not_submitted, not_registered (older
untracked submission), pending, failed, captured and stale. A captured
observation without a registered receipt is stale; unreadable or corrupt
registered evidence refuses rather than claiming capture. The result includes
an explicit retry_allowed indication for unresolved current qc_ready targets;
this is not a grant of authority or a guarantee of future success.

`arsnt fluid retry-auto-qc <version_id> --report-id ID --submitted-at TIMESTAMP --json`
is an explicit routine QC action, not an engineering decision. Use the exact
timestamp returned by status (quote it as one CLI argument). It recaptures
under the existing registry writer lock, rejects changed/draft/approved/
rejected submissions, verifies the linked report, and never repairs a stale
or corrupt receipt. An identical already registered capture is idempotent;
a newly recovered receipt and captured observation commit together. A complete
orphan from an interrupted write may only be registered by identical fresh
capture under existing publication checks. Failed or refused retry exits 1
with a bounded diagnostic; query status again. No automatic background retry
or new QC rules, approval, baseline replacement, or initialization changes.
Neither capture nor retry implies all checks pass.

User Guide, Developer Guide, Test Cases and Troubleshooting originals require
coordinated scoped amendments and maintainer review before release. Engineering
Methods unchanged. This repository note is implementation evidence rather than
an alternative master guide.

### #624 verification

Pinned Core main: `8cdefd5833b3bf3155632f9ccabd4f5c7086abf8`.
Source and test fixture copies from GitHub; Python 3.12, Core source version
1.2.1, pytest 9.2.0, pytest-xdist 3.9.0, and disposable synthetic SQLite workspaces.

```
python -m pytest -q -n 4 tests/test_fluid_auto_qc_lifecycle.py tests/test_fluid_auto_qc.py tests/test_fluid_review_registry.py tests/test_fluid_acceptance_preflight.py tests/test_fluid_preflight_transport.py tests/test_fluid_review_receipt_transport.py tests/test_contract.py tests/test_data_server.py
123 passed, 1 skipped, 5 warnings in 11.10s
```

14 new tests, 109 existing passed; OPM bindings unavailable (one skip).
Warnings: anyio pytest plugin deprecation in five processes. Compile and
changed-file whitespace checks passed. Full CI, independent review, live
OPM/Studio pairing and engineering UAT remain pending. Command Reference
change flagged for owner approval, not applied. User Guide, Developer Guide,
Test Cases and Troubleshooting amendments planned; Engineering Methods not
affected. No master guide edits or approval claimed.
