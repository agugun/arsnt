## Studio terminals and ResInsight

Check that claude, codex or agy is available inside Studio’s environment. For terminal reuse, check tmux ls, the workspace and the active client. If the client exited, start a fresh session. For an authentication or quota refusal, check the same client directly before retrying. Review the project ID in the prompt preview.

For ResInsight, select the Study and confirm that the grid, initial state or run exists. Remaster disables Study launch actions. Check the version, deck or run ID, the configured viewer executable and the launch log if the viewer exits. If it stays open, verify the selected case and date in the viewer before interpreting any values.

If setup repeats the question, choose an option explicitly. Choose 2 alone for command line only. For unattended setup use CLIENT=none on Ubuntu, -Client none on Windows or --client none with arsnt workspace create. A new command-line workspace has no .mcp.json or .claude directory. Run arsnt doctor to check the installation. To add agents, run arsnt workspace update --client claude. Substitute codex or antigravity as needed. The Copilot guidance below applies to existing configurations.

| Message | Meaning | What to do |
|----|----|----|
| `arsnt setup: Gemini CLI isn't supported` | Gemini CLI no longer takes a personal Google sign-in ("no longer supported for Gemini Code Assist for individuals") | ARSNT has supported --client antigravity since v0.9.0. Use it instead of Gemini CLI. Check the provider's current account and client requirements separately. |
| Codex: no ARSNT tools, or "Untrusted project-local configuration is disabled" | Codex loads a workspace's servers only from a folder you trust | Start `codex` in the workspace and trust it, or run `codex --trust` there once |
| Codex: "The '…' model is not supported when using Codex with a ChatGPT account" | Your own Codex settings (`~/.codex/config.toml`) pick a model your plan can't use | Remove the `model` line there, or pick another model with `/model` |
| Codex: a build stops at its QC notebook and never ends | The workspace-write sandbox can block local sockets required by the Jupyter kernel. | `Run arsnt doctor. arsnt workspace update enables network_access, including outbound connections. Follow your security policy or use a permitted terminal.` |
| Antigravity: an agent says it has no shell to run `arsnt` | An Antigravity agent without a tools list gets only file reading and the servers | `arsnt workspace update`: setup gives each role its tools |
| Antigravity: "no ARSNT install found" on the first command | Antigravity ran it inside its sandbox, which hides the install | Check the installation with arsnt doctor in a normal terminal. If the client asks to run outside its sandbox, review the requested command and grant only the necessary permission if your policy allows. |
| Antigravity, run with `-p`: a tool "was auto-denied" | A run without you can't ask to use a server's tools | Run `agy` in the workspace and allow each server for the project, or pass the rules with `--settings` |
| Copilot: the roles don't appear in Chat's agent list | The folder isn't trusted, or VS Code wasn't restarted after setup | Trust the workspace folder and reload the window |
| An agent says it can't approve | Normal agents cannot approve. Human review is required unless configured auto-approval applies. Do not grant agents reviewer permissions. | Review the exact version and QC report in the human reviewer session or your own terminal (arsnt review). |
| An agent says it can't start a study | No agent starts a study: you do | Run arsnt study init in your terminal. |
