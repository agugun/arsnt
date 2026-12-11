---
name: issue
description: Turn what we agreed in the conversation into a GitHub issue for agugun/arsnt, and work from issues. Use when the user says "draft an issue", "publish it", "make it an issue", "park this idea", "work on 57" / "fix #57", or asks what is open for the next release. Drafts the issue in chat, publishes only on the user's go-ahead, and links the branch, pull request and CHANGELOG entry back to it.
---

# Issues

The conversation is where a bug, feature or idea is discussed; the issue is where the decision is kept. A pull
request closes it, its CHANGELOG entry points to it, and a release's milestone collects it. The repository is
public: an issue is published the moment it's created.

## Draft (in chat, nothing published)

When we've agreed, write the draft in your reply, in the form of its template (`.github/ISSUE_TEMPLATE/`):

| Type | Label | Sections |
| --- | --- | --- |
| bug | `bug` | Problem · To reproduce · Agreed fix · Done when · Docs |
| feature | `enhancement` | Why · What we agreed · Done when (a checklist) · Docs |
| idea (parked, not agreed) | `idea` | Idea |
| docs only | `documentation` | Why · What we agreed · Docs |

Plus a title (a short statement of the problem or the outcome, not "Fix bug") and a milestone (below), or none
for an idea. Write it in the user's words where they gave them; say what was decided, and what
was left out on purpose. Ask "publish?" and stop.

Every change needs one: a pull request that closes no issue fails the `issue` check (`pr-issue` workflow) and can't
merge into `main`. For a fix made on the spot, draft a short issue (a bug in three lines is fine), publish it on the
user's go-ahead, then open the pull request. Only release pull requests (`release/X.Y.Z`) are exempt.

## Milestones are releases

A milestone is a planned release, named by its version (`0.5.0`), holding the issues it ships. Releases check it:
`tools/release.sh prepare` and `tag` refuse a version whose milestone still has open issues, and the release
workflow links the milestone in the release notes and closes it.

- An agreed bug or feature goes in the next release's milestone: the open one with the lowest version
  (`gh api repos/agugun/arsnt/milestones --jq '.[].title'`). None open: propose the next minor after the latest
  release (`0.4.0` → `0.5.0`), or a patch (`0.4.1`) for a fix that should ship alone.
- A later one (`0.6.0`) only when the user plans it so. An `idea` has no milestone until it's agreed.
- If the release ends up with another number than its milestone (a patch instead of a minor), rename the milestone
  at `prepare`: `gh api -X PATCH repos/agugun/arsnt/milestones/<number> -f title=X.Y.Z`.

**`X.Y.Z-pub` milestones** hold what publishes release X.Y.Z after it ships: videos, screenshots and the
announcement, with no code changes (`1.0.0-pub`, #250). Their issues are worked on only once X.Y.Z is out, since they
show the released version. The release doesn't check them (`tools/release.sh` and the release workflow match the
version exactly) and doesn't close them: the user closes one when its last issue closes.

- Work that changes the code, the tests or the guides goes in the version's milestone, never in a `-pub` one.
- "The next release's milestone" above means a version's: leave the `-pub` ones out when picking the lowest.

## Publish (only on the user's go-ahead in chat)

```bash
gh api repos/agugun/arsnt/milestones -f title=0.5.0 >/dev/null      # only if it doesn't exist yet
gh issue create --title "..." --label enhancement --milestone 0.5.0 --body-file <scratch>/issue.md
```

The body uses `### <section>` headings, as an issue made from the template on GitHub does. Give the user the link.
Several issues agreed at once: one draft each, one go-ahead may cover all of them if the user says so.

## Work on one ("work on 57")

1. `gh issue view 57 --comments`: the decision is what the issue and its comments say, not what you remember.
   If it's an `idea`, agree it first and turn it into a bug or feature (edit the body, swap the label).
2. Branch from `main`: `fix/57-<slug>` for a bug, `feat/57-<slug>` otherwise.
3. The pull request body says `Closes #57` (merging closes the issue); the CHANGELOG entry ends with `(#57)`; the
   **Docs** line names the affected Google Docs sections and actual review status (the issue's Docs field is the starting point). Follow [AGENTS.md](../../../AGENTS.md) for source evidence, edit authorization and review states.
4. When the plan changes on the way (scope, approach, something found), add it to the issue, briefly:
   `gh issue comment 57 --body-file ...`. When part of it is split off, publish the rest as a new issue (asking
   first) and link it.

## Before a release

`tools/release.sh prepare X.Y.Z` stops while milestone X.Y.Z has open issues and lists them (`tools/release.sh
milestone-check X.Y.Z` runs the check alone). Ask the user, for each: finish it first, or move it to the next
milestone (`gh issue edit <n> --milestone ...`, creating that milestone if needed). Nothing to do after the release:
the workflow closes the milestone.
