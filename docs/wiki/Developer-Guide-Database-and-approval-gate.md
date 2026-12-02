One SQLite file (`schema_base.sql` plus generated lifecycle triggers, then migrations for the study tables) holds the study board, the study data, every model version, the approvals log, the decks and the runs; the approval gate is enforced by triggers, not by agent behaviour. Version 0.3 needs a fresh database: `arsnt` refuses an older one and says how to create a new one, so no approval is carried over or invented.

**Table groups**

- **Files:** every input and output file, path + sha256.
- **Studies:** `studies`, `study_tasks`, `study_requests`, `study_events` (append-only).
- **Study data:** `data_*` tables (wells, tops, surveys, perforations, controls, production, PVT samples, contacts, geo spec), the file catalog (`data_files`, `data_log_curves`), the deck input (`data_deck`, `data_deck_rows`), and `data_issues`.
- **Fluid:** versions, PVTO, PVDO, PVDG, PVTG, PVTW, DENSITY, RSVD, PBVD.
- **Geo:** versions, properties (constant or file), faults, fault multipliers.
- **Res:** versions (each on one geo version), region arrays and SWATINIT, SWOF, SGOF, ROCK, contacts, aquifers, aquifer connections.
- **Well:** versions, groups, wells, trajectories, completions, events, economic limits, group controls, VFP tables.
- **Review:** `approvals` (append-only log of decisions) and `review_feedback` (comments item by item, with the modeler's answers).
- **Decks and runs:** deck records, their files and passthrough keywords; `runs` and `results`; `audit_log` of every write.
- **History matching:** setups, parameters, jobs, cases and misfits (`hm_*`), and `hm_proposals` with the engineer's decision and the confirming run.

**Lifecycle of every model version:** `draft` → `qc_ready` → `approved` or `rejected`. A `qc_ready` version can go back to `draft` for revision.

**Rules the database enforces**

- New versions start as `draft`; version numbers are assigned automatically.
- `qc_ready` needs validator results and a QC report; from then on the data is frozen.
- Only an approvals record moves a version to `approved` or `rejected`. It names the reviewer and the exact QC report reviewed; a rejection needs a comment.
- Approved and rejected versions cannot be edited or deleted; the approvals log cannot be edited or deleted.
- A deck can only use approved fluid, geo, res and well versions in one unit system, and the res version must be defined on the deck's geo version. Its model references cannot change after creation.
- A well model with IJK completions must name its geo version, and a deck must use that same geo version.

The database cannot verify who the reviewer is, so the `approve` tool must only be reachable by you.
