"""Read-only, declared Core–Studio rock (SCAL) QC data transport (#475).

The rock dataset has no captured laboratory evidence, so there is no artifact to select: the only files read
are the SATNUM/ROCKNUM arrays the version registers, verified against the registry (#471). A registry digest
verifies bytes; it is not a QC-run binding or acceptance.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing

from ..contract import database_state
from ..core import db
from ..validators import rock_qc_dataset as dataset


def read_workspace_rock_qc_data(cfg, version_id: int) -> dict:
    """Only read a current workspace and one exact res revision.

    Rows and registry records share one SQLite snapshot; region array bytes are checked against the captured
    registry records after the read lock is released. No write, migration or workspace creation.
    """
    if type(version_id) is not int or version_id < 1:
        raise ValueError("res version ID must be a positive integer")
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise ValueError(state["message"])
    with closing(sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        con.execute("BEGIN")
        # Recheck in the snapshot: may have changed since database_state().
        if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
            raise ValueError("Workspace schema changed; run arsnt contract --json and refresh.")
        header, props, tables = dataset._capture(con, version_id)
        con.execute("COMMIT")
    return dataset.build(header, props, tables, dataset.read_arrays(props))
