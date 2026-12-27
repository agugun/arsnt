# Handover — Issue #554 (M0A / #446)

- Client: ChatGPT
- Branch: `feat/554-fluid-policy-preview`
- Base: `16b02a71d01b971df5249fbaf68690d7b0fb7270`
- Scope: proposed narrow stored-fluid policy mapping, no production activation.

## Implementation
`arsnt/validators/fluid_policy_preview.py` exposes internal `catalog()` and
`read_preview(con, version_id, run_id)`. Reuses the consistent stored fluid QC
capture and maps exactly 6 existing presence requirements and 26 numeric rules
to a distinct v1 scope. Existing finite/sign bounds are unchanged. Proposed
mandatory severity is non-configurable; no trend or plausibility warning is
promoted. The rule catalog specifies both stored unit systems.

| Source situation | Preview outcome |
| --- | --- |
| Required table absent | Mandatory presence failure; numeric checks not evaluated |
| Empty alternate/inactive table with known phase/switch | Numeric N/A with presence proof |
| Empty phase/switch-unknown table | Numeric not evaluated, blocked |
| Empty RSVD/PBVD | N/A for stored-cell validity only, not for depth/initialization consistency |
| Nonempty table | Validate every cell against existing numeric rule even if alternate |

The preview includes a typed policy snapshot and canonical evidence bytes
with exact source fingerprint, selected source metadata, table rows and raw
outcome instances. Observation evidence references resolve to JSON Pointer
indices within those bytes; numeric N/A from phase/switch binds the presence
record too. The digest binds the exact evidence bytes, while the dependency
digest binds a deliberately restricted manifest (no external dependency
evaluated). The latter must never be used as full model or case dependency
proof. Caller transactions remain open; freshness must be rechecked before
any future authoritative publication. No DB or file write, CLI change, new
approval, triggered QC, or eligibility activation. The preview subset may pass
while the actual model fails other QC; `engineering_eligibility` stays
`not_evaluated`.

## Verification
`python -m pytest -o addopts='' -q tests/test_fluid_policy_preview.py tests/test_fluid_qc_dataset.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_fluid_presence.py tests/test_fluid_numeric.py tests/test_fluid_qc_contract.py tests/test_review_readiness.py`
— **222 passed**, one unrelated anyio pytest deprecation warning. Full CI,
real Flow execution, and engineering UAT not run locally.

## Next
Review proposed classifications with engineer. Map curve/regional and depth
checks, explicit materiality and individual warning instances, then the lab
and external dependencies. Persist and independently verify actual source
artifact + current dependency and publication digests in a Core transaction.
No full-fluid approval until the complete mandatory rule coverage and
authorized acceptance path are proven.

Docs: Developer Guide (policy integration), Engineering Methods and References
(existing constraints and exclusions), Test Cases (scoped mapping evidence)
blocked pending author authorization/review of protected originals.
