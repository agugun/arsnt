# Handover — Issue #568 (M0A / #446)

- Client: ChatGPT
- Branch: `feat/568-fluid-lab-policy-preview`
- Base: `353c2eae6f21edabfeb392c94e4154b536f176cc (after #562 merged)`
- Scope: lab-vs-EOS diagnostic evidence preview, independent of #562, #565, #567.

## Implementation

`arsnt/fluid/lab_policy_preview.py` uses the existing read-only workspace
fluid QC transport (#467), retaining one coherent capture of table and
registry metadata, exact verified bytes selected by the linked report,
and original descriptive projection (#463). No new artifact lookup or
second read in the preview, no inference from arbitrary supplied JSON.

| Existing captured series | Basis/unit |
| --- | --- |
| CCE relative volume | V/Vsat |
| DL Bo | Residual-oil rm3/sm3 |
| DL Rs | Residual-oil sm3/sm3, ideal-gas standard conditions |
| DL oil density | kg/m3 |
| Oil viscosity | cP |

Use existing unique rounding to three decimals of absolute bar,
DL lab-pressure-step EOS series only, exact source pointers, matched and
excluded observations and descriptive AARE/RMSE/error statistics.
Zero lab Rs retains absolute residual but no undefined relative value.
No interpolation, dense DL fallback, other sample compatibility,
deck-table equivalence, new residual calculation or fitting threshold.

The five scoped records are advisory diagnostics with proposed policy
applicability unknown and result `not_evaluated`. A complete absolute
pairing, even zero error, does not establish engineering fit or
relative coverage. A partial series, no matches, missing model/lab series,
absent/refused registry selection retain precise source states and reasons.
No N/A inferred from absence; no material warning acknowledgment or
pass/fail criterion invented. Although the generic evaluator does not
block on advisory unavailable records, **never use this diagnostic
scope's aggregation as fluid engineering eligibility**.

The returned canonical evidence bytes retain typed stored source tables,
stored source fingerprint, original transport's full matched projection,
registry IDs and registered/verified payload digest. Raw artifact bytes
remain at the existing registry source; they are not copied into the
preview or published as authoritative. Evidence refs point to the exact
series within the projected bytes; nested source pointers refer to the
registered raw artifact. The restricted dependency manifest binds the
selected report/payload registration, trust and source state as well as
payload digest; a different selected payload alone changes run identity
even if stored tables are identical. No claim of freshness, original
workbook provenance, current accepted case/dependency identity,
authenticated decision or full production policy.

No write, schema/CLI/Studio change, new gate, automatic publishing or
approval activation. Existing tuning checks continue unchanged and
public full-fluid eligibility is `not_evaluated`.

## Verification
`python -m pytest -o addopts='' -q tests/test_fluid_lab_policy_preview.py tests/test_fluid_lab_match.py tests/test_fluid_qc_contract.py tests/test_fluid_qc_dataset.py tests/test_fluid_curve_policy_preview.py tests/test_fluid_region_depth_policy_preview.py tests/test_fluid_policy_preview.py tests/test_fluid_curves.py tests/test_fluid_depth.py tests/test_fluid_plausibility.py tests/test_fluid_presence.py tests/test_fluid_numeric.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_review_readiness.py`
— **361 passed**, one unrelated anyio pytest deprecation warning.
Installed existing Plotly test dependency locally; full CI, real EOS/Flow
run, field lab validation and engineering UAT not run locally.

## Next
Consolidate independent preview scopes into a reviewed versioned catalog
and explicit completeness inventory, decide approved lab applicability
and fit criteria, preserve experiment diagnostics, verify source
artifacts and real dependencies transactionally, and authenticate
individual/batch acceptance before activating engineering readiness.
Developer Guide (diagnostic boundary and lab dependency identity),
Engineering Methods and References (existing experiment bases and
coverage), Test Cases (registry and source fixtures): blocked pending
authorization/review of protected originals; no edits to masters.
