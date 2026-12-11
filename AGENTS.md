# ARSNT contributor instructions

These instructions apply to humans and authorized AI development clients working in this repository.
They govern development documentation, not the engineering agents' runtime permissions or workspace instructions.
The maintainer owns decisions, scope, review and release approval.

## Repository workflow

- Read the relevant issue and its comments, current branch, and source before changing anything.
- Discuss and obtain maintainer authorization for new issues; use a linked feature/fix branch and a pull request
  into protected main. Include Closes #n and a CHANGELOG entry under Unreleased ending in (#n).
- Preserve the existing issue, regression, release and engineering approval gates. Do not push directly to main,
  force-push, merge, tag, publish, or change access permissions without specific authorization.
- Follow the existing release procedures in [docs/releasing.md](docs/releasing.md) and the repository's test
  conventions. Record actual test outcomes, skipped checks and blockers; never imply that CI or a source audit
  proves field-model accuracy.

## Documentation governance

### 1. One working source

The maintainer's shared Google Drive folder **arsnt-drive** contains the five original Google Docs. Use the
authorized folder supplied by the maintainer and verify document identities before editing. Do not create parallel
masters, overwrite documents wholesale, or change sharing permissions. Private document IDs/links and credentials
belong in private configuration, not this public repository.

| Guide | Responsibility |
| --- | --- |
| User Guide | User workflows, installation, operational behavior and engineering decisions |
| Developer Guide | Architecture, implementation, integration, governance and release procedures |
| Engineering Methods and References | Algorithms, upstream physics, defaults, assumptions and limitations |
| Test Cases | Reproducible test inputs, coverage, acceptance thresholds and recorded results |
| Troubleshooting | Symptoms, diagnostics, safe corrective actions and recovery |

The source code at a known commit defines implemented behavior; the versioned test artifacts establish recorded
evidence. The Google Docs are the working narrative; generated docs/wiki/ and the public GitHub Wiki are
release-specific snapshots, never alternative editing sources. If they disagree, investigate and record the
discrepancy rather than silently treating one narrative as proof.

### 2. Assess the documentation impact of every issue

Before implementation, identify affected guide sections and the reader-visible change, including inputs, units,
defaults, validation, permissions, commands, output, error recovery, engineering assumptions and test evidence.
Review related guides for cross-document contradictions. Record this impact in the issue's Docs field; use
"none — reason" only for a genuinely documentation-neutral change.

On the pull request record each affected guide and section, what changed, evidence (source commit/path or test
artifact), and review status. A proposed change, an applied edit, and a human-approved revision are distinct.
Do not report an unapplied suggestion as an edit or an edit as approved. Use "blocked" with a reason if Drive
access, evidence or approval is missing. Do not silently drop documentation work.

### 3. Coordinate edits safely

- Read the latest original document, its relevant section, comments, suggestions and revision before editing;
  respect edits from other clients. If a concurrent revision conflicts, re-read and reconcile with the
  maintainer rather than overwriting. Prefer scoped, revision-guarded writes; if unavailable, recheck immediately
  before and after, and stop on ambiguity.
- Preserve native headings, tables, images, links, comments, suggestions and revision history. Use suggestions
  where supported; otherwise obtain authorization for direct scoped edits and record that they are awaiting
  human review. No AI client may resolve someone else's review thread or accept suggestions merely to pass a gate.
- Command Reference content is protected: only update it under explicit maintainer authorization; flag
  affected commands for review instead of silently changing or omitting them.
- Read back the changed section, inspect affected formatting and cross-links, and record the result. Use a
  private review record for exact document/revision identifiers; public issues and PRs name guides/sections only.
- If another client has made a conflicting decision, stop and surface the conflict. The maintainer resolves it.

### 4. Ground technical claims

Use source paths pinned to the checked commit for implementation details, matching upstream manuals for scientific
methods, and versioned reports for measured test evidence. Label defaults, approximations, inferred behavior,
assumptions and illustrative examples. Separate measured, derived, reverse-engineered and calibrated data.
Distinguish parser validity, model QC, initialization acceptance, successful execution, numerical regression and
engineering validation. Do not invent missing inputs, widen tolerances to force a pass, or claim tests were rerun
when reviewing recorded evidence. Keep historical example dates and reference versions intact.

### 5. Review and release

Use these documentation review states in the PR: **not affected**, **planned**, **edited — review pending**,
**approved**, or **blocked**. Human approval is for the exact reviewed revision; subsequent changes require review
of the affected content. A zero-comment document or successful conversion is not human approval. The maintainer
decides whether a pending documentation item may merge into main; unresolved release-relevant items must be
resolved before publication.

Before the release snapshot, check all five masters against the release CHANGELOG and source baseline.
Update the explicit documentation baseline to the actual release version, with a traceable implementation commit;
do not relabel historical test results as new results. Require resolved comments/suggestions, human review,
complete source/export inventory, checksums, private-link screening, and inspection of the staged Wiki (especially
renamed pages, tables, math, code, images, links and Command Reference). Verify the release check and submit the
snapshot through the existing release PR. Follow [the publication skill](.claude/skills/publish-docs/SKILL.md).
The documented workflow is a contributor review protocol, not an additional automated GitHub gate.

No Google credentials, access tokens, private document exports, private review material, restricted datasets or
confidential study data may be committed. The existing release workflow publishes only the reviewed snapshot.
