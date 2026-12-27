# Handover — Issue #566 (M0A / #446)

- Client: ChatGPT
- Branch: `feat/566-fluid-plausibility-policy`
- Base: `e1ec0ef3e47b20b216a5b8ca1d4af71213437ae1`
- Scope: proposed stored fluid plausibility warning mapping, no activation;
  independent of #562 and #565.

## Implementation

`arsnt/validators/fluid_plausibility_policy_preview.py` maps the five
existing screening rules from the coherent stored fluid QC dataset.
They remain indicative ranges, not universal physical limits.

| Property | METRIC | FIELD |
| --- | --- | --- |
| Bw | 0.9–1.2 rm3/sm3 | 0.9–1.2 rb/stb |
| Water viscosity | 0.1–2.0 cP | 0.1–2.0 cP |
| Oil density | 600–1100 kg/m3 | 37–69 lb/ft3 |
| Water density | 950–1250 kg/m3 | 59–78 lb/ft3 |
| Gas density | 0.5–5 kg/m3 | 0.03–0.31 lb/ft3 |

The existing comparisons are inclusive, FIELD bounds are the existing
rounded numbers, not a conversion of METRIC bounds. No new thresholds,
changes to numerical validity, or changes to legacy warning behavior.
Proposed material severity only (non-configurable within this preview);
engineering approval of the classifications is required. A material
warning requires an exact finding SHA-256 and nonblank justification
in the existing generic evaluator; no authenticated/persisted decision
is created here.

Expand per source rule/property and exact typed row reference digest,
not merely PVTNUM: even distinct malformed region keys cannot collapse
to one observation. Independently enumerate expected rows/rules,
refusing omission, duplication, stale version, and mismatched source
bounds/units. Preserve observed value, violation direction, inclusive
limits, source row ref, source fingerprint and canonical evidence bytes.
Changed stored content invalidates old acknowledgment identity.
Instance-set changes change the preview catalog/profile. Separate
warning identities do not require separate future UI dialogs.

Empty PVTW is N/A for this screening scope only when phase absence is
proved by the presence outcome. Empty required/unknown and invalid
populated rows remain explicitly not evaluated. All stored density
properties are checked, regardless of phase, as before. Material
unavailable is visible but nonblocking in the generic evaluator; it
does not mean pass or replace mandatory presence/numeric/region
checks. The preview has no complete fluid eligibility claim.

No DB or file writes, publication, authenticated actor, migration,
CLI, Studio, legacy approval or public readiness change. Restricted
dependency manifest does not verify external dependencies. Existing
public fluid eligibility remains `not_evaluated`.

## Verification
`python -m pytest -o addopts='' -q tests/test_fluid_plausibility_policy_preview.py tests/test_fluid_plausibility.py tests/test_fluid_curve_policy_preview.py tests/test_fluid_policy_preview.py tests/test_fluid_depth.py tests/test_fluid_curves.py tests/test_fluid_qc_dataset.py tests/test_fluid_qc_contract.py tests/test_fluid_presence.py tests/test_fluid_numeric.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_review_readiness.py`
— **318 passed**, one unrelated anyio pytest deprecation warning.
Full CI, real Flow execution and engineering UAT not run locally.

## Next
Map lab evidence with explicitly unavailable or unapproved fitting
criteria; review engineering materiality and diagnostic/advisory
classification; bind verified source artifacts, current actual
dependencies and authenticated per-finding acknowledgment in the
authoritative transaction. Preserve existing gates until ready.

Docs: Developer Guide (exact warning identities), Engineering Methods
and References (existing indicative ranges), Test Cases (scoped warning
fixtures) blocked pending authorization/review of protected originals.
No edits to masters.
