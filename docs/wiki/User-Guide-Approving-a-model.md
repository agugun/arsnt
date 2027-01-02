By default, model versions, deck initial states and history-match proposals require review through the designated approval interface. Auto-approve can approve qualifying models and initial states when enabled; these decisions are logged as automated. The terminal confirmation and restricted reviewer tools help prevent agent self-approval, but do not establish an independent identity or security boundary against unrestricted local access.

1.  **When.** The AI tool tells you a model is ready for review, with its QC report and the exact command to run, for example `arsnt review approve geo 3`. Read the report first: open it in your browser, or ask the agent about a finding.

2.  In Studio, open the pending evidence directly from Workflow or select the submitted version in Reviews and open QC & Visualization. Check the evidence and decision bar. Enter the confirmation exactly as shown. To reject, give a reason. If the submission changes, inspect the refreshed evidence before deciding. For the terminal route, open ARSNT from the Windows Start menu or Terminal on Ubuntu, paste the command and press Enter.

3.  **What you see.** The terminal names the model and its QC report, then asks `Type 'approve' to confirm:`. Type `approve` and press Enter. To look and decide in your browser instead, run `arsnt review open geo 3`: the review workbench, with the QC report, your comments with the modeler, and Approve or Reject; you confirm by typing the model's name and version.

4.  **What can stop it.** In the workbench, a comment of yours marked "change" blocks Approve until the modeler has answered it in a new version.

5.  **Afterwards, check Readiness to see which revision the study uses and which task is ready. If you are working with an AI client, tell it that you have approved the revision so it can continue.**

**Rejecting.** `arsnt review reject geo 3 --comment "the OWC is 1600 m, not 1568"`: the modeler builds a new version that answers your comment.

**The other decisions** work the same way, with the command the agent gives you:

| Decision | Command |
|----|----|
| A model version (fluid, geo, res, well) | `arsnt review approve <kind> <id>`, or `reject` |
| A deck's initial state | `arsnt review accept-init <deck id>`, or `reject-init` |
| A history-match proposal | `arsnt review hm accept <proposal>`, or `reject` |

Agents’ normal permissions exclude these decisions. Terminal approval commands require interactive confirmation. These safeguards cannot verify who is typing.
