# Prototype offline canonical engineer decision request contract (#655)

Parent #446 / #439; follows design [#651](trusted-engineer-authorization.md)
(PR #653). **Stage B prototype only — non-authorizing.**

This document specifies the offline, standard-library-only canonical UTF-8 JSON
request format implemented in
[`arsnt/core/decision_request_prototype.py`](../../arsnt/core/decision_request_prototype.py)
and verified by
[`tests/test_decision_request_prototype.py`](../../tests/test_decision_request_prototype.py)
and
[`tests/fixtures/prototype-decision-request-vectors-v1.json`](../../tests/fixtures/prototype-decision-request-vectors-v1.json).

## 1. Prototype boundary and non-goals

- **No authority or eligibility result:** Parsing or hashing a request validates
  structure, typing, canonical encoding, and internal cross-references only.
  It never produces an authorization, approval, or eligibility verdict.
- **No actor or credential data:** Actor, reviewer, principal, credential,
  bearer token, signature, and proof keys are explicitly rejected as unknown
  fields.
- **No production integration:** `decision_request_prototype.py` uses Python
  standard-library modules only and is not imported by any production module,
  CLI command, MCP route, database migration, or service.
- **Existing locks preserved:** `FluidAcceptancePreflight.acceptance_enabled`
  remains `False`, `engineering_acceptance` remains `"not_evaluated"`, and all
  draft blockers (`approved_policy_unavailable`,
  `complete_engineering_coverage_unverified`, `human_authorization_required`)
  remain unchanged.

## 2. Prototype canonical format

- **Domain:** `arsnt.prototype.engineer_decision_request.v0` (prototype-only,
  distinct from any future production component decision, initialization,
  adoption, execution, or generic signing domain).
- **Schema version:** `1` (exact integer).
- **Encoding:** UTF-8 JSON without BOM, sorted object keys at every level,
  compact separators (`","`, `":"`), `ensure_ascii=False` (literal NFC UTF-8
  characters rather than `\uXXXX` escapes), and `allow_nan=False`.
- **Digest:** `decision_request_digest(request)` returns the lowercase hex
  SHA-256 of the exact canonical UTF-8 JSON bytes. A digest identifies canonical
  request bytes and domain only; it is never a credential or approval token.

### Object schema

| Level | Required exact keys | Ordering / uniqueness invariants |
| --- | --- | --- |
| Top-level (`PrototypeDecisionRequest`) | `comment`, `context`, `domain`, `purpose`, `schema_version`, `selections` | `purpose` in `{"accept", "reject"}`; `selections` non-empty, strictly sorted unique by `(component_kind, model_id, version_id)`. Unique `(component_kind, model_id)`, `review_id`, `receipt_file_id`, and `report_file_id` across selections. |
| `context` (`DecisionContext`) | `audience`, `authority_registry_epoch`, `expires_at`, `issued_at`, `issuer`, `request_id`, `workspace_id` | Opaque ASCII IDs; UTC ISO-8601 `YYYY-MM-DDTHH:MM:SSZ`; `expires_at > issued_at` within prototype serialization TTL bound; positive integer epoch. |
| `selections[]` (`DecisionSelection`) | `component_kind`, `dependency_manifest_sha256`, `inventory_sha256`, `model_id`, `receipt_file_id`, `receipt_file_sha256`, `report_file_id`, `report_sha256`, `review_id`, `revision_sha256`, `scopes`, `submission_id`, `submitted_at`, `version_id`, `warning_acknowledgments` | `component_kind` in `{"fluid", "geo", "res", "well"}`; exact positive integer `version_id` (no mutable `"latest"`); `scopes` non-empty, strictly sorted unique by `scope`; `warning_acknowledgments` strictly sorted unique by `(scope, rule_id, rule_version, finding_sha256)`. |
| `scopes[]` (`ScopeEvaluationBinding`) | `evaluation_run_sha256`, `policy_catalog_id`, `policy_catalog_sha256`, `policy_catalog_version`, `policy_profile_id`, `policy_profile_sha256`, `policy_profile_version`, `scope`, `snapshot_sha256` | Unique `scope` per selection. |
| `warning_acknowledgments[]` (`WarningAcknowledgment`) | `acknowledged`, `evaluation_run_sha256`, `evidence`, `finding_sha256`, `justification`, `rule_id`, `rule_version`, `scope`, `snapshot_sha256` | `acknowledged` must be `true`; `scope`, `evaluation_run_sha256`, and `snapshot_sha256` must match the selection's bound `ScopeEvaluationBinding`; `finding_sha256` unique per selection; `evidence` non-empty, strictly sorted unique by `(evidence_id, kind, sha256)` with consistent `(kind, sha256)` per `evidence_id`. |
| `evidence[]` (`EvidenceReference`) | `evidence_id`, `kind`, `sha256` | Unique `evidence_id` per warning; no conflicting `(kind, sha256)` for the same `evidence_id` within or across selections. |

### Reject vs accept semantics

- **`accept`:** `comment` is optional (`null` or nonblank NFC UTF-8 text);
  `warning_acknowledgments` may contain bound material-warning acknowledgments
  with `acknowledged: true` and nonblank NFC UTF-8 `justification`.
- **`reject`:** `comment` is required (nonblank NFC UTF-8 text);
  `warning_acknowledgments` must be empty (`[]`).

## 3. Strict validation and prototype serialization bounds

The following bounds apply strictly to prototype serialization and parser
resource protection; they are **not** proposed production expiry, retention, or
policy decisions:

- `MAX_REQUEST_BYTES = 262_144` (256 KiB raw UTF-8 bytes)
- `MAX_JSON_DEPTH = 16`
- `MAX_SELECTIONS = 64`, `MAX_SCOPES_PER_SELECTION = 32`,
  `MAX_WARNINGS_PER_SELECTION = 128`, `MAX_EVIDENCE_PER_WARNING = 64`
- `MAX_OPAQUE_ID_LEN = 128` (ASCII `[A-Za-z0-9][A-Za-z0-9._:/-]*`, no `..`)
- `MAX_COMMENT_LEN = 4096` (nonblank, trimmed, Unicode NFC, no surrogates, no
  C0/C1 control characters other than `\n`, no bidi/invisible format characters
  or line/paragraph separators)
- `MAX_INT_VALUE = 2^53 - 1` (exact integers only; booleans, floats, `NaN`,
  `Infinity`, and >17-digit literals are refused)
- `MAX_PROTOTYPE_TTL_SECONDS = 86_400` (serialization framing bound only)

`parse_canonical_decision_request(raw: bytes)` fails closed on non-bytes input,
oversized payloads, UTF-8 BOM or invalid UTF-8, duplicate JSON keys, missing or
unknown keys, non-canonical key order or whitespace, unnecessary Unicode
escapes, unsorted arrays, and any internal cross-binding mismatch.

## 4. Synthetic cross-version test vectors

[`tests/fixtures/prototype-decision-request-vectors-v1.json`](../../tests/fixtures/prototype-decision-request-vectors-v1.json)
pins three synthetic, non-authorizing vectors:

| Vector ID | Purpose | Selections | Warnings | Pinned canonical SHA-256 |
| --- | --- | ---: | ---: | --- |
| `accept_single_fluid_with_warning` | `accept` | 1 | 1 (NFC Unicode text) | `3ed1e151281990b255768b8bada032c2d57628c3e0a58b9872bdb2d464a52c50` |
| `accept_consolidated_multi_component` | `accept` | 2 (`fluid`, `geo`) | 1 (2 evidence refs) | `91ccf05d17eb99d0f68cf2da043995c34c40b73f06a3acdbe418e0e90b0b59f4` |
| `reject_single_fluid` | `reject` | 1 | 0 | `da5162ed7f21dd813294e7c138edd89084930d2fb9a0e6467fc3792c2c8c6864` |

## 5. Deferred security, evidence, eligibility, and provider review

This prototype intentionally does **not** implement or decide:

1. **Warning completeness and policy evaluation:** The parser checks internal
   scope/run/snapshot consistency only; it cannot verify that all applicable
   mandatory checks passed or that all currently applicable material warnings
   are acknowledged.
2. **Evidence and source authenticity:** Digests in the request do not prove
   immutable parser-consumed source capture, renderer/solver verification, or
   currentness against the workspace database.
3. **Engineer identity, role, and freshness:** No enrollment store, principal
   lookup, role check, trusted clock, challenge issuance, or replay store
   exists here.
4. **Cryptographic scheme and provider selection:** No signature format,
   attestation profile, hardware/OS transaction-confirmation provider, or
   deployment isolation topology is selected or approved by this prototype.
5. **Production activation:** Enabling production acceptance requires separate
   owner decisions across policy (#650), authority deployment (#651), source
   integrity, solver/renderer validation, and Stages C–D verification.

## 6. Documentation impact

- **Developer Guide:** Protocol and trust boundary — planned after
  implementation and provider review.
- **Test Cases:** Prototype canonical vectors and parser-negative coverage —
  planned.
- **User Guide, Troubleshooting, Engineering Methods and References:** Not
  affected (no user surface or engineering method changes).
- **Protected Command Reference:** Not affected.
- No Google Drive working master documents were edited by this issue.
