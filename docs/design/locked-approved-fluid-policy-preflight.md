# Locked approved-policy diagnostic binding (#670)

Parent #446/#439. Based on #664 (exact locked batch), #666 (isolated
persistence experiment), and #668 (pinned P1–P4 artifact, stacked
dependency). This is a non-authorizing internal diagnostic, not a
production decision service.

`acceptance_preflight.read_locked_policy_batch` accepts the existing
typed exact review targets and draft warning intents. It obtains one
BEGIN IMMEDIATE, sets query_only and reuses the existing receipt,
submission, legacy guard, and exact complete-warning checks for every
selection. The old preflight entry points retain their results and behavior.
No DB connection, write callback, or partial result escapes.

From each detached current capture, Core builds the same six policy
previews as before, checks the registered receipt equality, then projects
the approved-policy inputs. Expected expanded instances come from the
Core-generated catalogs; those producers independently derive and check
populations from the captured tables, region/branch/row scopes and exact
required placeholders. Observations come from their completed runs and
the evaluated inventory. The binding verifies the six reviewed scope
catalog/profile IDs and versions (2/2/1/1/1/1), no overrides, exact
per-instance identity/version/severity/N/A definitions, all 73 approved
base definitions, finding identity and evidence association. N/A comes
from the verified Core producer (including its deterministic proof), not
an externally supplied reason string. No caller supplies policy, route,
expected population, observation, result or evidence digest to this path.

The route is derived from typed stored header flags, populated tables and
the captured component dependency manifest. Captured INCLUDE metadata
plus matching current external observation and source-integrity status is
only as-of evidence, not proof of protected storage or decision-time
immutable parser inputs. Per-case solver and trusted storage closure remain
required. The evaluator is now exercised against the exact draft intent
set: its material-warning acknowledgment fields denote proposed
justifications only, not authenticated acknowledgment or a state change.

A separate versioned SHA-256 binds the displayed target, inventory,
warning batch, approved artifact, route, expanded instances and findings,
and evaluator outcome. It changes when justification changes even if
the evaluator's outcome digest is unchanged. This is a diagnostic
identity, never a token, signature, policy activation or human proof.
The result carries the old draft preflight and all its unconditional
blockers. `acceptance_enabled=False`, `engineering_acceptance=not_evaluated`
remain enforced. The synthetic #665 persistence and #655 envelope
remain isolated; no live decision, schema, CLI, MCP, M3 or Studio change.

## Verification

10 actual selected test bodies passed with Python 3.12 and real SQLite
temporary workspaces, using a local stdlib runner (pytest unavailable,
fixture/raises decorators and unused notebook imports stubbed). Seven
new cases and three existing batch/manual/automatic lock regressions.
Includes exact current receipt/inventory binding, all 73 base definitions
and expanded scope instances, complete warning intent correspondence,
mandatory and route blockers, changed justification identity, missing
scope/catalog mismatch/finding corruption, typed-route projection,
missing/stale/duplicate second member, shared lock and no database/file
writes. Compileall passed. Full pytest CI pending. No real solver,
provider, field-model acceptance or UAT claim.

Next requires a protected authority deployment and verified source/
solver coverage; integrate real decision/acknowledgment persistence only
with reviewed migration/legacy gates and owner authorization. No
working master document edited; Developer Guide and Test Cases planned.
