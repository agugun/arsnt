# The outside test

Thank you for testing ARSNT before its public release. You install it on a **clean Windows laptop** following only
the guides, run the sample study, and check the installation: about half a day, most of it waiting.

What we want to learn is **every place you got stuck or unsure**: a step the guide doesn't explain, a message you
didn't understand, something that took far longer than said, anything you had to guess. Each one is worth
reporting, even small ones and even when you found the way yourself. Please don't ask the maintainer for help
during the test unless you're completely blocked: the guides are what's tested.

## What you need

- A Windows 10 or 11 laptop that hasn't had ARSNT, WSL or OPM on it, with 8 GB of memory or more, 20 GB of free
  disk (Ubuntu under WSL takes most of it), and administrator rights.
- An account for one AI tool (Claude Code, GitHub Copilot CLI, Codex CLI or Antigravity CLI). The User Guide says
  what each costs.
- A few GB of download: Ubuntu under WSL, OPM Flow, ResInsight and the sample data.

## The steps

Use only the [User Guide](https://github.com/agugun/arsnt/wiki) (and Troubleshooting when something goes wrong).
Note the time at the start and end of each step.

1. **Install** (User Guide › Getting started): the PowerShell command and whatever it asks of you, the first start
   of ARSNT from the Start menu, your AI tool in the workspace.
2. **The demo** (Getting started, step 4): the short demo the workspace runs; approve its models and
   accept its initial state as the guide says.
3. **The sample study** (Learn with the sample data): get the sample data, then *"start the Troll West sample
   study"* and take it to a Flow run. Check each "You should see" against what you see.
4. **Check the installation** (Learn with the sample data › Check it yourself): `arsnt verify`, and keep its report.
5. **Look around**: open a model's review workbench and its QC report, and the results in ResInsight.

## Reporting

For each place you got stuck, open an issue with the **Outside test** form
([new issue](https://github.com/agugun/arsnt/issues/new/choose)): the step, what you did, what happened, what you
expected. One issue per problem; a screenshot helps. At the end, one more with how long each step took, what
`arsnt --version` prints, and anything you'd tell a colleague before they try it. Attach the `arsnt verify` report
there (`report.md` in the `arsnt-verify-<time>` folder it made).

ARSNT itself sends nothing from your laptop; your AI tool sends what it reads to its provider (User Guide › Data and
privacy). What you put in an issue is public, so leave out anything private (blank out your user name in paths if
you like).
