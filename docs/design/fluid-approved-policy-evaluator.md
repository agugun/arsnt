# Approved fluid policy artifact and pure evaluator (#667)

Parent #446 / #439; follows [#650](fluid-production-policy-release-criteria.md)
(owner decisions P1–P4 recorded on #650 against Core main `5742691`), `#657`,
and `#658`. Implements Step 2 of #650 Section 5.

## 1. Core-pinned approved policy artifact

[`arsnt/fluid/approved_policy.py`](../../arsnt/fluid/approved_policy.py) pins
`APPROVED_FLUID_POLICY_V1` in Core:

- **Policy ID / Version:** `fluid.direct_import_blackoil.approved` / `v1`
- **Schema:** `arsnt.fluid.approved_policy.v1`
- **Pinned canonical SHA-256:** `50ab20ede72cf2b281020881e86f1856075567701ef2c0f70c823336de71ae8a`
- **Owner decision reference:** `#650 P1-P4 (recorded 2026-12-29 on Core main 5742691)`
- **Rule baseline (P2):** Exact 73 base rule definitions matching
  [`fluid-policy-rule-inventory.md`](fluid-policy-rule-inventory.md)
  (59 mandatory, 9 material, 5 advisory), including exact versions and approved
  deterministic `na_reasons`.
- **Direct-import black-oil route profile (P1):** `origin="imported"`,
  `METRIC`/`FIELD`, `black_oil`, `OIL` + `GAS` (`WATER` optional),
  `DISGAS=1`, `VAPOIL=0`, `PVTO`/`PVDG`/`DENSITY` (+ `PVTW` iff `WATER`),
  `PVDO`/`PVTG` forbidden, immutable parser-consumed source capture required.
- **Recorded D4 lab dispositions (P3):** `psat=mandatory`;
  `bo`, `rs`, `gor`, `bo_fb`, `mu_o` = `material`; `lab_route_enabled=False`
  (lab-generated route remains blocked/inactive until raw lab provenance closes).

`get_approved_policy(policy_id, version, expected_sha256=...)` refuses any
draft/preview policy ID, unknown version, or digest mismatch. A caller-forged
`ApprovedFluidPolicy` is rejected by canonical SHA-256 verification before
evaluation begins.

## 2. Pure deterministic evaluator

`evaluate_approved_fluid_policy(policy, route, expected_instances, observations, acknowledgments)`
is a pure, side-effect-free function that enforces:

- **Exact policy identity:** verifies `policy.sha256 == APPROVED_POLICY_V1_SHA256`.
- **Route eligibility (P1):** refuses non-imported routes, unsupported units or
  phase flags, populated forbidden/undeclared tables, missing required tables,
  or missing immutable source capture.
- **Exact instance population:** compares `(scope, base_rule_id, instance_id)`
  sets rather than counts; fails closed on missing, extra, duplicate, unknown,
  or rule-version-mismatched instances, and on missing/invalid evidence digests.
- **Mandatory rules:** applicable mandatory rules must pass; failures and
  `not_evaluated` / `unknown` applicability block with no waiver.
- **Material rules:** applicable material failures require an exact matching
  `MaterialWarningAck` (`(scope, base_rule_id, instance_id)`, exact
  `finding_sha256`, `acknowledged=True`, nonblank `justification`).
  `not_evaluated` and `unknown` applicability are coverage blockers, not
  acknowledgment candidates. Unused, duplicate, or mandatory-waiving
  acknowledgments are rejected.
- **Advisory rules:** descriptive only; never block and never waive failures.
- **Deterministic N/A:** allowed only when `na_reason` is in the rule's
  approved `na_reasons` and `result == "not_evaluated"`.

## 3. Non-activation guarantee

`PolicyEvaluationResult` pins `acceptance_enabled = False` and
`engineering_acceptance = "not_evaluated"`. Pure policy satisfaction alone
never authorizes engineering acceptance; Stage C trusted engineer authority
and separate owner activation approval remain required.

## 4. Documentation impact

- **Developer Guide:** Approved policy artifact, canonical digest pinning, and
  pure evaluator contract — planned.
- **Test Cases:** Approved policy regression and tampering fixtures — planned.
- **User Guide, Troubleshooting, Engineering Methods and References, Protected Command Reference:** Not affected.
- No Google Drive working masters were edited.
