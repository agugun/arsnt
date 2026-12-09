Every model, every deck's initial state and every history-match proposal waits for your decision, and you make it in a terminal. That is the one step the AI tool can't take for you: typing it yourself proves a person decided, not an agent.

1. **When.** The AI tool tells you a model is ready for review, with its QC report and the exact command to run, for example `arsnt review approve geo 3`. Read the report first: open it in your browser, or ask the agent about a finding.
2. **Open a terminal.** On Windows, **ARSNT** from the Start menu; on Ubuntu, Terminal (Ctrl+Alt+T). Paste the command and press Enter.
3. **What you see.** The terminal names the model and its QC report, then asks `Type 'approve' to confirm:`. Type `approve` and press Enter. To look and decide in your browser instead, run `arsnt review open geo 3`: the review workbench, with the QC report, your comments with the modeler, and Approve or Reject; you confirm by typing the model's name and version.
4. **What can stop it.** In the workbench, a comment of yours marked "change" blocks Approve until the modeler has answered it in a new version.
5. **Afterwards.** Go back to the AI tool and say "approved". The agent sees the new status and carries on.

**Rejecting.** `arsnt review reject geo 3 --comment "the OWC is 1600 m, not 1568"`: the modeler builds a new version that answers your comment.

**The other decisions** work the same way, with the command the agent gives you:

| Decision | Command |
| --- | --- |
| A model version (fluid, geo, res, well) | `arsnt review approve <kind> <id>`, or `reject` |
| A deck's initial state | `arsnt review accept-init <deck id>`, or `reject-init` |
| A history-match proposal | `arsnt review hm accept <proposal>`, or `reject` |
| The hello demo | `arsnt review approve-hello` |

The agents can't approve anything: the command refuses to run without a person typing at the terminal.
