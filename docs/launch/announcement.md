# The 1.0.0 announcement (draft)

Posted in Discussions › Announcements when 1.0.0 is released, on the maintainer's go-ahead: step 5 of `docs/releasing.md` (#250). Pin it. Check the
links and the numbers against the release first.

---

**Title:** ARSNT 1.0.0: a public beta, and a call for testers

ARSNT 1.0.0 is out: [the release](https://github.com/agugun/arsnt/releases/tag/v1.0.0).

**What it is.** ARSNT takes a reservoir simulation study from raw field data to a validated, simulated and
history-matched OPM Flow model. Your AI tool (Claude Code, GitHub Copilot CLI, Codex CLI or Antigravity CLI) does
the coordination: loading the data, saying what's missing, building the fluid, geo, reservoir and well models,
joining them into a deck, running it and matching history. Free and open-source software does the engineering:
OPM Flow, NeqSim, ResInsight and others. And you decide: no model reaches a deck until you've read its QC report and
approved it in your own terminal.

https://github.com/user-attachments/assets/16085eb3-0f7b-47c6-ab9e-38834cb6dfb2

**Try it** on Windows 10 or 11, or Ubuntu 24.04 or newer, with one command ([Get
started](https://github.com/agugun/arsnt#get-started)). The [User Guide](https://github.com/agugun/arsnt/wiki)
walks you through the Norne sample study: a real North Sea field from its open deck, rebuilt, run in Flow
and matched against its history.
`arsnt verify` runs the test cases on your own machine and tells you whether to trust the numbers there.

**Why a beta.** 1.0.0 is stable: from now on your studies survive every upgrade, and a breaking change comes only in
a major version. But it has been tried on public sample fields so far (Norne, Volve, the SPE decks). Before calling it
more than a beta, it needs engineers trying it on fields we haven't seen.

**We're looking for testers**, especially:

- Windows users, on the laptop you'd use for work;
- engineers with **their own field data**: a black-oil field with logs, tops, PVT and production history.

ARSNT sends nothing from your computer; your AI tool sends its provider what it reads for you, and the User Guide
says how to keep confidential data out of that (Data and privacy).

**Tell us how it went**, here in Discussions:

- [Q&A](https://github.com/agugun/arsnt/discussions/categories/q-a) when you're stuck;
- [Show and tell](https://github.com/agugun/arsnt/discussions/categories/show-and-tell) for a study you ran, and
  what it took;
- [Ideas](https://github.com/agugun/arsnt/discussions/categories/ideas) for what it should do next;
- a [bug report](https://github.com/agugun/arsnt/issues/new/choose) when something's wrong.

ARSNT has one maintainer, and help is best effort ([SUPPORT.md](https://github.com/agugun/arsnt/blob/main/SUPPORT.md)).
Thank you for trying it.
