# Security policy

## Reporting a vulnerability

Please **don't report a security problem in a public issue or discussion**. Report it privately on GitHub:
[Security › Report a vulnerability](https://github.com/agugun/arsnt/security/advisories/new). Only the maintainer
sees it.

Say what the problem is, how to reproduce it, which version (`arsnt --version`) and install (apt, pipx, a clone,
Windows through WSL), and what an attacker could do with it.

ARSNT has one maintainer, working as time allows: expect an answer within a week. The fix goes into a release
as soon as it's ready, and the advisory is published with it, crediting you unless you'd rather not be named.

## Supported versions

Fixes go into the latest release only. Upgrade with `sudo apt update && sudo apt upgrade` (the apt package),
`pipx upgrade arsnt`, or `arsnt mode upgrade`.

## What counts

ARSNT runs on your machine with your rights and talks to the AI tool you use (Claude Code). Worth reporting, for
example:

- a way for an agent, or a file it reads (a deck, a workbook, a LAS file), to approve a model, get past the
  database's rules or the audit log, or run commands it shouldn't;
- a file placed in a study's inbox that makes ARSNT read or write outside the workspace;
- the installers (`get.sh`, `install-arsnt.ps1`) or the apt repository installing something other than the
  signed release;
- secrets (keys, tokens) written where they shouldn't be.

Not in scope: problems in OPM Flow, NeqSim, ResInsight or Claude Code themselves (report those to their projects),
and what you choose to send to an AI service: what the agents read goes to that service, as the User Guide says.
