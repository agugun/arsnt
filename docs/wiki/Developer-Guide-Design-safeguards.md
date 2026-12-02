The workflow's gates and the limits on what agents may do are enforced in code, not left to the agents' instructions.

**Workflow stages to study tasks**

| Stage | Study task | Agent | Gate enforced by |
| --- | --- | --- | --- |
| 1. Prepare data | data | Data manager | Task check: data loaded, no required issue for the modelers |
| 2. Build models | fluid, geo, res (after geo), well | Modelers | Validator on the data server before `qc_ready` |
| 3. Review and approve | (part of each model task) | Reservoir engineer | DB triggers: approval by a person, tied to the QC report's sha256 |
| 4. Build deck | deck | Deck builder | DB trigger: four approved models on one geo version; initialisation gate |
| 5. Run the history period | run, then view | Run agent, results viewer | Task check: run finished and stored |
| 6. History match | match (optional) | History matcher | Engineer accepts the proposal (reviewer only) |
| 7. Confirm the match | match | History matcher | `hm_confirm`: rebuilt run equals the proposal |
| 8. Predict | none yet (a run) | Run agent | None yet |

**AI safeguards.** The design principle "the LLM interprets, code computes" is held by these mechanisms:

| Requirement | Mechanism |
| --- | --- |
| Own profile, own task | Data-server profiles (`PROFILES`, tool lists per profile); agent definitions list only their own servers; a profile acts only on its study task |
| Writes audited | Every data-server write goes to `audit_log` with the profile |
| Request, never invent | `data_issues` and `study_requests`; a blocked task cannot complete; modelers read data only through `arsnt.data.store` |
| Explanations cite sources | Skills instruct agents to name the QC finding, table or file; QC findings carry their item and source. Not enforced in code; checked by agent evaluation |
| No agent approves | DB triggers refuse approvals not written by a person; the reviewer server is never in the agents' `.mcp.json` (doctor fails if it is) |
| Runs without agents | Every agent action has a CLI command (`arsnt study`, `data`, `fluid`, `geo`, `res`, `well`, `deck`, `run`, `hm`, `review`) |
