With GitHub Copilot, Codex CLI or Antigravity CLI (`arsnt workspace create --client …`, see AI tools in the User Guide), these come up; `arsnt doctor` checks each tool's files.

| Message | Meaning | What to do |
| --- | --- | --- |
| `arsnt setup: Gemini CLI isn't supported` | Gemini CLI no longer takes a personal Google sign-in ("no longer supported for Gemini Code Assist for individuals") | Use `--client antigravity`: Antigravity CLI replaced it for personal accounts |
| Codex: no ARSNT tools, or "Untrusted project-local configuration is disabled" | Codex loads a workspace's servers only from a folder you trust | Start `codex` in the workspace and trust it, or run `codex --trust` there once |
| Codex: "The '…' model is not supported when using Codex with a ChatGPT account" | Your own Codex settings (`~/.codex/config.toml`) pick a model your plan can't use | Remove the `model` line there, or pick another model with `/model` |
| Codex: a build stops at its QC notebook and never ends | Codex's sandbox blocks the network the notebook's kernel needs | `arsnt workspace update` (setup turns `network_access` on for the workspace); `arsnt doctor` warns while it is off |
| Antigravity: an agent says it has no shell to run `arsnt` | An Antigravity agent without a tools list gets only file reading and the servers | `arsnt workspace update`: setup gives each role its tools |
| Antigravity: "no ARSNT install found" on the first command | Antigravity ran it inside its sandbox, which hides the install | Nothing: it runs it again outside the sandbox, asking you first |
| Antigravity, run with `-p`: a tool "was auto-denied" | A run without you can't ask to use a server's tools | Run `agy` in the workspace and allow each server for the project, or pass the rules with `--settings` |
| Copilot: the roles don't appear in Chat's agent list | The folder isn't trusted, or VS Code wasn't restarted after setup | Trust the workspace folder and reload the window |
| An agent says it can't approve | No agent can: approving needs you | Approve in your own session with the reviewer server, or with `arsnt review` in a terminal |
| An agent says it can't start a study | No agent starts a study: you do | Run the `arsnt study init` command it gives you in your terminal |
