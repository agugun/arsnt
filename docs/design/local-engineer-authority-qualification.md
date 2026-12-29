# Local engineer-authority qualification (M0A #679)

Status: **candidate investigation; no supported/activated production deployment.**
Owner direction agreed on 2026-12-29: native Ubuntu first, Windows/WSL2 later;
local/offline, no mandatory cloud or new server, Core sole writer, one protected
engineer confirmation, workspace-scoped role, owner-managed enrollment and
recovery, legacy records historical (see #446 and #651). Provider selection and
activation still require qualification and owner review.

## Current topology and measured negative control

Source baseline `c67f4fe252543a4b4d2c2e8c347f4ac4901d80e1`:

- `tools/create_workspace.sh` sets up one agent workspace using the repo
  environment and reviewer config, including optional legacy auto-approval.
- `arsnt/core/config.py` selects the workspace from explicit path, environment,
  current directory or per-user config; database/file-store paths and other
  parameters are ordinary configuration. These are not trusted enrollment.
- `arsnt/cli.py` uses reviewer/DataService profiles and a terminal decision
  guard. Existing legacy reviewer labels and interactive confirmation are not an
  isolated human identity. `arsnt/core/db.py` opens SQLite at the chosen path.
  Transactions (#675) protect cooperating writers, not a process with direct
  access to DB storage. `arsnt/core/files.py` records digests and reserves
  receipt paths at the application layer, not OS-enforced immutability.
- Studio/CLI/MCP and agent processes sharing the workspace owner cannot be
  assumed to be independent trust domains. No runtime behavior changes here.

`tests/test_local_authority_boundary.py` uses synthetic text files and an
unrelated SQLite ledger in a temporary directory, never a real ARSNT
workspace. A separate same-UID non-root process updated the synthetic ledger,
replaced read-only evidence, config and verifier *files*, and renamed the
containing directory. This is a measured negative control; it is not a
claim of bypassing a production protected ARSNT configuration.

Local run: Debian 13, Python 3.12.16, non-root UID, one test passed, one
distinct-UID test skipped. The latter requires an explicitly opted-in
**disposable root Linux container** with setuid/setgid permitted; it creates
no accounts and changes only temporary fixture permissions. It demotes just
the probe subprocess to numeric UID/GID 65534 with no supplementary groups,
then expects denial of ledger reads/updates, file replacement and directory
rename while allowing untrusted proposal ingress. Root is only the lab fixture
owner, not the suggested privileged runtime identity. Use a system Python
accessible to the child. Do not run the opt-in experiment in a real
workspace or elevate ARSNT itself. Default run:

```sh
python -m unittest discover -s tests -v -p test_local_authority_boundary.py
```

Inside a separately provisioned disposable root container only, set
`ARSNT_DISPOSABLE_UID_LAB=1` for this same isolated test command. The test
is deliberately skipped elsewhere. No distinct-UID, Ubuntu, authenticator,
trusted display, live WAL, recovery, engineering or integration evidence is
claimed from the default local run.

## Candidate mechanisms — documentation review (2026-12-29)

| Candidate | Suitability for investigation |
| --- | --- |
| Generic OS login, password prompt, existing terminal confirm | Reject as sole authority: no proof of exact action, no independent display or protected state. |
| sudo/PAM-mediated launch | Candidate for constrained process isolation only, not transaction proof. Ubuntu sudoers supports cached authentication; generic broad command execution or cached authorization does not meet #651. No sudoers changes proposed. |
| polkit-mediated launch | Candidate for OS authorization of narrowly scoped invocations, not sufficient proof by itself. Ubuntu polkit documents temporary/action-based authorization; cached approval can apply even when details change. No polkit rules or daemon changes. |
| Hardware-backed FIDO2 assertion with user verification | Preferred **provider investigation**, not selected/qualified. libfido2 documents verification of client data hash, RP ID and presence/verification flags against a public key. Those facts alone do not establish that an engineer saw the precise scope/justification. Requires independent trusted local display, canonical request binding, fresh challenge, scoped enrollment and protected ledger. No software emulation, generic unlock, touch-only or same-account signing fallback in production. Hardware availability, supported user-verification behavior, library/credential policy and recovery must be verified in a lab. |
| WSL2 Linux-account isolation only | Defer. Microsoft documents invoking a WSL distribution as root from its owning Windows account. Linux distinct-UID evidence alone cannot establish isolation from a modeler with that host capability. Require host-aware isolation and repeat the full test matrix. |

Primary references: [Ubuntu 24.04 sudoers(5)](https://manpages.ubuntu.com/manpages/noble/man5/sudoers.5.html),
[Ubuntu 24.04 polkit(8)](https://manpages.ubuntu.com/manpages/noble/man8/polkit.8.html),
[libfido2 fido_assert_verify](https://developers.yubico.com/libfido2/Manuals/fido_assert_verify.html),
[Microsoft WSL setup](https://learn.microsoft.com/en-us/windows/wsl/setup/environment),
[W3C Secure Payment Confirmation draft, challenge display motivation](https://www.w3.org/TR/2023/WD-secure-payment-confirmation-20230130/).
The last is a payment-specific draft, not an engineering authorization
solution. These are documented capabilities/limitations, not locally tested
provider behavior.

## Narrow local candidate (needs engineering feasibility)

Investigate a dedicated, non-admin Core execution identity with protected
storage and owner-controlled executable/configuration, plus a distinct
unprivileged agent context. Agent prepares draft input and reads exported
results via constrained interfaces; untrusted ingress is checked/copied by
Core, never used as immutable evidence directly. A trusted engineer surface
reads the exact Core-derived canonical review and obtains explicit fresh
transaction proof. The decision writer revalidates proof, scope, policy and
immutable dependencies in one Core transaction; #675 protects failed commit
cleanup. Keep baseline adoption and initialization distinct. Candidate
one-shot local Core invocations, not a long-running ARSNT service, should be
evaluated before changing the topology.

This is not an installation recipe. Blocking direct agent writes also blocks
existing routine Core paths if they run in the agent context. An isolated
writer must expose safe *existing* engineering operations or a reviewed
narrower invocation boundary; it must not allow arbitrary elevated Python,
notebooks, subprocesses, configuration, dynamic imports, file-path selection,
agent-supplied code or uncontrolled files. The current CLI and modeler
architecture is not qualified for such a launch. Do not install a privileged
wrapper around the existing CLI, expose a raw SQL interface, or grant
agent identities the writer account's credentials. Inspect every actual
writer and evidence ingress, including jobs, helpers, sidecars, file stores,
temporary paths, artifact creation and backups. If existing interfaces cannot
support this isolation without a new service or contract, return to the owner
with a topology amendment proposal instead of introducing it silently.

## Qualification gates

1. Verify on native Ubuntu in a disposable lab: distinct non-admin identities,
   no unsafe group/sudo/IPC access, protected executable/config/storage/DB
   directory and WAL/SHM/backup files, immutable admitted bytes, ingress
   symlink/race defenses, and controlled routine model-build/runner entry.
2. Verify a provider and trusted display with independently supervised human
   confirmation of exact Core-derived bytes; reject automation, blind
   confirmation, cancellation, replay, wrong credential/scope/audience and
   substitution. Test owner enrollment/revocation, recovery and expiry;
   exclude administrator/host compromise as in #651.
3. Establish restore protection against replay/registry rollback, source
   currentness through commit, and fail-closed legacy compatibility. Legacy
   approvals remain historical; never grant trusted eligibility based on an
   old approval. Verify authenticated retries and adoption/initialization
   separation with actual Core paths and policy checks.
4. Complete native Ubuntu CLI/Studio no-AI engineering UAT and measured
   SPE1 workflow before any owner-approved activation. WSL host boundaries
   need a separate qualification, not an inherited result.

No production authority/provider, role/schema, trust configuration, user
permission or new service is introduced. Acceptance stays locked.

Documentation review: Developer Guide (deployment trust architecture),
Test Cases (negative control/opt-in lab), Troubleshooting (unsupported
deployment) planned; User Guide supported-platform instructions planned
after qualification; Engineering Methods not affected. No master edits.
