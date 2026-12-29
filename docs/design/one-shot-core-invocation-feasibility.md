# One-shot local Core invocation feasibility (M0A #682)

Status: test-only experiment following #679/#681, not a deployed or approved
invocation boundary. Owner's scope for this step is local protected Core
invocation, not provider enrollment or approval persistence. Source baseline
`19163bbc943b6a0e468e9be4014e1eae7c930911` (merged #678).

## Why not elevate the existing CLI?

| Existing source | Consequence for a protected writer |
| --- | --- |
| `arsnt/core/config.py`: `load`, `find_path`, `Config`, `env` | Caller can choose database, file store, binaries, defaults and legacy auto-approval through config selection. A decision-side invocation cannot accept these as authority; owner-protected deployment/workspace selection must precede request parsing. |
| `arsnt/cli.py`: `cmd_review`, `cmd_model_notebook`, `cmd_study`, `cmd_run` | The ordinary CLI performs a wide variety of actions, opens writable DBs, launches configured programs and runs investigation notebooks; a CLI command string or a terminal check is not an OS isolation mechanism. |
| `arsnt/servers/data_server.py`: `DataService.__init__`, model writes, `run_qc_notebook`, `create_investigation_notebook`, `run_investigation_notebook` | Profiles and wrapper checks are application controls. Computation including free-form notebook code must remain outside the protected identity; unrestricted agent use of this service under the writer identity would invalidate the boundary. Model writes and QC registration need a constrained Core path. |
| `arsnt/core/files.py`: `register_file`, `walk_files` | A registry digest observes bytes at registration; it does not grant immutability or safe ingress. Direct agent-controlled paths and followed links are not admissible authoritative inputs without bounded capture and protection. |
| `arsnt/workspace.py`: `create`, workspace/MCP setup | Current client environment/configuration is editable; cannot be used as protected trust enrollment. Existing clients still need compatible routine operations and read access. |
| `arsnt/core/models.py`, `arsnt/core/studies.py` | Existing transitions and task results are the state machine; retain Core authority. Do not duplicate adoption/approval state. Claude's #680 governs adopted baselines and its reviewed first-adoption exception; no changes here. |

The existing local desktop arrangement does **not** satisfy the proposed
authority boundary just by calling an elevated CLI or installing a password
prompt. Separating storage from agent access also removes the ability of
current builders to write directly. That integration gap must be addressed,
not hidden by moving only approval into another process.

## Candidate invocation design, not installation instructions

Prefer one-shot local Core execution under a dedicated non-admin OS identity,
not a new persistent service. Keep public Studio/CLI workflows and Core
authoritative state machine; any change to topology, public contract or
permissions requires owner review. Split responsibilities:

1. **Untrusted front end and computation:** agent/Studio/CLI orchestrate
   routine work. Notebook kernels, external programs, arbitrary imported files
   and generated results remain in an untrusted or appropriately sandboxed
   compute context. A writable draft is not a trusted acceptance artifact.
2. **Protected invocation supervisor:** an independently protected launcher
   chooses a fixed reviewed operation, installed executable/dependencies,
   workspace handle and deployment configuration. No arbitrary command,
   path, Python module, plugin, environment, dynamic import, descriptor or
   interpreter selection by caller. Constrain environment, inherited FDs,
   working directory, resource limits and lifetime; verify real OS identity
   and immutable code/config/protected parent directories. This is not
   demonstrated by this test. No application-granted privilege escape,
   unrestricted sudo/polkit rule or direct DB exposure.
3. **Bounded ingress:** data only, not instructions. For decision shape
   preparation, admit exact canonical request bytes over a single bounded
   pipe; no caller filename, command or path resolver. Pin protected workspace,
   issuer, audience and authority epoch independently; consume complete
   bounded bytes or reject. Never use source paths volunteered by callers
   for protected data. For engineering artifacts, design a distinct,
   typed capture/copy-and-verify admission route (including parser-consumed
   INCLUDEs, resource bounds, link/race prevention, immutable snapshots and
   trusted validation). Raw compute results must not masquerade as
   authoritative QC. No implicit trusted evidence from a byte digest.
4. **Core guarded operations:** enumerate the minimum routine read/write
   operations needed by current build/submit/QC/readiness flows, separating
   compute from persistence. Preserve transaction ownership, exact target
   checks and existing legacy compatibility. Decision shape intake issues
   no challenge and grants no authority; a future protected review surface
   must independently reconstruct and present exact current engineering
   evidence. Later, verified action-specific proof, policy and atomic
   persistence are required. Baseline adoption/init remain distinct per
   owner policy, including any separately reviewed first-adoption semantics.
5. **Return:** structured bounded results, no sensitive file paths or credentials.
   Refusal does not write model/approval state, not even partial batch rows.
   Distinct trusted roles and status lookup will be needed for real commits.

A viable protected invocation must preserve practical routine builds: either
existing command implementations can be refactored behind a safe dispatch
and admission boundary, or an explicit owner-approved topology/contract
amendment is needed. Do not implement such changes by silently adding a new
API/server or granting the existing general-purpose CLI writer credentials.

## Measured transport shape rehearsal

`tests/test_one_shot_decision_ingress.py` starts a separate disposable
fixture interpreter with a fixed absolute script/module location and isolated
Python mode, using the *existing* #655 canonical parser and vectors. Fixed
synthetic workspace/audience/issuer/epoch are independent of request data.
It reads at most the existing parser limit plus one byte from stdin (parent
closes the pipe and bounds subprocess wait). Only bounded JSON shape
diagnostic or generic refusal is emitted; no Core config load, DB opening,
command dispatch, proof parser or filesystem input. The requested action
and warning count are caller-supplied intent, **not** current reviewed
evidence. No request timestamp or role validity is evaluated. The fixture
neither confirms nor authorizes any decision.

Eight tests cover canonical accept/reject, consolidated shape, each context
substitution, changed warning reason changes digest, malformed/noncanonical/
concatenated/oversized input, unknown operation/config/path/identity/proof
keys, extra CLI args, and attempts to shadow parser/config via cwd and
environment. The fixture's temporary cwd remains free of newly generated
state for valid and rejected inputs; shadow marker files do not appear.
The test worker does not verify a real protected installation; absolute
module path in a user-writable checkout and Python isolation flags are not
a defense against a same-UID process replacing trusted code.

Local partial-source checkout: Python 3.12.16, non-root Debian 13.
`python -m unittest discover -s tests -v -p test_one_shot_decision_ingress.py`
— 8 passed; compileall passed. No native Ubuntu, OS launcher or FIDO2 tests,
no real protected UID, immutable evidence, trusted display, provider,
production request freshness or role enforcement, no engineering UAT.

## Exit criteria for this focused step

- [x] Source-level invocation feasibility audit, bounded test-only ingress
  and adversarial caller-input regression.
- [ ] Inventory minimum safe routine build/submit/read operations and data
  boundaries (including solver/notebook subprocesses, protected artifact
  admission and paths).
- [ ] Prove a minimal fixed-operation launcher with distinct non-admin
  identities in a disposable native Ubuntu environment; validate executable,
  config, FD/environment, subprocess, data and SQLite/WAL access boundaries,
  timeout and recovery. This requires an actual lab and explicit reviewed
  deployment scope; never run this fixture with elevated rights.
- [ ] Review feasibility with maintainer before changing topology, public
  contract, permissions, runtime writer or trust configuration. Coordinate
  #673 bypass audit, #680 baseline and #679 qualification. No production
  acceptance activation.

Documentation impact: Developer Guide (invocation and ingress boundaries),
Test Cases (fixture regression) and Troubleshooting (unsupported topology)
planned; User Guide/Engineering Methods not changed. No master edits.
