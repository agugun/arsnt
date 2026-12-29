# M0A bypass audit and Stage C fencing checklist (#673)

Parent #446 / #439; follows [#650](fluid-production-policy-release-criteria.md),
[#651](trusted-engineer-authorization.md), `#655`, `#660`, `#663`, `#665`, and `#667`.
Source baseline: Core `main` `a85fb7c`.

Automated regression verification:
[`tests/test_m0a_bypass_audit.py`](../../tests/test_m0a_bypass_audit.py).

## 1. Current isolation status at `a85fb7c`

- **Approved policy artifact & locked preflight binding (`arsnt/fluid/approved_policy.py`, `arsnt/fluid/approved_policy_preflight.py`):**
  `approved_policy.py` is stdlib-only with a Core-pinned canonical SHA-256 and
  is imported only by `approved_policy_preflight.py` (`#670`), which is bound
  only inside internal `acceptance_preflight.py` (zero CLI, MCP, workbench,
  Study, Remaster, or transport callers). Both `PolicyEvaluationResult` and
  `PolicyBoundPreflight` pin `acceptance_enabled=False` and
  `engineering_acceptance="not_evaluated"` (`init=False`). Draft preview scopes
  cannot pass `get_approved_policy`.
- **Canonical decision request prototype (`arsnt/core/decision_request_prototype.py`):**
  Stdlib-only, zero production imports, rejects actor/credential/token/proof keys.
- **Atomic decision persistence prototype (`tests/test_decision_persistence_prototype.py`):**
  Test-only module under `tests/`, never imported under `arsnt/`, refuses writes
  to real Core workspace databases.
- **Draft preflight, transports, and study readiness:**
  `FluidAcceptancePreflight`, `preflight_transport`, `review_receipt_transport`,
  `models.review_readiness`, and `readiness.study_readiness` all retain
  `acceptance_enabled=False` and `engineering_acceptance="not_evaluated"` even
  after legacy `approve` or `[study] auto_approve = true`.
- **MCP profiles (`arsnt/servers/data_server.py`):**
  Non-`reviewer` profiles (`fluid`, `geo`, `res`, `well`, `import`, `deck`,
  `run`, `data`, `view`, `hm`) do not expose `approve`, `reject`,
  `accept_init_view`, `reject_init_view`, `decide_proposal`, or
  `decide_geo_proposal`.

## 2. Stage C fencing checklist (required before production activation)

| Legacy surface | Pinned source | Required Stage C fence |
| --- | --- | --- |
| MCP `reviewer` profile | `arsnt/servers/data_server.py:862-899, 914-934` | Legacy provenance only; must never mint or elevate trusted production eligibility. |
| `[study] auto_approve = true` | `arsnt/servers/data_server.py:168-180`, `arsnt/core/config.py:48` | Never eligible for trusted production acceptance or material-warning waiver. |
| CLI `arsnt review approve` | `arsnt/cli.py:1175-1239` | Terminal prompt / `ARSNT_REVIEWER` env var is not independent transaction proof (`#651` Section 2). |
| Workbench HTTP app | `arsnt/geo/review_app.py:120-130` | Local session token + TTY check is same-user guardrail only, not independent engineer authority. |
| Remaster | `arsnt/remaster.py:120` | Isolated temp `auto_approve=True` workspace; must never promote auto-approved rows into trusted production decisions. |
| M3 init acceptance & forecast carry-over | `arsnt/servers/data_server.py:880-893`, `arsnt/forecast/scenarios.py:383`, `arsnt/deck/build.py:150` | Distinct proof domain; never reuse component proofs or infer trusted eligibility from legacy approvals. |

## 3. Documentation impact

- **Test Cases:** Bypass-audit and non-elevation regression coverage — planned.
- **Developer Guide:** Stage C bypass fencing checklist — planned.
- **User Guide, Troubleshooting, Engineering Methods and References, Protected Command Reference:** Not affected.
- No Google Drive working masters were edited.
