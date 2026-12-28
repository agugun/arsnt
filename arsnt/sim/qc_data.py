"""Read-only, declared Core–Studio simulation run QA/QC data transport (#518 / #442)."""
from __future__ import annotations

import sqlite3
from contextlib import closing

from ..contract import database_state
from ..core import db
from ..validators import sim_qc_dataset as dataset


def read_workspace_sim_qc_data(cfg, run_id: int) -> dict:
    """Read one exact simulation run from a current workspace strictly read-only.

    No writes, no migrations, no workspace creation, and no simulation execution.
    """
    if type(run_id) is not int or run_id < 1:
        raise ValueError("simulation run ID must be a positive integer")
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise ValueError(state["message"])
    with closing(sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        con.execute("BEGIN")
        if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
            raise ValueError("Workspace schema changed; run arsnt contract --json and refresh.")
        run, deck, results = dataset._capture(con, run_id)
        well_events = dataset._capture_well_events(con, deck.get("well_version_id"))
        con.execute("COMMIT")
    log_diag = dataset.inspect_log(run.get("log_path"))
    num_diag = dataset.inspect_numerical_diagnostics(run.get("log_path"))
    artifacts = dataset.inspect_output_artifacts(run.get("out_dir"))
    return dataset.build(run, deck, results, log_diag, artifacts, num_diag, well_events=well_events)
