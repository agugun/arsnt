"""What ARSNT Studio (and any other program driving ARSNT) may rely on: `arsnt contract --json` (#325).

Studio checks `contract` and the database's schema instead of matching version strings. `schema_by` is only the
release that last upgraded the schema (a release with no migration leaves it as it was), so it is reported, never
compared. Bump CONTRACT when anything listed here changes in a way a caller would notice: a command, an option, a JSON
field or exit code, or a column in READS renamed or removed. Adding fields, commands or tables doesn't bump it.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from . import __version__
from .core import db
from .validators.fluid_qc_dataset import SCHEMA_NAME as FLUID_QC_SCHEMA, SCHEMA_VERSION as FLUID_QC_VERSION
from .validators.rock_qc_schema import SCHEMA_NAME as ROCK_QC_SCHEMA, SCHEMA_VERSION as ROCK_QC_VERSION
from .validators.well_qc_schema import SCHEMA_NAME as WELL_QC_SCHEMA, SCHEMA_VERSION as WELL_QC_VERSION
from .validators.sim_qc_dataset import SCHEMA_NAME as SIM_QC_SCHEMA, SCHEMA_VERSION as SIM_QC_VERSION
from .validators.init_qc_dataset import SCHEMA_NAME as INIT_QC_SCHEMA, SCHEMA_VERSION as INIT_QC_VERSION
from .fluid.preflight_transport import (
    REQUEST_SCHEMA as PREFLIGHT_REQUEST, RESPONSE_SCHEMA as PREFLIGHT_RESPONSE,
    SCHEMA_VERSION as PREFLIGHT_VERSION, ARGS as PREFLIGHT_ARGS, FIELDS as PREFLIGHT_FIELDS,
    MAX_REQUEST_BYTES as PREFLIGHT_MAX_BYTES, MAX_INTENTS as PREFLIGHT_MAX_INTENTS,
)
from .fluid.review_transport import SUMMARY_SCHEMA, EVIDENCE_SCHEMA, SCHEMA_VERSION as FLUID_REVIEW_VERSION

from .fluid.review_receipt_transport import (
    RECEIPT_SCHEMA, SCHEMA_VERSION as RECEIPT_VERSION, ARGS as RECEIPT_ARGS, FIELDS as RECEIPT_FIELDS,
)

from .fluid.auto_review_transport import (
    SCHEMA as AUTO_REVIEW_SCHEMA, VERSION as AUTO_REVIEW_VERSION,
    ARGS as AUTO_REVIEW_ARGS, FIELDS as AUTO_REVIEW_FIELDS,
    STATUS_SCHEMA as AUTO_QC_STATUS_SCHEMA, STATUS_FIELDS as AUTO_QC_STATUS_FIELDS,
    RETRY_SCHEMA as AUTO_QC_RETRY_SCHEMA, RETRY_ARGS as AUTO_QC_RETRY_ARGS, RETRY_FIELDS as AUTO_QC_RETRY_FIELDS,
)

from .core.readiness import FIELDS as READINESS_FIELDS
from .core.studies import ADOPTION_FIELDS, ADOPTION_SCHEMA
from .core import auto_qc as AUTO_QC

CONTRACT = 1

# The tables and columns Studio's read-only board reads directly (each one is checked on a fresh database by
# tests/test_contract.py). {kind}_models and {kind}_model_versions are there for every model kind.
_MODEL_TABLES = {f"{k}_models": ["id", "name"] for k in ("fluid", "geo", "res", "well")} | {
    f"{k}_model_versions": ["id", f"{k}_model_id", "version", "status", "qc_report_file_id", "qc_ready_at"]
    for k in ("fluid", "geo", "res", "well")}
READS = {
    "arsnt_meta": ["key", "value"],
    "studies": ["id", "name", "status", "folder", "requirement", "spec_json"],
    "study_tasks": ["id", "study_id", "task", "status", "depends_on", "note", "result_json"],
    "study_requests": ["id", "study_id", "from_task", "to_task", "kind", "message", "status", "resolution",
                       "created_at", "resolved_at"],
    "study_events": ["id", "study_id", "at", "task", "event", "actor", "detail"],
    "review_feedback": ["id", "model_kind", "model_name", "version_id", "item", "comment", "severity", "status",
                        "reviewer", "created_at", "response"],
    "review_messages": ["id", "feedback_id", "author", "author_role", "kind", "body", "created_at"],
    "decks": ["id", "name", "status", "deck_file_id", "fluid_version_id", "geo_version_id", "res_version_id",
              "well_version_id"],
    "files": ["id", "path", "sha256", "size_bytes"],
    "runs": ["id", "deck_id", "status", "out_dir", "log_path", "smspec_path"],
    "init_reviews": ["deck_id"],
    "hm_studies": ["id", "study", "deck_id"],
    "hm_proposals": ["hm_id", "confirm_run_id"],
    "scenarios": ["study_id", "deck_id"],
    **_MODEL_TABLES,
}

_DONE = {"0": "done", "1": "refused or failed, the reason on stderr"}
# The commands Studio runs: their arguments, whether they print JSON (and the fields it can count on), exit codes.
COMMANDS = {
    "contract": {"args": "[--json]", "json": ["arsnt", "contract", "schema", "workspace"],
                 "exit": {"0": "no workspace, or its database is current",
                          "2": "the workspace's database needs attention (workspace.state, workspace.message)"}},
    "data show": {"args": "<study> --json", "json": ["ready", "issues", "datasets", "all_ready"],
                  "exit": {"0": "every modeler ready", "2": "not every modeler ready (still a valid result)"}},
    "data check": {"args": "<study> --json", "json": ["ready", "issues", "datasets", "all_ready", "loaded"],
                   "exit": {"0": "every modeler ready", "2": "not every modeler ready (still a valid result)"}},
    "data load": {"args": "<study> --complete", "json": None, "exit": _DONE},
    # each component and the reservoir case in engineering terms, read only (#660; docs/studio-contract.md)
    "study readiness": {"args": "<study> --json", "json": list(READINESS_FIELDS), "exit": _DONE},
    "study build": {"args": "<fluid|geo|res|well|deck> <study> --complete", "json": None, "exit": _DONE},
    "study run": {"args": "<study>", "json": None, "exit": _DONE},
    "study report": {"args": "<study>", "json": None, "exit": _DONE},
    "study task": {"args": "<study> <task> reopen", "json": None, "exit": _DONE},
    "study adopt": {"args": "<study> <fluid|geo|res|well> <version_id> --json "
                             "[--expected-study-id ID --expected-adopted-version ID --expected-task-status STATUS]",
                    "json": list(ADOPTION_FIELDS),
                    "dataset_schema": {"name": ADOPTION_SCHEMA, "version": 1},
                    "exit": {"0": "adopted: the study uses the version; its deck and run wait for it again",
                             "1": "not adopted (not approved, already adopted, its task can't take it now, or expected values conflict); the "
                                  "reason on stderr, nothing changed"}},
    "review comment": {"args": "<kind> <version_id> <text> [--item ITEM] [--severity change|question|note]",
                       "json": None, "exit": _DONE},
    "review thread": {"args": "<feedback_id> --reply <text>", "json": None, "exit": _DONE},
    "fluid qc-data": {"args": "<version_id> --json",
                      "json": ["schema", "revision", "stored_source_fingerprint", "tables", "rule_catalog",
                               "outcomes", "counts", "laboratory_matching", "scope_gaps", "engineering_eligibility"],
                      "dataset_schema": {"name": FLUID_QC_SCHEMA, "version": FLUID_QC_VERSION},
                      "exit": {"0": "read-only dataset (including failed checks or unavailable lab evidence)",
                               "1": "refused or failed, the reason on stderr"}},
    "fluid auto-review": {"args": AUTO_REVIEW_ARGS, "json": list(AUTO_REVIEW_FIELDS),
                          "dataset_schema": {"name": AUTO_REVIEW_SCHEMA, "version": AUTO_REVIEW_VERSION},
                          "exit": {"0": "read-only submission evidence discovery, not acceptance",
                                   "1": "refused or failed, reason on stderr"}},
    "fluid auto-qc-status": {"args": AUTO_REVIEW_ARGS, "json": list(AUTO_QC_STATUS_FIELDS),
                             "dataset_schema": {"name": AUTO_QC_STATUS_SCHEMA, "version": AUTO_REVIEW_VERSION},
                             "exit": {"0": "read-only capture lifecycle, not acceptance",
                                      "1": "refused or failed, reason on stderr"}},
    "fluid retry-auto-qc": {"args": AUTO_QC_RETRY_ARGS, "json": list(AUTO_QC_RETRY_FIELDS),
                            "dataset_schema": {"name": AUTO_QC_RETRY_SCHEMA, "version": AUTO_REVIEW_VERSION},
                            "exit": {"0": "captured exact current submission, not acceptance",
                                     "1": "refused or failed, reason on stderr"}},
    "geo auto-qc-status": {"args": AUTO_QC.STATUS_ARGS, "json": list(AUTO_QC.STATUS_FIELDS),
                       "dataset_schema": {"name": AUTO_QC.STATUS_SCHEMA, "version": AUTO_QC.SCHEMA_VERSION},
                       "exit": {"0": "read-only automatic QC capture of the submission (#669), not acceptance",
                                "1": "refused or failed, reason on stderr"}},
    "geo retry-auto-qc": {"args": AUTO_QC.RETRY_ARGS, "json": list(AUTO_QC.RETRY_FIELDS),
                      "dataset_schema": {"name": AUTO_QC.RETRY_SCHEMA, "version": AUTO_QC.SCHEMA_VERSION},
                      "exit": {"0": "captured the exact current submission's QC, not acceptance",
                               "1": "refused, or not captured (recorded as failed), reason on stderr"}},
    "res auto-qc-status": {"args": AUTO_QC.STATUS_ARGS, "json": list(AUTO_QC.STATUS_FIELDS),
                       "dataset_schema": {"name": AUTO_QC.STATUS_SCHEMA, "version": AUTO_QC.SCHEMA_VERSION},
                       "exit": {"0": "read-only automatic QC capture of the submission (#669), not acceptance",
                                "1": "refused or failed, reason on stderr"}},
    "res retry-auto-qc": {"args": AUTO_QC.RETRY_ARGS, "json": list(AUTO_QC.RETRY_FIELDS),
                      "dataset_schema": {"name": AUTO_QC.RETRY_SCHEMA, "version": AUTO_QC.SCHEMA_VERSION},
                      "exit": {"0": "captured the exact current submission's QC, not acceptance",
                               "1": "refused, or not captured (recorded as failed), reason on stderr"}},
    "well auto-qc-status": {"args": AUTO_QC.STATUS_ARGS, "json": list(AUTO_QC.STATUS_FIELDS),
                       "dataset_schema": {"name": AUTO_QC.STATUS_SCHEMA, "version": AUTO_QC.SCHEMA_VERSION},
                       "exit": {"0": "read-only automatic QC capture of the submission (#669), not acceptance",
                                "1": "refused or failed, reason on stderr"}},
    "well retry-auto-qc": {"args": AUTO_QC.RETRY_ARGS, "json": list(AUTO_QC.RETRY_FIELDS),
                      "dataset_schema": {"name": AUTO_QC.RETRY_SCHEMA, "version": AUTO_QC.SCHEMA_VERSION},
                      "exit": {"0": "captured the exact current submission's QC, not acceptance",
                               "1": "refused, or not captured (recorded as failed), reason on stderr"}},
    "fluid review-preflight": {"args": PREFLIGHT_ARGS, "json": list(PREFLIGHT_FIELDS),
                               "request_schema": {"name": PREFLIGHT_REQUEST, "version": PREFLIGHT_VERSION},
                               "dataset_schema": {"name": PREFLIGHT_RESPONSE, "version": PREFLIGHT_VERSION},
                               "max_request_bytes": PREFLIGHT_MAX_BYTES, "max_intents": PREFLIGHT_MAX_INTENTS,
                               "exit": {"0": "read-only draft preflight, including unresolved blockers; not approval",
                                        "1": "refused or failed; reason on stderr"}},
    "fluid review-data": {"args": "<version_id> --review-id ID --json",
                          "json": ["schema", "inventory", "inventory_sha256"],
                          "dataset_schema": {"name": SUMMARY_SCHEMA, "version": FLUID_REVIEW_VERSION},
                          "exit": {"0": "read-only draft findings (including failures or unavailable diagnostics)",
                                   "1": "refused or failed, the reason on stderr"}},
    "fluid review-evidence": {"args": "<version_id> --review-id ID --scope SCOPE --inventory-sha256 SHA256 --json",
                              "json": ["schema", "version_id", "review_id", "revision_sha256",
                                       "inventory_sha256", "engineering_acceptance", "evidence"],
                              "dataset_schema": {"name": EVIDENCE_SCHEMA, "version": FLUID_REVIEW_VERSION},
                              "exit": {"0": "exact selected-scope evidence for the requested inventory",
                                       "1": "refused or failed, including changed inventory; reason on stderr"}},
    "fluid review-register": {"args": RECEIPT_ARGS, "json": list(RECEIPT_FIELDS),
                              "dataset_schema": {"name": RECEIPT_SCHEMA, "version": RECEIPT_VERSION},
                              "exit": {"0": "draft evidence receipt registered or exact fresh retry (writes receipt only)",
                                       "1": "refused or failed; reason on stderr"}},
    "fluid review-receipt": {"args": RECEIPT_ARGS, "json": list(RECEIPT_FIELDS),
                             "dataset_schema": {"name": RECEIPT_SCHEMA, "version": RECEIPT_VERSION},
                             "exit": {"0": "verified historical receipt, read-only, current sources not checked",
                                      "1": "refused or failed; reason on stderr"}},
    "res qc-data": {"args": "<version_id> --json",
                    "json": ["schema", "revision", "saturation_family", "grid_cells", "region_sources",
                             "rocknum_rock_evidence", "derived_end_points", "simulator_endpoints", "rock_pore_volume",
                             "rock_record_selection_qc", "rock_table_origin", "stored_source_fingerprint", "tables",
                             "rule_catalog", "outcomes", "counts", "scope_gaps", "engineering_eligibility"],
                    "dataset_schema": {"name": ROCK_QC_SCHEMA, "version": ROCK_QC_VERSION},
                    "exit": {"0": "read-only dataset (including failed checks or unavailable region arrays)",
                             "1": "refused or failed, the reason on stderr"}},
    "well qc-data": {"args": "<version_id> --json",
                     "json": ["schema", "revision", "stored_source_fingerprint", "tables", "well_summaries",
                              "well_checks", "qc_summary", "counts", "scope_gaps", "engineering_eligibility"],
                     "dataset_schema": {"name": WELL_QC_SCHEMA, "version": WELL_QC_VERSION},
                     "exit": {"0": "read-only dataset (including unavailable trajectories, history, or QC summary)",
                              "1": "refused or failed, the reason on stderr"}},
    "results qc-data": {"args": "<run_id> --json",
                        "json": ["schema", "run", "deck", "stored_source_fingerprint", "summary_vectors",
                                 "series", "summary_checks", "material_balance", "operational_controls",
                                 "history_alignment", "log_diagnostics", "numerical_diagnostics",
                                 "output_artifacts", "counts", "scope_gaps", "execution_vs_qc"],
                        "dataset_schema": {"name": SIM_QC_SCHEMA, "version": SIM_QC_VERSION},
                        "exit": {"0": "read-only simulation run dataset (including failed/partial runs or unavailable logs)",
                                 "1": "refused or failed, the reason on stderr"}},
    # a run's restart state (#546): without --step, steps [{index, date, elapsed_days, keywords}] and geo (#550:
    # deck_id, and geo {geo_version_id, model_name, version, dims, run_dims, same_dims, actnum_source, geometry
    # "not compared", actnum {counts, cells listed up to 1000 per kind, listed_up_to, same}} or null with reason);
    # with a slice,
    # step, keyword, unit (Eclipse convention, or null with reason), slice {axis, index, rows, columns, shape},
    # values (rows x columns, inactive cells null), stats {min, max, count, inactive, non_finite} and connections
    # (#558: the step's well connections in the slice, from ZWEL, IWEL and ICON, each {well, i, j, k, status,
    # status_label}; [] with no wells; null with connections_reason where not read exactly; connections_note for
    # local grids). #573: the listing's regions (the run's INIT NUM keywords, each {keyword, values [{value, cells}]};
    # null with regions_reason) and files.INIT; a slice with --region NAME=N gives region {keyword, value,
    # cells_in_slice}, stats.outside_region, the cells outside it null, and files.INIT. #578: the listing's geo.qc
    # (where the dims match): the geo version's warn and fail QC findings naming cells or layers, each {area, check,
    # status, detail, cells {count, ijk, truncated}, layers}, with file and findings_total; null with qc_reason.
    # The args string stays as
    # #546 declared it: Studio checks it exactly, and finds --region from the listing's regions field
    "results state": {"args": "<run_id> --json [--step N --kw NAME (--layer K | --row J | --column I)]",
                      "json": ["run", "files", "grid", "unit_system"],
                      "exit": {"0": "the listing, or the slice asked for",
                               "1": "refused or failed (no restart file, grid mismatch, step or keyword not "
                                    "written, slice outside the grid, region not in the run's INIT file), the "
                                    "reason on stderr"}},
    "deck qc-data": {"args": "<deck_id> --json",
                     "json": ["schema", "deck", "components", "stored_source_fingerprint", "init_view",
                              "fip_reconciliation", "independent_fip", "depth_profiles",
                              "saturation_distributions", "region_references", "table_coverage",
                              "completions", "deck_checks", "init_review", "counts",
                              "scope_gaps", "acceptance_gate"],
                     "dataset_schema": {"name": INIT_QC_SCHEMA, "version": INIT_QC_VERSION},
                     "exit": {"0": "read-only initialization/FIP dataset (including missing init_view or stale acceptance)",
                              "1": "refused or failed, the reason on stderr"}},
    # #747: results state's reader on the initialization view's files, report step 0 only: the listing adds steps (one),
    # regions, geo, view_current and view_not_current_reason; a slice adds step, keyword, unit, slice, values, stats
    "deck init-state": {"args": "<deck_id> --json [--kw NAME (--layer K | --row J | --column I) [--region NAME=N]]",
                        "json": ["deck", "view_sha256", "files", "grid", "unit_system"],
                        "exit": {"0": "the listing (also of a view no longer the deck's, which it says), or the slice",
                                 "1": "refused or failed (no initialization view, its files missing, keyword not "
                                      "written, slice outside the grid, region not in its INIT file, view made again "
                                      "meanwhile), the reason on stderr"}},
    # #757: #608's fluids in place and #618's region numbers over the view's cells, per stored zone and per K layer
    "deck init-zones": {"args": "<deck_id> --json",
                        "json": ["deck", "view_sha256", "view_current", "view_not_current_reason", "grid",
                                 "unit_system", "geo_version_id", "basis", "components", "region_arrays", "zones",
                                 "layers"],
                        "exit": {"0": "the rows by layer, and by zone or why there are none (also of a view no longer "
                                      "the deck's, which it says)",
                                 "1": "refused or failed (no initialization view, one without Flow's pore volume, its "
                                      "files missing, view made again meanwhile), the reason on stderr"}},
    # #766: cells above the stored OWC with SWAT above SWCR, per EQLNUM region and in #609's depth bins; not judged
    "deck init-mobile-water": {"args": "<deck_id> --json",
                               "json": ["deck", "view_sha256", "view_current", "view_not_current_reason", "grid",
                                        "unit_system", "units", "pore_volume", "endpoint_scaling", "swcr_source",
                                        "saturation_tolerance", "judged", "note", "regions"],
                               "exit": {"0": "one row per region, evaluated or why not (also of a view no longer the "
                                             "deck's, which it says)",
                                        "1": "refused or failed (no initialization view, its files missing, view "
                                             "made again meanwhile), the reason on stderr"}},
    "review readiness": {"args": "<kind> <version_id> [--qc-report FILE_ID] [--submitted QC_READY_AT] --json",
                         "json": ["kind", "version_id", "model_name", "version", "status", "qc_ready_at",
                                  "qc_report", "open_change_comments", "qc_findings", "recorded_decision",
                                  "legacy_review",
                                  "engineering_acceptance"],
                         "exit": {"0": "readiness snapshot (including blocked versions)",
                                  "1": "refused or failed, the reason on stderr"}},
    # --qc-report/--submitted and --view-sha256: what the engineer was shown; refused if it changed (#339)
    "review approve": {"args": "<kind> <version_id> [--comment TEXT] [--qc-report FILE_ID] [--submitted QC_READY_AT] "
                               "[--justify FINDING TEXT]...",
                       "json": None, "exit": _DONE},
    # each --model a version: REPORT SUBMITTED what the engineer was shown; one refused, none approved (#814)
    "review approve-together": {"args": "--model KIND ID [REPORT SUBMITTED] --model ... [--comment TEXT] "
                                        "[--justify FINDING TEXT]...",
                                "json": None, "exit": _DONE},
    "review reject": {"args": "<kind> <version_id> --comment TEXT [--qc-report FILE_ID] [--submitted QC_READY_AT]",
                      "json": None, "exit": _DONE},
    "review accept-init": {"args": "<deck_id> [--comment TEXT] [--view-sha256 SHA256]", "json": None, "exit": _DONE},
    "review reject-init": {"args": "<deck_id> --comment TEXT [--view-sha256 SHA256]", "json": None, "exit": _DONE},
    # what waits for review (#347; docs/studio-contract.md): versions {kind, version_id, model_name, version,
    # qc_ready_at, qc_report}, decks {id, name, created_at, since, was, decidable, next}: since and was null with no
    # decision yet; decidable whether a decision would be recorded now, next what to do (#349)
    "review list": {"args": "--json", "json": ["versions", "decks"], "exit": {"0": "done"}},
    "review open": {"args": "<kind> <version_id> --no-open --port 0 --json",
                    "json": ["url", "port", "kind", "version_id", "can_decide"],
                    "exit": {"0": "stopped (the JSON line comes first, then the server runs until stopped)",
                             "1": "refused, the reason on stderr"}},
    "results open": {"args": "--study NAME | --run ID | --deck ID --init | --geo ID [--dry-run] [--json]",
                     "json": ["ok", "spoken_summary"],
                     "exit": {"0": "ResInsight started (ok true: command, case, pid); with --dry-run nothing starts "
                                   "and nothing is built (ok true: command, case; built true for --deck/--geo)",
                              "2": "nothing to open, or no ResInsight or display (ok false); with --dry-run, a "
                                   "--deck/--geo view not made yet or out of date (ok false, built false)"}},
    # Remaster (#355; docs/studio-contract.md): stages {name, status: done|failed|skipped|unavailable, depends_on,
    # reason, evidence}, outputs {raw, package, datasets, report}; never opens the workspace's database or a study
    # comparison {verdict: match|differs|incomplete|not_run|not_recorded, checks, reason?} (#393): apart from the
    # stages, which say only what ran
    "remaster run": {"args": "<deck> --name NAME [--rebuild] --json",
                     "json": ["ok", "type", "id", "name", "root", "status", "source", "stages", "comparison",
                              "outputs", "viewers"],
                     "exit": {"0": "every stage done, skipped or unavailable",
                              "2": "a stage failed (the JSON on stdout, written to the Remaster's folder too), or "
                                   "refused before any stage (nothing on stdout, the reason on stderr)"}},
    "remaster status": {"args": "<name> --json",
                        "json": ["ok", "type", "id", "name", "root", "status", "source", "stages", "comparison",
                                 "outputs", "viewers"],
                        "exit": {"0": "its last run had no failed stage",
                                 "2": "a stage failed (the JSON on stdout), or no such Remaster (nothing on stdout, "
                                      "the reason on stderr)"}},
    "remaster list": {"args": "--json", "json": ["remasters"], "exit": {"0": "done"}},
    "remaster remove": {"args": "<name> --json", "json": ["ok", "removed", "id"],
                        "exit": {"0": "removed", "2": "no such Remaster (the reason on stderr)"}},
    # every study and Remaster: {type: study|remaster, id, name, root, status}
    "projects": {"args": "--json", "json": ["projects"], "exit": _DONE},
}
# The review workbench's local API (review open's url), every call with the session token from its fragment.
REVIEW_API = ["GET /api/meta", "GET /api/comments", "GET /api/diff", "POST /api/view", "POST /api/locate",
              "POST /api/comments", "POST /api/messages", "POST /api/decide"]


def database_state(path: Path, config: Path | None = None) -> dict:
    """The database's schema as Studio needs to know it, read only: never upgraded, never created."""
    path = Path(path)
    s = {"database": str(path), "schema": None, "schema_by": None, "pending": [], "state": "", "message": ""}
    on = f" --config {config}" if config else ""
    if db.missing(path):                         # an empty file too: what an earlier crash left (#383)
        s.update(state="missing", message=f"No database at {path}: run `arsnt{on} init-db`, or `arsnt setup` for "
                                          "a new workspace.")
        return s
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            con.execute("PRAGMA query_only = ON")
            have = con.execute("PRAGMA user_version").fetchone()[0]
            s.update(schema=have, schema_by=db._meta(con, "schema_by"), pending=db.pending(con))
            old = (con.execute("SELECT 1 FROM sqlite_master WHERE name = 'decks'").fetchone() and
                   not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'res_model_versions'").fetchone())
        finally:
            con.close()
    except sqlite3.Error as e:
        s.update(state="unreadable", message=f"Couldn't read {path}: {e}. Check that it is an ARSNT database on a "
                                             "local disk, readable by you, and not locked by another program.")
        return s
    if old:
        s.update(state="unsupported", message=f"{path} was created before ARSNT 0.3 and can't be upgraded: move it "
                                              f"aside and run `arsnt{on} init-db`, then rebuild the studies.")
    elif have > db.schema_version():
        by = s["schema_by"] or "a later release"
        s.update(state="newer", message=f"{path} was upgraded by ARSNT {by} (schema {have}); this is ARSNT "
                                        f"{__version__} (schema {db.schema_version()}). Install ARSNT {by} or "
                                        "later, or restore the backup made before that upgrade "
                                        "(in ~/.local/share/arsnt/backups).")
    elif s["pending"] or have < db.schema_version():
        s.update(state="upgrade", message=f"{path} is at schema {have}; ARSNT {__version__} upgrades it to schema "
                                          f"{db.schema_version()} the next time it opens it, backing it up first. "
                                          f"To do it now: `arsnt{on} study list`.")
    else:
        s.update(state="current", message=f"{path} is at schema {have}, the schema of ARSNT {__version__}.")
    return s


def describe(cfg=None, config: Path | None = None) -> dict:
    """The contract, and with a workspace's config, the state of its database."""
    from .cli import _version_line
    return {"arsnt": __version__, "version_line": _version_line(), "contract": CONTRACT,
            "schema": db.schema_version(), "commands": COMMANDS, "review_api": REVIEW_API, "reads": READS,
            "workspace": None if cfg is None else {"config": str(config) if config else None,
                                                   **database_state(cfg.database, config)}}
