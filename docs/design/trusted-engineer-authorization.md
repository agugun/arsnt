# Trusted engineer authorization for exact decisions — design proposal (#651)

Parent #446 / #439; companion Studio agugun/arsnt-studio#110; dependency
[engineering policy proposal](fluid-production-policy-review.md). Source
baseline: Core main `9e326cc73b59f601d8dd3389771bdcd881e7f25e` (merged #648).
**Review pending; design only.** The owner authorized preparing this design,
not deploying an authority provider, replacing the current topology, migrating
legacy decisions, enabling production eligibility, or granting a new permission.
This note is not a new architecture decision or release gate.

## 1. Current boundary and required guarantee

#446's owner-approved hybrid workflow requires explicit engineer decisions,
equivalent individual/consolidated acceptance, no AI acceptance, mandatory QC
failure or missing mandatory evidence blocking, and exact material-warning
acknowledgments with nonblank engineering justification. Component acceptance
does not adopt the case baseline. Initialization acceptance is separately bound
to the assembled case and view; execution of an unchanged accepted initialized
case does not require another engineering approval.

| Existing source at pinned main | What it proves, and what it does not |
| --- | --- |
| `arsnt/fluid/acceptance_preflight.py`: `read_preflight`, `ReviewedDecisionTarget`, `_locked_decision_preflight` | Exact review ID, inventory, receipt/report file IDs and digests, submission timestamp; current capture and legacy guard within one SQLite writer transaction. All draft outputs remain `acceptance_enabled=False`, `engineering_acceptance=not_evaluated`. The target is not a credential. The lock does not protect external files. |
| `arsnt/fluid/warning_intents.py`: `WarningIntent`, `WarningIntentBatch`, `bind_warning_intents` | Exact material-warning association and nonblank text; `confirmed=True` and its digest are caller-supplied intent, not an authenticated acknowledgment. Historical association alone is not freshness. |
| `arsnt/core/models.py`: `_check_review_guard`, `review_readiness`, `decide` | Existing state/report/legacy guard and transactional approval with a recorded reviewer string; history distinguishes legacy auto from recorded reviewer. This is not versioned production qualification or identity proof. |
| `arsnt/servers/data_server.py`: `DataService._reviewer`, `approve`, `reject`, `submit_for_review`; `arsnt/cli.py`: `cmd_review`, `_init_review`, review workbench launch | Reviewer profile, `ARSNT_REVIEWER` / legacy environment or OS username, terminal confirmation, workbench session token, and configured auto-approval are existing operational guardrails, not independent engineer authorization. |
| `arsnt/core/db.py`: `transaction`, `atomic`, approval and initialization records | Writer serialization and append-only schema constraints protect cooperating application paths, not a process that can replace or directly alter the DB, WAL, files, executable, or trust configuration. |

The future claim is narrow: within an approved deployment trust boundary,
Core verifies an enrolled engineer's intentional, action-specific proof
against the exact decision they were shown, and records it only if deterministic
policy, dependencies and transaction checks also succeed. Neither proof of
human interaction alone nor a valid QC receipt alone establishes engineering
acceptance. Do not claim proof of professional competence, correctness of the
model, non-repudiation against a compromised host, or field-model validation.

## 2. Threat model and trust boundary

Treat Studio's ordinary caller, modeler/AI tools, shell/CLI, user-controlled
environment, arbitrary review text, paths, copied workspaces and presented
draft JSON as untrusted for authorization. AI may prepare requests or suggest
a justification, but cannot approve or attest engineer review. An arbitrary
same-account process can potentially emulate terminal input, call an ordinary
review endpoint, set an actor string, read user-accessible tokens, or directly
write user-accessible SQLite/artifact files. A TTY, yes/no flag, local session
cookie, local username, process name, machine ID, or software key readable or
usable without human control by that account does not distinguish engineer
intent from agent intent. A credential that only proves login or unlock is
not sufficient to bind an exact transaction.

Required positive assumptions, to be independently verified on each supported
deployment:

- Trusted review and confirmation surface, presenting the exact Core-sourced
  review and staged action. Untrusted callers cannot impersonate, alter,
  script the trusted confirmation or replay its approval as another action.
- Trusted credential/enrollment store and protected verification configuration;
  an enrolled engineer must perform independent user verification for this
  specific transaction in a way unavailable to ordinary automated clients.
  Merely having an enrolled credential or unlocked desktop session is not
  authorization. Signatures under an exportable key or agent-accessible
  signing interface alone are insufficient.
- Core remains sole authoritative writer; decision state, trust roots, ACLs,
  pending challenges and audit ledger (including SQLite/WAL, containing
  directory, executable and protected file-store inputs) are protected from
  untrusted caller writes or replacement. Draft ingress is untrusted until
  checked and admitted by Core. Authoritative artifact bytes must be verified
  and held immutable through the writer's decision, not just rehashed before.
- Protected verifier clock/expiry and replay state, and controlled recovery
  prevent restoring consumed proofs or removed credentials by DB rollback.
  Only an independently authorized restore may re-establish trust; historical
  copied/rolled-back state alone must not confer eligibility. If these
  properties cannot be established, refuse production decisions.

Host administrators controlling the trusted environment, OS compromise,
malicious/coerced engineer, provider compromise or replacement of the whole
trusted boundary are outside this proposed guarantee. Deployment must state
this and preserve auditable recovery; do not promise protection from unlimited
host write access.

| Deployment option for owner review | Assessment |
| --- | --- |
| Existing same-account desktop/CLI as-is | **Unsupported for trusted production decisions.** Keep draft review, existing legacy provenance and diagnostics; no elevation based on UI/prompt/flag. |
| Existing local topology with OS-enforced isolation and an independently protected transaction-confirmation provider | Preferred investigation: can the existing Core authority and existing Studio contract survive with protected Core-owned storage, controlled identity enrollment, an untrusted modeler context, and a trusted review surface? OS login or generic credential prompt alone is not enough. Requires demonstrated isolation of both decision and dependency state, not merely use of a key store. No provider or platform is selected here. |
| Separate protected Core writer/broker (local or managed) | Alternative only if local topology cannot satisfy those requirements. Broker would authenticate exact decisions, not replace Core or become an independent state machine or DB writer. #446 explicitly says no new service; a proposal changing topology or introducing a service requires separate owner amendment, security design, API compatibility and deployment plan before implementation. No such change is approved here. |

Until a supported boundary and direct-write/access model are demonstrated,
all current configurations remain ineligible for trusted acceptance. The
current production lock must not be removed merely because a signed request
format, mock provider, or review dialog works.

## 3. Proposed protocol: one explicit engineer action

This is a semantic contract for future review, not an endpoint name or an
implemented wire format. Reuse current Core ownership, evidence registry and
versioned contract; preserve CLI interoperability. A request is not itself
a capability. Recommended flow:

1. Core reads exact current target(s), validates the selected revision identities
   and policy readiness, and reports blockers with the existing evidence. A
   modeler can prepare draft intents, never assign a trusted actor. Mandatory
   failures and incomplete/untrusted coverage block issuance of an *accept*
   challenge. Reject is a separate decision purpose and requires an exact
   rejection comment; it does not grant eligibility.
2. The engineer sees engineering plots, relevant standard QC and findings in the
   normal component workspace (no mandatory separate review-queue visit).
   For each applicable material warning, the engineer explicitly acknowledges
   the exact finding and provides/edits the nonblank reason. Advisory results
   remain visible. The trusted surface independently obtains the canonical
   Core review summary and selected target/action; it cannot rely on a label
   or digest supplied by the untrusted caller. It shows the model and revision,
   action, exact warning summary/justifications and any changed dependencies.
   Full exact evidence is accessible; ambiguous identity or inability to
   present required evidence aborts rather than asking for blind confirmation.
   Escape untrusted text and bound sizes; it cannot become authorization UI.
3. Core issues a short-lived, unpredictable, one-use challenge bound to the
   exact canonical request digest and trusted context. On the engineer's
   explicit final approval or rejection, the independent trusted surface
   uses the approved provider for transaction-specific proof. It must ensure
   what the engineer confirms is exactly what is bound in the issued
   challenge. No automated confirmation, generic sign-in, standing session,
   cached approval, CI key or API-token fallback. No implicit confirmation
   from entering a justification or browsing a plot.
4. Core verifies the trusted proof and its active identity/role/purpose in
   the protected writer, and independently revalidates the target, policy,
   full warning set and dependencies under the same transaction as consumption
   and persistence. If anything changed, refresh and obtain a new decision
   for that exact target; never patch the authorized payload. Return recorded
   decision identities after commit, not a preview success. No partial
   acceptance for consolidated requests.
5. Studio surfaces one success or actionable failure and updates the
   workspace's read-only readiness. Engineer explicitly adopts the new
   baseline only when desired. Cancellation, expiry, unsupported trust or
   conflict has no approval side effect. A terminal/no-AI workflow must offer
   the same trusted path on a supported deployment; headless modeler or batch
   pipeline may prepare QC but cannot approve. If no trusted surface/provider
   is available, explain how to review on a supported deployment, not how to
   bypass the gate.

### Exact approval envelope (conceptual fields)

Define a strict versioned, domain-separated canonical representation in a
future implementation. Pin algorithms/provider profiles per protocol version
(no caller-selected algorithms); use bounded typed fields, strict validation,
canonical byte/Unicode rules, rejection of unknown fields/duplicate keys,
explicit length/framing and deterministic ordering of selections and findings.
Digests identify bytes and domains; they are not credentials. Never sign a
client-asserted digest without verifying the trusted display/input binding.
No passwords, reusable private keys or private bearer tokens in decisions,
logs or public artifacts.

| Field group | Required binding |
| --- | --- |
| Protocol and request | Schema/version, domain (e.g. component-decision v1, distinct from initialization, adoption, execution and generic signing), decision purpose (accept or reject), protected deployment/audience and workspace identity, random challenge/request ID, issuer, issuance and expiry, authority-registry epoch. Workspace identity must come from protected enrollment, not mutable path or copied user config. |
| Selection | Unique sorted set of component kind, model and exact revision IDs, revision digest, reviewed QC submission identity, report file ID/digest, review ID, receipt file ID/digest, inventory digest, applicable policy catalog/profile hashes and versions, exact applicable scope/evaluation and complete dependency manifest digest. For fluid, reuse the exact target fields in `ReviewedDecisionTarget` and the bound inventory/dependency identities rather than a new fluid state machine. No mutable “latest” selector. |
| Decision details | Exact decision text/comment where used; for accept, complete sorted per-target acknowledgment set of scope, rule ID/version, finding SHA-256, run/snapshot/evidence identities, exact nonblank justification and explicit acknowledgment. Require equality to currently applicable material failures, not just a supplied subset. No caller-authorized severity changes. For reject, nonblank reason, no acceptance acknowledgment or adoption. |
| Proof | Provider proof of transaction-specific human verification and request binding, enrolled opaque principal and credential identity, verification parameters and trusted audience. Derive actor from verified credential and current protected role registry, not a supplied display name. Verification and replay tracking must remain server/writer-side, not Studio's Boolean result. |

The signed statement/challenge binds the **entire canonical request** (including
audience, purpose, exact targets, comments, warning justifications and expiry)
with the provider's authenticated principal and transaction-specific proof.
Changing one character, scope, target, decision, policy version or dependency
requires a new challenge/proof. Provider-specific transcript, signature,
attestation or transaction-confirmation UX and canonical test vectors must be
designed/reviewed before adoption; this note does not standardize a cryptographic
scheme or claim a locally available provider meets these properties.

### Identity lifecycle

A deployment owner separately enrolls an independently verified engineer,
assigns explicit role and workspace/action scope, and records opaque principal
ID, credential ID/provider, validity and audit enrollment event. Display name
is only a label. No self-enrollment/role assignment from an agent, untrusted
CLI, supplied email or OS username. A separate owner-controlled trust process
approves credential rotation, reset, suspension and revocation, and authenticates
recovery. Credential possession or enrollment is insufficient without verified
human confirmation of the transaction. Recheck current scope and active
credential/registry epoch at commit (including revocation between challenge
and commit); cancel outstanding proofs on scope change. If authority state or
trusted clock is unavailable or recovery cannot demonstrate fresh replay state,
fail closed. Rotation does not silently rewrite history; compromise response
can flag or suspend affected historical reliance via audited owner action.
Do not retroactively represent old approvals as authenticated.

## 4. Atomic verification, persistence and retry

The Core decision implementation must not invoke a previously computed read
preflight as authority. The original `_locked_decision_preflight` (#627)
yielded a write-capable connection; #793 supersedes it with
`read_locked_decision_preflight`, a serialized query-only diagnostic returning
detached data, never a writable connection or approval token.
Refactor/reuse capture and guard helpers in a shared Core transaction for
individual/consolidated requests; do not take one writer transaction per
batch member. No externally accessible helper may bypass the stronger gate.

Proposed order (specific schema and implementation require follow-up review):

1. Parse and bound the request and proof; verify candidate issuer/provider,
   canonical digest, audience, challenge purpose and cryptographic proof.
   Human interaction happens before acquiring a DB writer lock; use no
   remote authentication wait or engineer prompt inside that transaction.
2. Begin the protected writer transaction (existing `BEGIN IMMEDIATE`
   mechanism). Resolve the challenge from protected state, check expiration,
   freshness/one-time status, active credential and policy/authority epoch.
   Concurrent changes to authority/registry/revocation must serialize with
   decisions (or a demonstrably equivalent trusted lease/version check).
   Verify the same bound digest and principal. Revalidate every target,
   legacy guard, actual approved catalog/profile, dependency integrity and
   complete rule/instance coverage; enforce mandatory and material findings
   again with exact acknowledgments. Any external evidence used must be
   immutable/verified throughout this operation.
3. If any member fails, write no decision, no acknowledgment, no partial
   status/baseline update and no successful consumption record; refresh if
   the attempt's challenged target or authority was stale. Successful
   transaction records every selected per-target decision and exact material
   acknowledgment plus a common authenticated transaction/proof reference
   and consumes the challenge atomically. Model-state transition uses
   Core-owned existing invariants; baseline adoption remains separate.
   Rejection, feedback and decision record must likewise be atomic.
4. Use protected uniqueness for challenge and decision identity. Two
   concurrent submissions cannot commit twice, even after transient lock
   failure. A duplicate request with exact same authenticated digest and
   principal after commit returns the existing immutable decision receipt
   for that request through authorized lookup; it never applies a fresh
   action or reuses the proof. Different payload/principal/challenge use is
   refused. On unknown delivery outcome, query recorded outcome by request
   identity first. For a truly failed uncommitted retry, require all current
   checks; expired/revoked or permanently refused attempts require a fresh
   challenge. Abort/cancel and failed proof must never create acceptance.
   Rate limit/resource bound challenge issuance and invalid attempts; don't
   let untrusted peers lock a review indefinitely.

Audit must retain the exact immutable decisions/acknowledgments, protected
request identity and canonical digest, provider verification result/version
and safe verification evidence (or durable protected reference), actor
principal and credential identity, role and registry epoch at commit,
trusted timestamp, all bound review/policy/dependency identifiers, and common
transaction identifier linking a batch's per-revision records. Persist only
verification material needed for later audit, with access control and defined
retention; do not record reusable credentials. Track enrollment/revocation,
cancellation/conflict and denied attempts separately from acceptance; a
failed-attempt audit must not be represented as a consumed success. Audit
must be tamper-protected in the chosen boundary, not merely append-only to
cooperating callers. Export/backup/restore/recovery semantics and any external
audit checkpoint required for rollback detection are owner decisions before
deployment. Historical evidence and decision provenance remain readable.

## 5. Compatibility and no activation by merge

Current read-only contract, draft warning intents, locked acceptance preflight,
existing state machine, report history and legacy behavior remain unchanged
by this issue. Existing terminal, review workbench/MCP profiles, automatic
approval, direct calls, Study, Remaster, imports, migration/backup and M3
initialization paths must be audited before any production mode. They must not
be alternate paths to a trusted production decision or produce a trusted
approval using raw legacy states. Legacy auto and recorded-reviewer rows
remain historical and unverified; do not backfill credentials or relabel
history. A production run/readiness route may not infer trusted status from
legacy approval alone. Maintain accepted historical case/run reproducibility;
owner approval required for compatibility, migration and re-review boundaries.

A new trusted component decision never adopts a baseline, never accepts
initialization, and never authorizes a run. M3's future acceptance may reuse
the *authority pattern* but must have a different purpose, exact assembled
case/view/dependencies, separate policy and proof; it cannot reuse a component
proof. Execution authorization for an unchanged accepted initialized case is a
distinct operation, not another engineering approval. Coordinate with M3
rather than modify its current code. Studio only consumes Core's versioned
contract and readiness, never writes the approvals DB or verifies for Core.

## 6. Implementation and test gates (proposed)

| Stage | Required deliverable / evidence before the next stage |
| --- | --- |
| A — Owner design review | Confirm role/workspace policy, trust boundary/topology, provider/platform, enrollment/recovery and migration decisions below. No service/access change under this issue. |
| B — Offline/non-authorizing contract | Canonical envelope test vectors and fail-closed verifier interface using test-only provider; no production approval path or automatic enable switch. Negative proof/binding and parser tests. |
| C — Protected deployment and persistence | Demonstrate independently verified transaction confirmation and protected Core writer/storage; exact component source/parse-time provenance and approved production policy remain external prerequisites. Audit all bypass routes; migration reviewed, atomic persistence tested. Real provider and supported platform security review, not mock tests alone. |
| D — Integration/UAT review | Demonstrate real supported engineer (Studio and no-AI workflow), real policy/immutable evidence, SPE1 end-to-end, rollback/currentness, compatibility with M3 and existing CLI/Study/Remaster. Only owner-approved activation of exact scope/version after evidence. |

Adversarial regression requirements (not executed by this design note):

- Spoofed actor/environment and terminal confirmation, ordinary Studio or
  agent caller, generic login, noninteractive automation, modified executable
  or configuration, untrusted signing API, spoofed display, request/proof
  substitution, injected warning text, provider unavailable: no trusted
  acceptance. Verify an ordinary same-user process cannot alter protected DB,
  sidecars, directories, configuration or authoritative artifacts.
- Unknown/expired/revoked credential, wrong role/workspace/audience/purpose,
  altered canonical bytes (including Unicode, duplicate keys, order and
  unknown fields), stale policy, modified comment/warning target or reason,
  already consumed challenge, cross-workspace copy, post-restore replay,
  revocation racing commit: refuse. Test verification on an exact protected
  review surface; verify explicit cancellation and no blind signing fallback.
- Missing/failed mandatory checks, malformed/untrusted evidence, incomplete
  expected population, advisory incorrectly included, missing/extra/duplicate
  material acknowledgments, blank justification, stale file or submission
  (including resubmission with same report), stale revision/dependency,
  substituted inventory, unsupported deployment: no acceptance.
- Multiple selected targets with one invalid, missing or stale target; two
  concurrent writers with same/different challenge, injected failure before
  decision/acknowledgment/consumption, commit failure or lost response: no
  partial records, exactly one committed outcome, safe authenticated status
  lookup, no new action on replay. Verify individual and consolidated
  per-revision outcome semantics and warning provenance are equivalent.
- Legacy auto/terminal/workbench/MCP, direct DB write, migration, case build,
  baseline adoption and run gates cannot elevate a legacy/draft decision to
  trusted production eligibility. Historical acceptance/run snapshots remain
  readable; separately accepted unchanged initialization may execute without
  redundant engineering approval. Confirm independent proof domains.
- Engineering UX: SPE1 supported environment with measured click/time/change
  count compared with existing workflow. Normal QA/QC plots remain accessible,
  one intentional final engineer action for selected eligible component(s)
  (after warning justifications), zero mandatory queue visits, no redundant
  approval for unchanged accepted initialized case. Trust setup/recovery is
  separate; do not count unsupported/mock provider tests as field UAT.

## 7. Explicit owner decisions before implementation/activation

1. Which deployment/OS and independent transaction-confirmation provider will
   be supported first? Can existing Core topology deliver protected writer,
   storage, trusted UI, challenge and replay state without a new service?
   If not, is an explicit #446 amendment for an isolated writer/broker
   architecture approved? Until answered, unsupported local paths stay locked.
2. Who is the enrollment/recovery owner, how is engineer identity established,
   and what workspace/action scopes, credential revocation/rotation, expiry,
   retention and audit/restore policy are appropriate? Proposed least-privilege
   separation; no assumed identity service, credential or approved lifetime.
3. Which legacy migration/compatibility boundaries and re-review events should
   apply to historical accepted cases and new decisions? No retrospective
   relabeling and no bypass; coordinate Studio and M3.
4. Approve exact policy/catalog classifications and covered source/solver usage
   separately, including unresolved D4 tolerance severity and component source
   closure. Trusted authority cannot compensate for missing QC/immutable
   evidence. Approve production activation only after stages B–D pass.

Documentation impact: Developer Guide (trust architecture, protocol, writer and
audit invariants), User Guide (explicit engineer review, warnings, supported
deployment), Test Cases (negative security/regression/UAT cases), Troubleshooting
(stale/expired/revoked/unsupported authority and safe retry) — planned,
pending reviewed implementation; Engineering Methods and References — not
affected by this authority design. No master guides, generated wiki, protected
Command Reference, runtime code, dependency or permissions edited by this issue.
