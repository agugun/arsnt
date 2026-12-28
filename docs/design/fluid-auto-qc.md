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
the hook. This increment does not capture failed builds, add a persisted
pending/failed job lifecycle, create an automatic retry command, or integrate
automatic receipt display in Studio. Existing explicit review registration
remains available for refreshed evidence; the automatic identity cannot be
retrofitted by a user. Historical captures do not imply current source freshness.
A failed multi-component import can leave historical QC file records, just as
existing report artifacts may remain; these are not model acceptance records.

User Guide, Developer Guide, Test Cases and Troubleshooting originals require
coordinated scoped amendments and maintainer review before release. Engineering
Methods unchanged. This repository note is implementation evidence rather than
an alternative master guide.
