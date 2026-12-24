"""Read-only, declared Core–Studio well QA/QC data transport (#512)."""
from __future__ import annotations

import sqlite3
from contextlib import closing

from ..contract import database_state
from ..core import db
from ..notebooks import runner
from ..validators import well_qc_dataset as dataset


def read_workspace_well_qc_data(cfg, version_id: int) -> dict:
    """Read one exact well revision from a current workspace strictly read-only.

    No writes, no migrations, no workspace creation, and no QC execution.
    """
    if type(version_id) is not int or version_id < 1:
        raise ValueError("well version ID must be a positive integer")
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise ValueError(state["message"])
    with closing(sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        con.execute("BEGIN")
        if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
            raise ValueError("Workspace schema changed; run arsnt contract --json and refresh.")
        header, geo_revision, tables = dataset._capture(con, version_id)
        con.execute("COMMIT")
    folder = runner.qc_dir(cfg.file_store, header["model_name"], header["version"], kind="well", version_id=header["id"])
    qc_summary = dataset.load_qc_summary(folder / "qc_summary.json")
    return dataset.build(header, geo_revision, tables, qc_summary)
