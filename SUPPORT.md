# Getting help

ARSNT has **one maintainer**, working on it as time allows. Help is **best effort**: there is no guaranteed
response time and no paid support. You can expect an answer to most questions within a week or so.

**Where to go:**

| You have | Go to |
| --- | --- |
| A question: how to install, how to do a step, why ARSNT did something | [Discussions › Q&A](https://github.com/agugun/arsnt/discussions/categories/q-a) |
| An idea or a wish | [Discussions › Ideas](https://github.com/agugun/arsnt/discussions/categories/ideas) |
| A study you ran, a result to share | [Discussions › Show and tell](https://github.com/agugun/arsnt/discussions/categories/show-and-tell) |
| A bug: something that doesn't work as the guides say | [an issue](https://github.com/agugun/arsnt/issues/new/choose) (the *Bug* form) |
| A security problem | privately: [SECURITY.md](SECURITY.md) |

Issues are for agreed work and confirmed bugs; questions go to Discussions, where the answers help the next
person too.

**Before you ask:** `arsnt doctor` checks the install and says what to fix, and the guides cover most of it:
the [User Guide](https://github.com/agugun/arsnt/wiki/User-Guide), the
[Troubleshooting](https://github.com/agugun/arsnt/wiki/Troubleshooting) page (its messages and what to do), and
the [Developer Guide](https://github.com/agugun/arsnt/wiki/Developer-Guide).

**With your question:** `arsnt --version`, how you installed it (apt, pipx, Windows through WSL, a clone), and
what `arsnt doctor` says. Redact local paths, credentials, client identifiers and confidential field data.
A minimal synthetic or permitted catalog sample (SPE1 or SPE9 first) is best; share commands and redacted logs,
not third-party raw data. See [reproducibility](docs/reproducibility.md) and [data and licensing](docs/data-and-licensing.md).

ARSNT is not affiliated with OPM, Equinor or Anthropic: questions about OPM Flow, NeqSim, ResInsight or Claude
Code themselves belong with those projects.
