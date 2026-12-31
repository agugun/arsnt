"""A deck's initial state as layer, row and column slices, from its initialization view's files (#747).

The reader is `results state`'s (arsnt/sim/state.py), on the view's folder: the arrays as Flow wrote them, nothing
derived or judged. Only report step 0 is given; the view's other step is the 1e-4 day Flow needs to write it.
Strictly read-only: no Flow run, no write.
"""
from __future__ import annotations

import hashlib
from contextlib import closing
from pathlib import Path

from ..sim import state as ST
from ..validators.init_qc_dataset import inspect_init_view
from .roundtrip import not_time_zero

STEP = 0
REMADE = "the initialization view was made again while it was read; ask again"


def _view_sha(folder: Path) -> str | None:
    """The view's sha256 now, or None without one. Making a view deletes its folder first and writes this file last,
    so the same value before and after a read says the case files read are that view's."""
    try:
        return hashlib.sha256((folder / "init_view.json").read_bytes()).hexdigest()
    except OSError:
        return None


def read_workspace_init_state(cfg, deck_id: int, keyword: str | None = None, axis: str | None = None,
                              index: int | None = None, region: str | None = None) -> dict:
    """The listing (whether the view is still the deck's, and the link to the deck's geo version), or with keyword
    and a slice that slice, within one region if asked (NAME=N)."""
    if type(deck_id) is not int or deck_id < 1:
        raise ValueError("deck ID must be a positive integer")
    if (keyword is None) != (axis is None):
        raise ST.StateError("a slice needs a keyword and one of a layer, row or column")
    if region is not None and keyword is None:
        raise ST.StateError("a region narrows a slice: ask for a keyword and a layer, row or column too")
    reg = ST.parse_region(region)

    def read(con, deck, view, folder, unrst, egrid) -> dict:
        if keyword is not None:
            body = ST.state_slice(unrst, egrid, STEP, keyword, axis, index, reg)
            for k in ("connections", "connections_reason", "connections_note"):
                body.pop(k, None)                           # the view opens no well (`completions` checks them)
            return body
        grid: dict = {}
        body = ST.listing(unrst, egrid, grid)
        body["steps"] = [s for s in body["steps"] if s["index"] == STEP]
        body.update(currency(cfg, con, deck_id, view),
                    geo=ST.geo_link(con, cfg.file_store, {"deck_id": deck_id}, grid["dims"], grid["actnum"]))
        return body
    return read_view(cfg, deck_id, read)


def currency(cfg, con, deck_id: int, view: dict) -> dict:
    """Whether the view still describes the deck, and why not."""
    from .qc_data import _current
    now = _current(cfg, con, deck_id, view)
    return {"view_current": now["current"], "view_not_current_reason": now["not_current_reason"]}


def read_view(cfg, deck_id: int, read) -> dict:
    """The deck, its view's hash, and what `read(con, deck, view, folder, unrst, egrid)` gives from the view's files;
    refused when there is no view to read, or it is made again meanwhile."""
    if type(deck_id) is not int or deck_id < 1:
        raise ValueError("deck ID must be a positive integer")
    with closing(ST._open(cfg)) as con:
        deck = con.execute("SELECT id, name, status FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if deck is None:
            raise LookupError(f"no deck {deck_id}")
        again = f"make it again (arsnt deck init {deck_id})"
        folder = Path(cfg.file_store) / "init_views" / f"{deck['name']}_deck{deck_id}"
        view = inspect_init_view(cfg.file_store, deck["name"], deck_id)
        if view["status"] == "not_available":
            raise ST.StateError(f"deck {deck_id} has no initialization view; make it with arsnt deck init {deck_id}")
        if view["status"] != "available":
            raise ST.StateError(f"the initialization view can't be read: {view['reason']}; {again}")
        try:
            try:
                unrst, egrid = ST.run_files(str(folder))
            except ST.StateError as e:
                raise ST.StateError(f"the initialization view's files: {e}; {again}") from None
            why = not_time_zero(folder, unrst.stem)
            if why:
                raise ST.StateError(f"the initialization view has no initial state: {why}; {again}")
            body = read(con, deck, view, folder, unrst, egrid)
        except Exception:
            if _view_sha(folder) != view["view_sha256"]:    # files gone or half written under the read
                raise ST.StateError(REMADE) from None
            raise
        if _view_sha(folder) != view["view_sha256"]:
            raise ST.StateError(REMADE)
        return {"deck": dict(deck), "view_sha256": view["view_sha256"], **body}
