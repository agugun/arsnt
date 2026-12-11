# Security policy

## Reporting a vulnerability

Please **don't report a security problem in a public issue or discussion**. Report it privately on GitHub:
[Security › Report a vulnerability](https://github.com/agugun/arsnt/security/advisories/new). If private reporting
is unavailable, contact the maintainer privately through the [GitHub profile](https://github.com/agugun). Do not
post exploit details publicly; disclose only the minimal reproducible information needed.

Say what the problem is, how to reproduce it, which version (`arsnt --version`) and install (apt, pipx, a clone,
Windows through WSL), and what an attacker could do with it.

ARSNT has one maintainer, working as time allows: expect an answer within a week. The fix goes into a release
as soon as it's ready, and the advisory is published with it, crediting you unless you'd rather not be named.

## Supported versions

Fixes go into the latest release only. Upgrade with `sudo apt update && sudo apt upgrade` (the apt package),
`pipx upgrade arsnt`, or `arsnt mode upgrade`.

## What counts

ARSNT's services run locally with the user's privileges. Optional AI clients receive the inputs their agents read;
report assets and explicit downloads may use the network. Normal tool profiles and lifecycle checks are not a
security sandbox for arbitrary shell/database access. Worth reporting, for example:

- a way for an agent, or a file it reads (a deck, a workbook, a LAS file), to approve a model, get past the
  database's rules or the audit log, or run commands it shouldn't;
- a file placed in a study's inbox that makes ARSNT read or write outside the workspace;
- the installers (`get.sh`, `install-arsnt.ps1`) or the apt repository installing something other than the
  signed release;
- secrets (keys, tokens) written where they shouldn't be;
- prompt injection or unsafe tool execution through untrusted field inputs, and unintended exposure of sensitive
  data through the publication workflow or provider integration.

Report vulnerabilities in upstream components to their projects; also tell ARSNT privately if its integration
introduces or amplifies a vulnerability. Intentional disclosure to an AI provider under its terms is distinct
from unexpected data exposure. See [data and licensing](docs/data-and-licensing.md) for safe sharing.
