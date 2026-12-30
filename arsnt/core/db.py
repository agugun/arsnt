"""SQLite access shared by all servers."""
from __future__ import annotations

import sqlite3
import sys
from contextlib import contextmanager
from importlib import resources
from pathlib import Path

from .. import __version__
from .errors import ToolError


def schema_sql() -> str:
    return resources.files("arsnt.core").joinpath("schema.sql").read_text()


def missing(path: str | Path) -> bool:
    """No database at path: no file, or an empty one (what SQLite leaves where it was asked to open nothing)."""
    p = Path(path)
    return not p.is_file() or p.stat().st_size == 0


def connect(path: str | Path, *, upgrade: bool = True, create: bool = False) -> sqlite3.Connection:
    """Open the database; one made by an earlier release is upgraded first (backed up, then migrated in one
    transaction: all or nothing), and one made by a later release is refused (#157). A missing one is refused, and
    no file is made for it (#383): only init_db creates a database (create=True)."""
    if not create and str(path) != ":memory:" and missing(path):
        raise MissingDatabaseError(f"No ARSNT database at {path} (the file is missing or empty): run `arsnt init-db` "
                                   "with this workspace's config, or `arsnt setup` for a new workspace, or check "
                                   "the database path in arsnt.toml. Nothing was created.")
    con = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)  # autocommit; callers serialize access
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 5000")
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'decks'").fetchone():
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'res_model_versions'").fetchone():
            con.close()
            raise OldSchemaError(
                f"{path} was created before 0.3 (no reservoir-engineering models: SCAL, rock, contacts and regions "
                "moved from the geo model to the res model). Create a fresh database: move this one aside and run "
                "`arsnt init-db` (or `arsnt setup <workspace>` for a new workspace), then rebuild the studies.")
        try:
            _check_not_newer(con, path)
            if upgrade:
                migrate(con, backup_of=Path(path))
        except Exception:
            con.close()
            raise
    return con


class OldSchemaError(RuntimeError):
    """The database predates the current schema and can't be upgraded in place."""


class NewerSchemaError(ToolError):
    """The database was upgraded by a later ARSNT: this one doesn't know its tables, so it never opens it."""
    def __init__(self, message: str):
        super().__init__("newer_database", message)


class MissingDatabaseError(ToolError):
    """No database where the workspace says: refused rather than created, so a mistaken path is never an empty
    workspace (#383)."""
    def __init__(self, message: str):
        super().__init__("missing_database", message)


class MigrationError(ToolError):
    """A migration failed: the database was left as it was, and the backup made before it is named."""
    def __init__(self, message: str):
        super().__init__("migration_failed", message)


files_tbl_sql = """        CREATE TABLE data_files (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        file_id INTEGER NOT NULL REFERENCES files(id), format TEXT NOT NULL, category TEXT NOT NULL,
        path TEXT NOT NULL, original TEXT NOT NULL, well_name TEXT, sha256 TEXT NOT NULL, size_bytes INTEGER,
        mtime REAL, meta_json TEXT, status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','changed','missing')),
        loaded_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (study_id, path));
"""
curves_sql = """        CREATE TABLE data_log_curves (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        data_file_id INTEGER NOT NULL REFERENCES data_files(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        mnemonic TEXT NOT NULL, unit TEXT, description TEXT, samples INTEGER, top REAL, base REAL,
        min REAL, mean REAL, max REAL, UNIQUE (data_file_id, mnemonic));
        CREATE INDEX idx_data_log_curves ON data_log_curves(study_id, well_name, mnemonic);
"""


def _res_locks(*tables: str) -> str:
    """The lock triggers tools/gen_triggers.py makes for a res child table, for tables a migration adds."""
    lock = "(SELECT status FROM res_model_versions WHERE id = {r}.version_id) IN ('qc_ready','approved','rejected')"
    return "".join(f"CREATE TRIGGER lock_{t}_{op.lower()} BEFORE {op} ON {t} WHEN {lock.format(r=row)}\n"
                   f"BEGIN SELECT RAISE(ABORT, '{t}: res version is not draft; data is frozen'); END;\n"
                   for t in tables for op, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")))


MIGRATIONS = [
    # (name, SQL) applied in order if the object is missing; keeps older databases current
    ("runs", """CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY, deck_id INTEGER NOT NULL REFERENCES decks(id),
        status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','stored')),
        engine TEXT, out_dir TEXT NOT NULL, pid INTEGER, returncode INTEGER, log_path TEXT, smspec_path TEXT,
        note TEXT, started_at TEXT, finished_at TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE IF NOT EXISTS results (run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
        vector TEXT NOT NULL, time_days REAL NOT NULL, value REAL NOT NULL, PRIMARY KEY (run_id, vector, time_days));
        CREATE INDEX IF NOT EXISTS idx_runs_deck ON runs(deck_id);"""),
    # Studies (v0.2): the shared board agents coordinate through. A study's tasks form a fixed chain
    # data -> fluid, geo -> res, well -> deck -> run -> view; requests carry 'data missing / needs work' back and forth.
    ("studies", """CREATE TABLE studies (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE CHECK (name GLOB '[A-Za-z0-9_-]*' AND length(name) > 0),
        requirement TEXT NOT NULL, spec_json TEXT NOT NULL, folder TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','complete','cancelled')),
        created_by TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE study_tasks (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        task TEXT NOT NULL CHECK (task IN ('data','fluid','geo','res','well','deck','run','view','match')),
        status TEXT NOT NULL DEFAULT 'waiting'
          CHECK (status IN ('waiting','ready','in_progress','blocked','done','failed')),
        depends_on TEXT NOT NULL DEFAULT '', result_json TEXT, note TEXT,
        updated_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (study_id, task));
        CREATE TABLE study_requests (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        from_task TEXT NOT NULL, to_task TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('missing_data','improve_data','question','match')),
        message TEXT NOT NULL CHECK (length(trim(message)) > 0),
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
        resolution TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')), resolved_at TEXT,
        CHECK (status = 'open' OR (resolution IS NOT NULL AND length(trim(resolution)) > 0)));
        CREATE TABLE study_events (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        task TEXT, event TEXT NOT NULL, detail TEXT, actor TEXT, at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TRIGGER study_events_no_update BEFORE UPDATE ON study_events
        BEGIN SELECT RAISE(ABORT, 'study_events is append-only'); END;
        CREATE TRIGGER study_events_no_delete BEFORE DELETE ON study_events
        WHEN (SELECT COUNT(*) FROM studies WHERE id = OLD.study_id) > 0
        BEGIN SELECT RAISE(ABORT, 'study_events is append-only'); END;"""),
    # Study data (v0.2): the data manager files every source from the inbox into <study>/data/ as it came, and
    # converts the tabular data into these tables; the modelers read them (through arsnt.data.store) for their
    # analysis and build from them. Each row points at the source (file and sheet) it came from. File-native data
    # (LAS, SEG-Y, surfaces, documents ...) stays a file: data_files is its catalog, data_log_curves describes
    # each LAS curve (with statistics). A reload replaces a study's rows. Names follow the modelers' columns.
    ("data_sources", """CREATE TABLE data_sources (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        file_id INTEGER REFERENCES files(id), path TEXT NOT NULL, label TEXT NOT NULL, dataset TEXT NOT NULL,
        rows INTEGER, loaded_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE data_wells (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        well_type TEXT, phase TEXT, group_name TEXT, x REAL, y REAL, ref_depth REAL, i INTEGER, j INTEGER,
        UNIQUE (study_id, well_name));
        CREATE TABLE data_tops (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        surface TEXT NOT NULL, x REAL NOT NULL, y REAL NOT NULL, tvd REAL NOT NULL,
        UNIQUE (study_id, well_name, surface));
        CREATE TABLE data_surveys (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        md REAL NOT NULL, x REAL, y REAL, tvd REAL, inc REAL, azi REAL, x0 REAL, y0 REAL);
        CREATE TABLE data_files (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        file_id INTEGER NOT NULL REFERENCES files(id), format TEXT NOT NULL, category TEXT NOT NULL,
        path TEXT NOT NULL, original TEXT NOT NULL, well_name TEXT, sha256 TEXT NOT NULL, size_bytes INTEGER,
        mtime REAL, meta_json TEXT, status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','changed','missing')),
        loaded_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (study_id, path));
        CREATE TABLE data_log_curves (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        data_file_id INTEGER NOT NULL REFERENCES data_files(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        mnemonic TEXT NOT NULL, unit TEXT, description TEXT, samples INTEGER, top REAL, base REAL,
        min REAL, mean REAL, max REAL, UNIQUE (data_file_id, mnemonic));
        CREATE INDEX idx_data_log_curves ON data_log_curves(study_id, well_name, mnemonic);
        CREATE TABLE data_perforations (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        date TEXT NOT NULL, top_md REAL NOT NULL, bottom_md REAL NOT NULL, state TEXT, skin REAL, diameter REAL);
        CREATE TABLE data_controls (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        date TEXT NOT NULL, control TEXT NOT NULL, rate REAL, bhp REAL);
        CREATE TABLE data_production (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, well_name TEXT NOT NULL,
        date TEXT NOT NULL, oil REAL, water REAL, gas REAL, water_inj REAL, gas_inj REAL, bhp REAL, thp REAL,
        hours REAL);
        CREATE INDEX idx_data_production ON data_production(study_id, well_name, date);
        CREATE TABLE data_pvt_samples (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, sample_name TEXT,
        temperature_c REAL, psat_bar REAL, unit_system TEXT, salinity_ppm REAL, p_min_bar REAL, p_max_bar REAL,
        gor_sm3_sm3 REAL, bo_fb REAL, api REAL, selected INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE data_pvt_composition (
        sample_id INTEGER NOT NULL REFERENCES data_pvt_samples(id) ON DELETE CASCADE,
        component TEXT NOT NULL, mol_percent REAL NOT NULL, mw_g_mol REAL, sg REAL,
        PRIMARY KEY (sample_id, component));
        CREATE TABLE data_pvt_tests (
        id INTEGER PRIMARY KEY, sample_id INTEGER NOT NULL REFERENCES data_pvt_samples(id) ON DELETE CASCADE,
        test TEXT NOT NULL CHECK (test IN ('separator','cce','dl','viscosity')), stage INTEGER,
        pressure REAL NOT NULL, temperature REAL, relative_volume REAL, rs REAL, bo REAL, oil_density REAL,
        mu_o REAL);
        CREATE TABLE data_contacts (
        study_id INTEGER PRIMARY KEY REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE,
        datum_depth REAL, datum_pressure REAL, owc_depth REAL, goc_depth REAL);
        CREATE TABLE data_geo_spec (
        study_id INTEGER PRIMARY KEY REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE, spec_json TEXT NOT NULL);
        CREATE TABLE data_issues (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        modeler TEXT NOT NULL CHECK (modeler IN ('fluid','geo','res','well','data')),
        severity TEXT NOT NULL CHECK (severity IN ('required','decision','warning')),
        item TEXT NOT NULL, message TEXT NOT NULL);"""),
    # Upgrade for databases that got the first study-data shape (log samples in the database): logs stay files.
    ("data_files", files_tbl_sql.strip() + """
        DROP TABLE IF EXISTS data_log_samples; DROP TABLE IF EXISTS data_log_curves;
""" + curves_sql),
    # Study data from a deck (the reverse process): the data manager reads an existing deck and stores what each
    # modeler needs to rebuild it exactly. Tables (PVT, SCAL, contacts, wells, completions, schedule) are rows
    # here, one JSON record per model-table row; the grid and cell arrays stay files (data_files, category 'deck');
    # data_deck keeps the source, the model headers, the deck spec (dates, passthrough, schedule mode) and coverage.
    ("data_deck", """CREATE TABLE data_deck (
        study_id INTEGER PRIMARY KEY REFERENCES studies(id) ON DELETE CASCADE,
        source_path TEXT NOT NULL, source_file_id INTEGER REFERENCES files(id), folder TEXT NOT NULL,
        headers_json TEXT NOT NULL, spec_json TEXT NOT NULL, props_json TEXT NOT NULL, coverage_json TEXT,
        grid_json TEXT, loaded_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE data_deck_rows (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('fluid','geo','res','well')), tbl TEXT NOT NULL, seq INTEGER NOT NULL,
        row_json TEXT NOT NULL);
        CREATE INDEX idx_data_deck_rows ON data_deck_rows(study_id, kind, tbl, seq);"""),
    # Review feedback: what a reviewer says about a model version, item by item, and the modeler's answer.
    # Only the reviewer writes comments; the modeler only answers them (with the version that addresses them).
    ("review_feedback", """CREATE TABLE review_feedback (
        id INTEGER PRIMARY KEY, model_kind TEXT NOT NULL CHECK (model_kind IN ('fluid','geo','res','well')),
        version_id INTEGER NOT NULL, model_name TEXT NOT NULL, item TEXT, comment TEXT NOT NULL
          CHECK (length(trim(comment)) > 0),
        severity TEXT NOT NULL DEFAULT 'change' CHECK (severity IN ('change','question','note')),
        reviewer TEXT NOT NULL CHECK (length(trim(reviewer)) > 0),
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','addressed','wontfix')),
        response TEXT, addressed_in_version_id INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')),
        answered_at TEXT,
        CHECK (status = 'open' OR (response IS NOT NULL AND length(trim(response)) > 0)));
        CREATE INDEX idx_review_feedback ON review_feedback(model_kind, model_name, status);
        CREATE TRIGGER review_feedback_comment_fixed BEFORE UPDATE OF model_kind, version_id, model_name, item,
          comment, severity, reviewer, created_at ON review_feedback
        BEGIN SELECT RAISE(ABORT, 'a review comment cannot be changed; add a new one'); END;"""),
    # The res modeler's SCAL from a workbook (arsnt res template): rock types as the res spec's 'scal'.
    ("data_scal", """CREATE TABLE data_scal (
        study_id INTEGER PRIMARY KEY REFERENCES studies(id) ON DELETE CASCADE,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE,
        unit_system TEXT, scal_json TEXT NOT NULL);"""),
    # The initialisation gate: a person accepts (or rejects) a deck's initial state before its full run.
    ("init_reviews", """CREATE TABLE init_reviews (
        id INTEGER PRIMARY KEY, deck_id INTEGER NOT NULL REFERENCES decks(id),
        decision TEXT NOT NULL CHECK (decision IN ('accepted','rejected')),
        reviewer TEXT NOT NULL CHECK (length(trim(reviewer)) > 0), comment TEXT,
        init_view_sha256 TEXT NOT NULL, view_json TEXT NOT NULL,
        decided_at TEXT NOT NULL DEFAULT (datetime('now')),
        CHECK (decision = 'accepted' OR (comment IS NOT NULL AND length(trim(comment)) > 0)));
        CREATE TRIGGER init_reviews_no_update BEFORE UPDATE ON init_reviews
        BEGIN SELECT RAISE(ABORT, 'init_reviews is append-only'); END;
        CREATE TRIGGER init_reviews_no_delete BEFORE DELETE ON init_reviews
        BEGIN SELECT RAISE(ABORT, 'init_reviews is append-only'); END;
        CREATE TRIGGER init_reviews_validated_deck BEFORE INSERT ON init_reviews
        BEGIN SELECT RAISE(ABORT, 'only a validated deck has an initial state to review')
              WHERE (SELECT status FROM decks WHERE id = NEW.deck_id) IS NOT 'validated'; END;"""),
    # History matching (docs/design/history-match.md): a match setup, its parameters, jobs, evaluated cases and
    # their misfit terms. Written only by the HM functions (arsnt-hm, `arsnt hm`); never a model or a deck.
    ("hm_studies", """CREATE TABLE hm_studies (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL CHECK (name GLOB '[A-Za-z0-9_-]*' AND length(name) > 0),
        revision INTEGER NOT NULL DEFAULT 1, study TEXT, deck_id INTEGER NOT NULL REFERENCES decks(id),
        base_run_id INTEGER REFERENCES runs(id),
        source TEXT NOT NULL CHECK (source IN ('data_production','deck_history','run')),
        truth_run_id INTEGER REFERENCES runs(id), objective_json TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'setup'
          CHECK (status IN ('setup','frozen','proposed','confirmed','abandoned','superseded')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (name, revision),
        CHECK (source <> 'run' OR truth_run_id IS NOT NULL));
        CREATE TABLE hm_parameters (
        hm_id INTEGER NOT NULL REFERENCES hm_studies(id) ON DELETE CASCADE, position INTEGER NOT NULL,
        name TEXT NOT NULL, kind TEXT NOT NULL, owner TEXT NOT NULL CHECK (owner IN ('geo','res','well')),
        type TEXT NOT NULL CHECK (type IN ('mult','value')), target_json TEXT NOT NULL,
        low REAL NOT NULL, high REAL NOT NULL, start REAL NOT NULL,
        scale TEXT NOT NULL CHECK (scale IN ('lin','log')), active INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (hm_id, name), CHECK (low < high AND start BETWEEN low AND high));
        CREATE TABLE hm_jobs (
        id INTEGER PRIMARY KEY, hm_id INTEGER NOT NULL REFERENCES hm_studies(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('base','sensitivity','optimise')), method TEXT,
        options_json TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'queued'
          CHECK (status IN ('queued','running','stopped','done','failed')),
        stop_requested INTEGER NOT NULL DEFAULT 0, progress_json TEXT, result_json TEXT, error TEXT,
        started_at TEXT, finished_at TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE hm_cases (
        id INTEGER PRIMARY KEY, hm_id INTEGER NOT NULL REFERENCES hm_studies(id) ON DELETE CASCADE,
        job_id INTEGER REFERENCES hm_jobs(id), case_no INTEGER NOT NULL, values_json TEXT NOT NULL,
        values_key TEXT NOT NULL, label TEXT, status TEXT NOT NULL DEFAULT 'queued'
          CHECK (status IN ('queued','running','done','failed')),
        run_id INTEGER REFERENCES runs(id), run_dir TEXT, smspec_path TEXT, pid INTEGER, returncode INTEGER,
        misfit REAL, points INTEGER, wall_s REAL, error TEXT, started_at TEXT, finished_at TEXT,
        UNIQUE (hm_id, values_key), UNIQUE (hm_id, case_no));
        CREATE TABLE hm_misfits (
        case_id INTEGER NOT NULL REFERENCES hm_cases(id) ON DELETE CASCADE, well TEXT NOT NULL,
        quantity TEXT NOT NULL, n INTEGER NOT NULL, misfit REAL NOT NULL, sum_sq REAL NOT NULL,
        in_total INTEGER NOT NULL, detail_json TEXT, PRIMARY KEY (case_id, well, quantity));
        CREATE TRIGGER hm_parameters_frozen BEFORE UPDATE ON hm_parameters
        WHEN (SELECT status FROM hm_studies WHERE id = OLD.hm_id) <> 'setup'
             AND (NEW.low <> OLD.low OR NEW.high <> OLD.high OR NEW.start <> OLD.start OR NEW.scale <> OLD.scale
                  OR NEW.kind <> OLD.kind OR NEW.target_json <> OLD.target_json)
        BEGIN SELECT RAISE(ABORT, 'the setup is frozen once a search has run; make a new revision'); END;
        CREATE TRIGGER hm_parameters_frozen_insert BEFORE INSERT ON hm_parameters
        WHEN (SELECT status FROM hm_studies WHERE id = NEW.hm_id) <> 'setup'
        BEGIN SELECT RAISE(ABORT, 'the setup is frozen once a search has run; make a new revision'); END;
        CREATE TRIGGER hm_objective_frozen BEFORE UPDATE OF objective_json, source, truth_run_id, deck_id
        ON hm_studies WHEN OLD.status <> 'setup'
        BEGIN SELECT RAISE(ABORT, 'the setup is frozen once a search has run; make a new revision'); END;"""),
    # History matching, phase 3: match proposals, the engineer's decision on them, and their confirmation.
    ("hm_proposals", """CREATE TABLE hm_proposals (
        id INTEGER PRIMARY KEY, hm_id INTEGER NOT NULL REFERENCES hm_studies(id) ON DELETE CASCADE,
        case_id INTEGER NOT NULL REFERENCES hm_cases(id), values_json TEXT NOT NULL, note TEXT, flags_json TEXT,
        status TEXT NOT NULL DEFAULT 'proposed'
          CHECK (status IN ('proposed','accepted','rejected','confirmed','differs')),
        reviewer TEXT, comment TEXT, requests_json TEXT, report_path TEXT,
        confirm_run_id INTEGER REFERENCES runs(id), confirm_json TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')), decided_at TEXT,
        CHECK (status <> 'rejected' OR (comment IS NOT NULL AND length(trim(comment)) > 0)),
        CHECK (status = 'proposed' OR reviewer IS NOT NULL));
        CREATE UNIQUE INDEX hm_proposals_one_open ON hm_proposals(hm_id) WHERE status IN ('proposed','accepted');"""),
    # The study task 'match' (history matcher) and request kind 'match': SQLite can't change a CHECK in place, so
    # databases from before history matching get study_tasks and study_requests rebuilt with the new values.
    ("study_tasks_match", """CREATE TABLE study_tasks_v2 (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        task TEXT NOT NULL CHECK (task IN ('data','fluid','geo','res','well','deck','run','view','match')),
        status TEXT NOT NULL DEFAULT 'waiting'
          CHECK (status IN ('waiting','ready','in_progress','blocked','done','failed')),
        depends_on TEXT NOT NULL DEFAULT '', result_json TEXT, note TEXT,
        updated_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (study_id, task));
        INSERT INTO study_tasks_v2 SELECT * FROM study_tasks;
        DROP TABLE study_tasks;
        ALTER TABLE study_tasks_v2 RENAME TO study_tasks;
        CREATE TABLE study_requests_v2 (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        from_task TEXT NOT NULL, to_task TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('missing_data','improve_data','question','match')),
        message TEXT NOT NULL CHECK (length(trim(message)) > 0),
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
        resolution TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')), resolved_at TEXT,
        CHECK (status = 'open' OR (resolution IS NOT NULL AND length(trim(resolution)) > 0)));
        INSERT INTO study_requests_v2 SELECT * FROM study_requests;
        DROP TABLE study_requests;
        ALTER TABLE study_requests_v2 RENAME TO study_requests;
        CREATE INDEX study_tasks_match ON study_tasks(study_id, task);"""),
    # Geo review workbench, phase 2 (docs/design/geo-review.md): the conversation under a review comment, the
    # modelers' proposals the engineer accepts before a build, and the agent's live review sessions.
    # A thread is the review_feedback row (the engineer's first word) and its messages, append-only.
    ("review_messages", """CREATE TABLE review_messages (
        id INTEGER PRIMARY KEY, feedback_id INTEGER NOT NULL REFERENCES review_feedback(id),
        author_role TEXT NOT NULL CHECK (author_role IN ('reviewer','modeler')),
        author TEXT NOT NULL CHECK (length(trim(author)) > 0), body TEXT NOT NULL CHECK (length(trim(body)) > 0),
        kind TEXT NOT NULL DEFAULT 'message'
          CHECK (kind IN ('message','answer','reopen','proposal','accepted','rejected','built')),
        views_json TEXT, notebook_file_id INTEGER REFERENCES files(id), proposal_id INTEGER,
        version_id INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE INDEX idx_review_messages ON review_messages(feedback_id, id);
        CREATE TRIGGER review_messages_fixed BEFORE UPDATE ON review_messages
        BEGIN SELECT RAISE(ABORT, 'a review message cannot be changed; add a new one'); END;
        CREATE TRIGGER review_messages_kept BEFORE DELETE ON review_messages
        BEGIN SELECT RAISE(ABORT, 'a review message cannot be deleted'); END;"""),
    # A modeler's proposed change to a version's spec (a JSON merge patch), for the threads it answers. The
    # engineer accepts or rejects it; the build from it records the version. One open proposal per base version.
    ("model_proposals", """CREATE TABLE model_proposals (
        id INTEGER PRIMARY KEY, model_kind TEXT NOT NULL CHECK (model_kind IN ('geo')),
        model_name TEXT NOT NULL, base_version_id INTEGER NOT NULL, feedback_ids_json TEXT NOT NULL,
        spec_patch_json TEXT NOT NULL, rationale TEXT NOT NULL CHECK (length(trim(rationale)) > 0),
        expected_json TEXT, preview_json TEXT,
        author_role TEXT NOT NULL DEFAULT 'modeler' CHECK (author_role IN ('modeler','reviewer')),
        author TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','accepted','rejected','superseded','built')),
        reviewer TEXT, comment TEXT, decided_at TEXT, built_version_id INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        CHECK (status <> 'rejected' OR (comment IS NOT NULL AND length(trim(comment)) > 0)),
        CHECK (status NOT IN ('accepted','rejected','built') OR reviewer IS NOT NULL),
        CHECK (status <> 'built' OR built_version_id IS NOT NULL));
        CREATE UNIQUE INDEX model_proposals_one_open ON model_proposals(model_kind, base_version_id)
          WHERE status IN ('proposed','accepted');
        CREATE TRIGGER model_proposals_fixed BEFORE UPDATE OF model_kind, model_name, base_version_id,
          feedback_ids_json, spec_patch_json, rationale, expected_json, author_role, author, created_at ON model_proposals
        BEGIN SELECT RAISE(ABORT, 'a proposal cannot be changed; propose again'); END;
        CREATE TRIGGER model_proposals_status BEFORE UPDATE OF status ON model_proposals
        WHEN OLD.status <> NEW.status AND NOT (
          (OLD.status = 'proposed' AND NEW.status IN ('accepted','rejected','superseded'))
          OR (OLD.status = 'accepted' AND NEW.status = 'built'))
        BEGIN SELECT RAISE(ABORT, 'proposal status: proposed -> accepted | rejected | superseded, accepted -> built'); END;"""),
    # The agent listening in a live review session (await_review_activity); the engineer ends it in the workbench.
    ("review_sessions", """CREATE TABLE review_sessions (
        id INTEGER PRIMARY KEY, model_kind TEXT NOT NULL, model_name TEXT NOT NULL, agent TEXT NOT NULL,
        started_at TEXT NOT NULL DEFAULT (datetime('now')), last_seen_at TEXT NOT NULL DEFAULT (datetime('now')),
        ended_at TEXT, ended_by TEXT);
        CREATE UNIQUE INDEX review_sessions_one_open ON review_sessions(model_kind, model_name) WHERE ended_at IS NULL;"""),
    # What-if previews (geo review, phase 3): a scratch build of a spec patch on a version, never a version. Its
    # grid lives in <file_store>/previews/ until [geo_review] preview_keep_days; the summary stays.
    ("review_previews", """CREATE TABLE review_previews (
        id INTEGER PRIMARY KEY, model_kind TEXT NOT NULL CHECK (model_kind IN ('geo')), model_name TEXT NOT NULL,
        base_version_id INTEGER NOT NULL, spec_patch_json TEXT NOT NULL,
        author_role TEXT NOT NULL CHECK (author_role IN ('reviewer','modeler')), author TEXT NOT NULL,
        folder TEXT NOT NULL, summary_json TEXT, elapsed_s REAL, removed_at TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')));"""),
    # Review workbench, phase 4: res proposals and previews. SQLite can't change a CHECK in place, so both tables are
    # rebuilt with model_kind IN ('geo','res'), keeping their rows; the triggers and indexes are made again.
    ("model_proposals_res", """CREATE TABLE model_proposals_v2 (
        id INTEGER PRIMARY KEY, model_kind TEXT NOT NULL CHECK (model_kind IN ('geo','res')),
        model_name TEXT NOT NULL, base_version_id INTEGER NOT NULL, feedback_ids_json TEXT NOT NULL,
        spec_patch_json TEXT NOT NULL, rationale TEXT NOT NULL CHECK (length(trim(rationale)) > 0),
        expected_json TEXT, preview_json TEXT,
        author_role TEXT NOT NULL DEFAULT 'modeler' CHECK (author_role IN ('modeler','reviewer')),
        author TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','accepted','rejected','superseded','built')),
        reviewer TEXT, comment TEXT, decided_at TEXT, built_version_id INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        CHECK (status <> 'rejected' OR (comment IS NOT NULL AND length(trim(comment)) > 0)),
        CHECK (status NOT IN ('accepted','rejected','built') OR reviewer IS NOT NULL),
        CHECK (status <> 'built' OR built_version_id IS NOT NULL));
        INSERT INTO model_proposals_v2 SELECT * FROM model_proposals;
        DROP TABLE model_proposals;
        ALTER TABLE model_proposals_v2 RENAME TO model_proposals;
        CREATE UNIQUE INDEX model_proposals_one_open ON model_proposals(model_kind, base_version_id)
          WHERE status IN ('proposed','accepted');
        CREATE TRIGGER model_proposals_fixed BEFORE UPDATE OF model_kind, model_name, base_version_id,
          feedback_ids_json, spec_patch_json, rationale, expected_json, author_role, author, created_at ON model_proposals
        BEGIN SELECT RAISE(ABORT, 'a proposal cannot be changed; propose again'); END;
        CREATE TRIGGER model_proposals_status BEFORE UPDATE OF status ON model_proposals
        WHEN OLD.status <> NEW.status AND NOT (
          (OLD.status = 'proposed' AND NEW.status IN ('accepted','rejected','superseded'))
          OR (OLD.status = 'accepted' AND NEW.status = 'built'))
        BEGIN SELECT RAISE(ABORT, 'proposal status: proposed -> accepted | rejected | superseded, accepted -> built'); END;
        CREATE TABLE review_previews_v2 (
        id INTEGER PRIMARY KEY, model_kind TEXT NOT NULL CHECK (model_kind IN ('geo','res')), model_name TEXT NOT NULL,
        base_version_id INTEGER NOT NULL, spec_patch_json TEXT NOT NULL,
        author_role TEXT NOT NULL CHECK (author_role IN ('reviewer','modeler')), author TEXT NOT NULL,
        folder TEXT NOT NULL, summary_json TEXT, elapsed_s REAL, removed_at TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')));
        INSERT INTO review_previews_v2 SELECT * FROM review_previews;
        DROP TABLE review_previews;
        ALTER TABLE review_previews_v2 RENAME TO review_previews;
        CREATE INDEX model_proposals_res ON model_proposals(model_kind, model_name);"""),
    # Contacts per equilibration region (#102): data_contacts keeps the EQLNUM; one set per study becomes EQLNUM 1.
    ("data_contacts_eqlnum", """CREATE TABLE data_contacts_v2 (
        study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE, eqlnum INTEGER NOT NULL DEFAULT 1,
        source_id INTEGER REFERENCES data_sources(id) ON DELETE CASCADE,
        datum_depth REAL, datum_pressure REAL, owc_depth REAL, goc_depth REAL, PRIMARY KEY (study_id, eqlnum));
        INSERT INTO data_contacts_v2(study_id, eqlnum, source_id, datum_depth, datum_pressure, owc_depth, goc_depth)
          SELECT study_id, 1, source_id, datum_depth, datum_pressure, owc_depth, goc_depth FROM data_contacts;
        DROP TABLE data_contacts;
        ALTER TABLE data_contacts_v2 RENAME TO data_contacts;
        CREATE INDEX data_contacts_eqlnum ON data_contacts(study_id, eqlnum);"""),
    # The wells' KB (rig floor above sea level), which brings inc/azi surveys from the MD datum to TVDSS (#119)
    ("data_wells_kb", """ALTER TABLE data_wells ADD COLUMN kb REAL;
        CREATE INDEX data_wells_kb ON data_wells(study_id, well_name);"""),
    # A pick's MD, where its source gives it (OpenWorks): survey and picks compared in depth (#156)
    ("data_tops_md", """ALTER TABLE data_tops ADD COLUMN md REAL;
        CREATE INDEX data_tops_md ON data_tops(study_id, well_name, md);"""),
    # The injected phase per event: a WAG injector alternates water and gas (#124); NULL is the well's phase
    ("well_events_inj_phase", """ALTER TABLE well_events ADD COLUMN inj_phase TEXT
          CHECK (inj_phase IS NULL OR inj_phase IN ('WATER','GAS'));
        CREATE INDEX well_events_inj_phase ON well_events(version_id, well_name);"""),
    # The SWFN/SGFN/SOF3 family of saturation functions (#169), frozen with the res version like SWOF and SGOF
    ("swfn", """CREATE TABLE swfn (
        version_id INTEGER NOT NULL REFERENCES res_model_versions(id) ON DELETE CASCADE,
        satnum INTEGER NOT NULL DEFAULT 1 CHECK (satnum >= 1), sw REAL NOT NULL CHECK (sw BETWEEN 0 AND 1),
        krw REAL NOT NULL CHECK (krw BETWEEN 0 AND 1), pcow REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (version_id, satnum, sw));
        CREATE TABLE sgfn (
        version_id INTEGER NOT NULL REFERENCES res_model_versions(id) ON DELETE CASCADE,
        satnum INTEGER NOT NULL DEFAULT 1 CHECK (satnum >= 1), sg REAL NOT NULL CHECK (sg BETWEEN 0 AND 1),
        krg REAL NOT NULL CHECK (krg BETWEEN 0 AND 1), pcog REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (version_id, satnum, sg));
        CREATE TABLE sof3 (
        version_id INTEGER NOT NULL REFERENCES res_model_versions(id) ON DELETE CASCADE,
        satnum INTEGER NOT NULL DEFAULT 1 CHECK (satnum >= 1), so REAL NOT NULL CHECK (so BETWEEN 0 AND 1),
        krow REAL NOT NULL CHECK (krow BETWEEN 0 AND 1), krog REAL NOT NULL CHECK (krog BETWEEN 0 AND 1),
        PRIMARY KEY (version_id, satnum, so));
        """ + _res_locks("swfn", "sgfn", "sof3")),
    # Forecast scenarios (#149): a study's what-ifs on its base deck (the confirmed match's, or the run's). A scenario
    # changes the wells after the history only (a well version derived from the base's) and runs to its own end date.
    ("scenarios", """CREATE TABLE scenarios (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        name TEXT NOT NULL CHECK (name GLOB '[A-Za-z0-9_-]*' AND length(name) > 0), description TEXT,
        base_deck_id INTEGER NOT NULL REFERENCES decks(id), base_run_id INTEGER REFERENCES runs(id),
        well_version_id INTEGER NOT NULL REFERENCES well_model_versions(id), data_folder TEXT,
        end_date TEXT NOT NULL, deck_id INTEGER REFERENCES decks(id), run_id INTEGER REFERENCES runs(id),
        status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','ready','run','failed')), note TEXT,
        created_by TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (study_id, name));"""),
    # The study task 'forecast' (#149), optional, after run: SQLite can't change a CHECK in place, so study_tasks is
    # rebuilt with it; every study gets the task (ready where its run is done).
    ("study_tasks_forecast", """CREATE TABLE study_tasks_v2 (
        id INTEGER PRIMARY KEY, study_id INTEGER NOT NULL REFERENCES studies(id) ON DELETE CASCADE,
        task TEXT NOT NULL
          CHECK (task IN ('data','fluid','geo','res','well','deck','run','view','match','forecast')),
        status TEXT NOT NULL DEFAULT 'waiting'
          CHECK (status IN ('waiting','ready','in_progress','blocked','done','failed')),
        depends_on TEXT NOT NULL DEFAULT '', result_json TEXT, note TEXT,
        updated_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE (study_id, task));
        INSERT INTO study_tasks_v2 SELECT * FROM study_tasks;
        DROP TABLE study_tasks;
        ALTER TABLE study_tasks_v2 RENAME TO study_tasks;
        CREATE INDEX study_tasks_match ON study_tasks(study_id, task);
        INSERT INTO study_tasks(study_id, task, status, depends_on)
          SELECT s.id, 'forecast', CASE WHEN EXISTS (SELECT 1 FROM study_tasks t WHERE t.study_id = s.id
            AND t.task = 'run' AND t.status = 'done') THEN 'ready' ELSE 'waiting' END, 'run' FROM studies s;
        CREATE INDEX study_tasks_forecast ON study_tasks(study_id, status);"""),
    # The schema's own record (#157): which ARSNT last upgraded it (PRAGMA user_version holds the schema version)
    ("arsnt_meta", """CREATE TABLE arsnt_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"""),
    # A deck's unit system is its geo model's, and the deck builder converts a fluid in the other one (#368): the
    # deck trigger no longer requires the fluid's to match. Its other rules are the same.
    ("decks_require_consistent_models", """DROP TRIGGER IF EXISTS decks_require_approved_models;
        CREATE TRIGGER decks_require_consistent_models BEFORE INSERT ON decks
        BEGIN
            SELECT RAISE(ABORT, 'fluid model version is not approved')
             WHERE (SELECT status FROM fluid_model_versions WHERE id = NEW.fluid_version_id) IS NOT 'approved';
            SELECT RAISE(ABORT, 'geo model version is not approved')
             WHERE (SELECT status FROM geo_model_versions   WHERE id = NEW.geo_version_id)   IS NOT 'approved';
            SELECT RAISE(ABORT, 'well model version is not approved')
             WHERE (SELECT status FROM well_model_versions  WHERE id = NEW.well_version_id)  IS NOT 'approved';
            SELECT RAISE(ABORT, 'res model version is not approved')
             WHERE (SELECT status FROM res_model_versions   WHERE id = NEW.res_version_id)   IS NOT 'approved';
            SELECT RAISE(ABORT, 'demo and non-demo data cannot be mixed in a deck')
             WHERE ((SELECT origin FROM fluid_model_versions WHERE id = NEW.fluid_version_id) = 'demo') <> (NEW.origin = 'demo')
                OR ((SELECT origin FROM geo_model_versions   WHERE id = NEW.geo_version_id)   = 'demo') <> (NEW.origin = 'demo')
                OR ((SELECT origin FROM well_model_versions  WHERE id = NEW.well_version_id)  = 'demo') <> (NEW.origin = 'demo')
                OR ((SELECT origin FROM res_model_versions   WHERE id = NEW.res_version_id)   = 'demo') <> (NEW.origin = 'demo');
            SELECT RAISE(ABORT, 'well and geo unit systems differ')
             WHERE (SELECT unit_system FROM well_model_versions WHERE id = NEW.well_version_id)
                <> (SELECT unit_system FROM geo_model_versions  WHERE id = NEW.geo_version_id);
            SELECT RAISE(ABORT, 'res and geo unit systems differ')
             WHERE (SELECT unit_system FROM res_model_versions WHERE id = NEW.res_version_id)
                <> (SELECT unit_system FROM geo_model_versions WHERE id = NEW.geo_version_id);
            SELECT RAISE(ABORT, 'res model is defined on a different geo model version')
             WHERE (SELECT geo_version_id FROM res_model_versions WHERE id = NEW.res_version_id) <> NEW.geo_version_id;
            SELECT RAISE(ABORT, 'well model was built against a different geo model version')
             WHERE (SELECT geo_version_id FROM well_model_versions WHERE id = NEW.well_version_id) IS NOT NULL
               AND (SELECT geo_version_id FROM well_model_versions WHERE id = NEW.well_version_id) <> NEW.geo_version_id;
        END;"""),
    # Which region array selects a cell's ROCK record in the res version's decks (#485): PVTNUM, OPM's default and
    # every earlier version's, or ROCKNUM (the deck then writes ROCKNUM, ROCKOPTS and TABDIMS NTROCC)
    ("res_rock_selector", """ALTER TABLE res_model_versions ADD COLUMN rock_selector TEXT NOT NULL DEFAULT 'PVTNUM'
          CHECK (rock_selector IN ('PVTNUM','ROCKNUM'));
        CREATE INDEX res_rock_selector ON res_model_versions(rock_selector);"""),
    # Lab SCAL observations (#495): evidence stored with a res version, beside its model tables, never in them.
    # One series per sample x system x branch x basis, its points; values in the version's unit system, the
    # workbook's recorded in source_unit_system; source_sheet/source_row anchor each row to the workbook.
    # The study's SCAL workbook keeps its lab sheets beside its rock types (data_scal.lab_json, the workbook's units).
    ("res_lab_scal", """ALTER TABLE data_scal ADD COLUMN lab_json TEXT;
        CREATE TABLE rock_lab_series (
        id INTEGER PRIMARY KEY,
        version_id INTEGER NOT NULL REFERENCES res_model_versions(id) ON DELETE CASCADE,
        series_id TEXT NOT NULL CHECK (length(trim(series_id)) > 0),
        sample_id TEXT NOT NULL CHECK (length(trim(sample_id)) > 0),
        satnum INTEGER NOT NULL CHECK (satnum >= 1), rock_type TEXT, well TEXT, depth REAL,
        system TEXT NOT NULL CHECK (system IN ('water-oil','gas-oil')),
        branch TEXT NOT NULL CHECK (branch IN ('drainage','imbibition')),
        basis TEXT NOT NULL CHECK (basis IN ('raw','corrected')), correction TEXT, test_method TEXT,
        conditions TEXT NOT NULL CHECK (conditions IN ('laboratory','reservoir')), fluid_pair TEXT,
        temperature REAL, pressure REAL, normalisation TEXT,
        source_unit_system TEXT NOT NULL CHECK (source_unit_system IN ('METRIC','FIELD')),
        source_sheet TEXT NOT NULL, source_row INTEGER,
        UNIQUE (version_id, series_id));
        CREATE TABLE rock_lab_points (
        id INTEGER PRIMARY KEY,
        version_id INTEGER NOT NULL REFERENCES res_model_versions(id) ON DELETE CASCADE,
        series_id TEXT NOT NULL, seq INTEGER NOT NULL CHECK (seq >= 1),
        saturation REAL NOT NULL CHECK (saturation BETWEEN 0 AND 1),
        krw REAL, krow REAL, krg REAL, krog REAL, pc REAL,
        source_sheet TEXT NOT NULL, source_row INTEGER,
        UNIQUE (version_id, series_id, seq),
        FOREIGN KEY (version_id, series_id) REFERENCES rock_lab_series(version_id, series_id) ON DELETE CASCADE);
        CREATE INDEX res_lab_scal ON rock_lab_points(version_id, series_id, seq);
        """ + _res_locks("rock_lab_series", "rock_lab_points")),
    # Internal fluid generation receipt (#695); committed together with the draft.
    ("fluid_generation_outcomes", """CREATE TABLE fluid_generation_outcomes (
        generation_id TEXT PRIMARY KEY NOT NULL,
        workspace_sha256 TEXT NOT NULL,
        binding_sha256 TEXT NOT NULL,
        version_id INTEGER NOT NULL UNIQUE REFERENCES fluid_model_versions(id),
        result_json TEXT NOT NULL);
        CREATE TRIGGER fluid_generation_outcomes_no_update BEFORE UPDATE ON fluid_generation_outcomes
        BEGIN SELECT RAISE(ABORT, 'fluid generation outcomes are append-only'); END;
        CREATE TRIGGER fluid_generation_outcomes_no_delete BEFORE DELETE ON fluid_generation_outcomes
        BEGIN SELECT RAISE(ABORT, 'fluid generation outcomes are append-only'); END;"""),
    # Durable preparation before computation, one seal after store readback (#701).
    ("fluid_generation_preparations", """CREATE TABLE fluid_generation_preparations (
        generation_id TEXT PRIMARY KEY NOT NULL,
        workspace_sha256 TEXT NOT NULL,
        model_name TEXT NOT NULL,
        input_sha256 TEXT NOT NULL,
        expected_latest_version_id INTEGER,
        expected_latest_snapshot_sha256 TEXT,
        artifact_sha256 TEXT,
        size_bytes INTEGER,
        binding_sha256 TEXT,
        CHECK ((expected_latest_version_id IS NULL AND expected_latest_snapshot_sha256 IS NULL)
            OR (expected_latest_version_id IS NOT NULL AND expected_latest_snapshot_sha256 IS NOT NULL)),
        CHECK ((artifact_sha256 IS NULL AND size_bytes IS NULL AND binding_sha256 IS NULL)
            OR (artifact_sha256 IS NOT NULL AND size_bytes IS NOT NULL AND binding_sha256 IS NOT NULL
                AND size_bytes BETWEEN 1 AND 4194304)));
        CREATE TRIGGER fluid_generation_preparations_seal_only BEFORE UPDATE ON fluid_generation_preparations
        WHEN OLD.binding_sha256 IS NOT NULL OR NEW.binding_sha256 IS NULL
          OR NEW.generation_id IS NOT OLD.generation_id OR NEW.workspace_sha256 IS NOT OLD.workspace_sha256
          OR NEW.model_name IS NOT OLD.model_name OR NEW.input_sha256 IS NOT OLD.input_sha256
          OR NEW.expected_latest_version_id IS NOT OLD.expected_latest_version_id
          OR NEW.expected_latest_snapshot_sha256 IS NOT OLD.expected_latest_snapshot_sha256
        BEGIN SELECT RAISE(ABORT, 'generation preparation allows one seal only'); END;
        CREATE TRIGGER fluid_generation_preparations_no_delete BEFORE DELETE ON fluid_generation_preparations
        BEGIN SELECT RAISE(ABORT, 'generation preparations cannot be deleted'); END;"""),
]


def schema_version() -> int:
    """This release's schema version: the number of migrations it knows. Migrations are only ever appended."""
    return len(MIGRATIONS)


def _meta(con: sqlite3.Connection, key: str) -> str | None:
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'arsnt_meta'").fetchone():
        return None
    r = con.execute("SELECT value FROM arsnt_meta WHERE key = ?", (key,)).fetchone()
    return r[0] if r else None


def _check_not_newer(con: sqlite3.Connection, path) -> None:
    have = con.execute("PRAGMA user_version").fetchone()[0]
    if have > schema_version():
        by = _meta(con, "schema_by") or "a later release"
        raise NewerSchemaError(
            f"{path} was upgraded by ARSNT {by} (schema {have}); this is ARSNT {__version__} (schema "
            f"{schema_version()}), which doesn't know its newer tables, so it doesn't open it. Use ARSNT {by} or "
            "later, or restore the backup made before that upgrade (in ~/.local/share/arsnt/backups).")


def pending(con: sqlite3.Connection) -> list[str]:
    """The migrations this database still needs, by name (each is applied if its object is missing)."""
    return [name for name, _ in MIGRATIONS
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone()]


def _statements(sql: str):
    """One migration's SQL, statement by statement (a trigger's BEGIN ... END and quoted ';' kept whole), so it runs
    inside the caller's transaction: executescript would commit first."""
    buf = ""
    for part in sql.split(";"):
        buf += part + ";"
        if sqlite3.complete_statement(buf):
            if buf.strip(" \t\n;"):
                yield buf
            buf = ""
    if buf.strip(" \t\n;"):
        raise ValueError(f"incomplete SQL in a migration: {buf[:80]!r}")


def _backup_before(path: Path) -> Path:
    """The database and the workspace's config, archived (arsnt backup) before an upgrade changes them."""
    from types import SimpleNamespace

    from ..maintenance import backup
    ws = path.parent.parent if path.parent.name == "data" else path.parent
    config = ws / "arsnt.toml"
    cfg = SimpleNamespace(database=path, file_store=ws / "files")
    return Path(backup(cfg, config_path=config if config.is_file() else None,
                       label=f"before-{__version__}")["archive"])


def migrate(con: sqlite3.Connection, *, backup_of: Path | None = None) -> list[str]:
    """Apply the missing migrations, all in one transaction: if one fails, none is kept (#157). With backup_of (the
    database's path), a database that needs any is first archived with its config, and the archive is named."""
    if not pending(con) and con.execute("PRAGMA user_version").fetchone()[0] == schema_version():
        return []
    con.execute("BEGIN IMMEDIATE")      # one process upgrades; the others wait, then find nothing to do
    archive = None
    try:
        todo = pending(con)
        if todo and backup_of is not None:
            archive = _backup_before(backup_of)
            print(f"ARSNT {__version__} upgrades the database {backup_of} ({', '.join(todo)}); "
                  f"backed up first: {archive}", file=sys.stderr)
        applied = []
        for name, sql in MIGRATIONS:      # checked one by one: an earlier migration may create a later one's object
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone():
                for stmt in _statements(sql):
                    con.execute(stmt)
                applied.append(name)
        con.execute(f"PRAGMA user_version = {schema_version()}")
        con.execute("INSERT OR REPLACE INTO arsnt_meta(key, value) VALUES ('schema_by', ?)", (__version__,))
        con.execute("COMMIT")
    except Exception as e:
        con.execute("ROLLBACK")
        if backup_of is None:
            raise
        where = (f" The backup made before it: {archive}; to restore it: tar -xzf {archive} -O opm.db > {backup_of}"
                 if archive else "")
        raise MigrationError(f"ARSNT {__version__} couldn't upgrade the database {backup_of}: {e}. Nothing was "
                             f"changed: the database is as it was, for the release that made it.{where}") from e
    return applied


def init_db(path: str | Path) -> None:
    path = Path(path)
    if path.exists() and path.stat().st_size > 0:
        raise FileExistsError(f"{path} already exists; refusing to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    con = connect(path, create=True)
    con.executescript(schema_sql())
    migrate(con)   # tables added after schema.sql (studies) come from the migrations
    con.close()


@contextmanager
def transaction(con: sqlite3.Connection):
    """Own one write transaction; never leave a failed commit pending.

    BEGIN stays outside the handler: a failed BEGIN must not roll back a
    transaction that belongs to the caller. On body or COMMIT failure, roll
    back only if SQLite has not already done so. If cleanup itself fails,
    close the connection rather than leave pending writes available to reuse.
    """
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
        con.execute("COMMIT")
    except BaseException as error:
        try:
            if con.in_transaction:
                con.execute("ROLLBACK")
        except BaseException as rollback_error:
            error.add_note(f"Transaction rollback failed: {rollback_error!r}; discarding connection")
            try:
                con.close()
            except BaseException as close_error:
                error.add_note(f"Connection close failed: {close_error!r}; do not reuse connection")
        raise


@contextmanager
def atomic(con: sqlite3.Connection):
    """One transaction for a check and its write (#336): a new one, or the caller's if it already holds one."""
    if con.in_transaction:
        yield con
    else:
        with transaction(con):
            yield con
