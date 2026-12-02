All four modelers run the same four steps and differ only in domain code.

1. **Read.** In a study, the study data through `arsnt.data.store`, which checks every file against the checksum it was loaded with; outside a study, the files given on the command line. Gaps are listed, and a modeler raises a request to the data manager rather than guessing.
2. **Build and validate.** Deterministic code writes the version through the data server; the kind's validator runs, and errors keep it a draft. Every assumption (correlation, default, extrapolation) goes in `assumptions_json`.
3. **QC.** Fluid, geo and well run a standard Jupyter notebook in a fresh kernel; its HTML export is the version's QC report, and the approval is tied to its sha256. Findings (pass, warn, fail) go to `qc_summary.json` and the version's metrics; investigation notebooks dig into a finding. The res modeler writes a static page for now.
4. **Submit.** The version moves to `qc_ready` for your review, or is approved at once when auto-approve is on.

**Code layout.** One skill per agent (`skills/<agent>/SKILL.md`, copied into the workspace by `arsnt setup`); the logic lives in the `arsnt` package: `fluid/`, `geo/`, `res/`, `well/`, `data/`, `deck/`, `notebooks/`, `validators/`, `servers/`.

**When the agent must stop and ask you:** missing critical data (contacts, Psat, initial pressure), conflicting lab data, a tuning or fit that misses tolerance, or any choice that changes volumes in place.
