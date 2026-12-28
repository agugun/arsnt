"""Read-only, declared Core–Studio initialization & FIP QA/QC data transport (#522 / #441)."""
from __future__ import annotations

import sqlite3
from contextlib import closing

from ..contract import database_state
from ..core import db
from ..validators import init_qc_dataset as dataset


def read_workspace_init_qc_data(cfg, deck_id: int) -> dict:
    """Read one exact deck's initialization & FIP QA/QC snapshot strictly read-only.

    No writes, no migrations, no workspace creation, and no OPM Flow execution.
    """
    if type(deck_id) is not int or deck_id < 1:
        raise ValueError("deck ID must be a positive integer")
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise ValueError(state["message"])
    with closing(sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        con.execute("BEGIN")
        if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
            raise ValueError("Workspace schema changed; run arsnt contract --json and refresh.")
        deck, components, latest_review, rev_count = dataset._capture(con, deck_id)
        con.execute("COMMIT")
        init_view = dataset.inspect_init_view(cfg.file_store, deck["name"], deck["id"])
        init_view.update(_current(cfg, con, deck["id"], init_view))
    return dataset.build(deck, components, latest_review, rev_count, init_view)


def _current(cfg, con, deck_id: int, init_view: dict) -> dict:
    """Whether the view still describes the deck as it is now (#622), by the check the acceptance and the run use
    (init_review.not_the_decks: the deck file, the files its runs read, the Flow options, the case files). Reads
    only. A view that isn't there is neither."""
    if init_view.get("status") != "available":
        return {"current": None, "not_current_reason": None}
    from .init_review import not_the_decks
    why = not_the_decks(cfg, con, deck_id, init_view, init_view["view_sha256"])
    return {"current": why is None, "not_current_reason": why}
