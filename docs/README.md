# Docs

The published documentation is the [wiki](https://github.com/agugun/arsnt/wiki): the guides of the latest release, updated at each release.

- [User Guide](https://github.com/agugun/arsnt/wiki/User-Guide): the reservoir engineer: what it does, installing, checking the install, using it
  from the terminal and in Claude.
- [Developer Guide](https://github.com/agugun/arsnt/wiki/Developer-Guide): developing and running it: architecture and internals, development setup
  and modes, tests, releases, installation details, monitoring, backup.
- [Troubleshooting](https://github.com/agugun/arsnt/wiki/Troubleshooting): for both: the messages ARSNT gives when it refuses or
  something doesn't work, what each means, and what to do.
- [Test Cases](https://github.com/agugun/arsnt/wiki/Test-Cases): how ARSNT is tested on real open data: each case's process, data
  sources, checks and results, and the engine scenarios.

The guides are written in Claude Docs (private to their owner until shared), and `docs/wiki/` is built from them at
each release (the `publish-docs` skill, [releasing.md](releasing.md)): edit the guides there, not the wiki or
`docs/wiki/`.

- User Guide, working copy: https://claude.ai/artifact/NY3YXVNUeaPvYQz9354zT9
- Developer Guide, working copy: https://claude.ai/artifact/YJTQpNy3WAjp16oEix3enY
- Troubleshooting, working copy: https://claude.ai/artifact/VXCxMWY48BjV9Ks91Gynhq
- Test Cases, working copy: https://claude.ai/artifact/PrccNBZ4Nm9dKjkJGcBKJq

In this repo: [releasing.md](releasing.md) (how a release is made), [design/](design/), [wiki/](wiki/) (the
published pages).
