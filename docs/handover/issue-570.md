# Issue #570 — Consolidated fluid review inventory

## Scope and contract

- Base: main `353c2eae6f21edabfeb392c94e4154b536f176cc` (#562).
- Internal function `arsnt.validators.fluid_review_inventory.build_review_inventory` accepts one expected fluid revision ID, source fingerprint, review ID and tuple of captured draft previews.
- Fixed ordering of six version-1 scope contracts. Unprovided scopes are missing, never N/A. A recorded scope means completed run/rule records, not successful QC. Incomplete records retain reasons, including missing rules and unfinished runs.
- Verifies subject, review and revision identity, canonical evidence bytes, digest, schema, dependency manifest, policy association and resolvable JSON Pointer evidence anchors. The inventory retains exact rule specification, assessment, evidence references and run/catalog/profile/dependency identities, with a deterministic digest.
- No aggregate eligibility flag, acknowledgment input, persistence, CLI/Studio contract, schema change or legacy approval gate. Engineering acceptance is always not evaluated.
- Checks associations of supplied records only: do not prove source authenticity, actual freshness, semantic agreement of individual observations with referenced values, production catalog completeness, or external dependencies. A future trusted producer/approved policy and authenticated decision transaction are required.

## Test evidence

Executed locally:

```sh
python -m pytest -o addopts='' -q tests/test_fluid_review_inventory.py tests/test_fluid_policy_preview.py tests/test_fluid_curve_policy_preview.py tests/test_fluid_region_depth_policy_preview.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_fluid_qc_dataset.py tests/test_review_readiness.py
```

129 passed; one dependency deprecation warning (anyio pytest plugin). Full CI and field-model accuracy not established. Actual merged presence/numeric, curve and region/depth captures tested together; PVTG, plausibility and lab scope fixtures are synthetic contract checks until #565/#567/#569 merge. Integration of those actual captures remains outstanding.

## Documentation impact

| Guide / section | Change / evidence | Review state |
| --- | --- | --- |
| Developer Guide / internal QA/QC policy and acceptance boundaries | Explain expected scope registry, association checks, missing/incomplete/recorded states, immutable inventory and non-authority. Source: fluid_review_inventory.py. | planned; original edit blocked pending owner authorization |
| Test Cases / fluid QA/QC policy previews | Document deterministic aggregation, exact warning identity and negative association tests; 129 local tests passed. | planned; original edit blocked pending owner authorization |
| User Guide / fluid review workflow | No user-visible change; revisit once Studio integration is implemented. | not affected |
| Engineering Methods and References | No new engineering criteria or tolerances. | not affected |
| Troubleshooting | No new public command or workflow. | not affected |

No original Google Docs modified. No engineering approval or release authorization implied.
