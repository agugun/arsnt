"""Fluids in place and region numbers of a deck's initial state, by zone and by layer (#757).

Read from the initialization view's own files, as `deck init-state` does: no Flow run, no write, and nothing recorded
in the view, so its acceptance stands. The sums are #608's, over other groups of cells. Nothing is judged.
"""
from __future__ import annotations

import json

import numpy as np

from ..sim import state as ST
from . import init_view as IV
from .init_state import currency, read_view

REGION_ARRAYS = ("PVTNUM", "SATNUM", "EQLNUM", "FIPNUM")
NOT_WRITTEN = "not in the INIT file: every active cell counts as region 1, as Flow reads a deck without it"


def stored_zones(con, geo_version_id: int | None, nz: int) -> tuple[list[dict], str | None]:
    """The geo version's zones as {zone, first, last} in 1-based K layers, or why there are none (D2)."""
    row = con.execute("SELECT spec_json FROM geo_model_versions WHERE id = ?", (geo_version_id,)).fetchone()
    if row is None:
        return [], "the deck has no stored geo version"
    spec = json.loads(row["spec_json"] or "{}")
    spec = (spec.get("geo_spec") if isinstance(spec, dict) else None) or {}
    surfaces, layers = spec.get("surfaces"), spec.get("layers")
    if not surfaces or not layers:
        return [], f"geo version {geo_version_id} stores no zones (an imported grid has none)"
    if len(layers) != len(surfaces) - 1 or any(type(n) is not int or n < 1 for n in layers) or sum(layers) != nz:
        return [], (f"geo version {geo_version_id}'s stored zone layers ({', '.join(map(str, layers))}) don't match "
                    f"its {len(surfaces)} surfaces and the grid's {nz} layers")
    ends = np.cumsum(layers)
    return [{"zone": str(s), "first": int(e - n + 1), "last": int(e)}
            for s, n, e in zip(surfaces[:-1], layers, ends, strict=True)], None


def by_zone_and_layer(s: dict, zones: list[dict], why: str | None) -> dict:
    """The rows for initial_state's dict `s`: one per stored zone, and one per K layer with an active cell."""
    st, sta, dims = s["state"], s["static"], s.get("dims")
    porv = sta.get("PORV")
    if porv is None or not dims or porv.size != dims[0] * dims[1] * dims[2]:
        raise ST.StateError("the INIT file has no PORV, or no grid dimensions matching it")
    found = IV.fip_cells(st)
    if found is None:
        raise ST.StateError("the initialization view has no RPORV, Flow's pore volume at pressure (one made before "
                            "#608 hasn't); make it again")
    cell, used, have = found
    active = porv > 0
    n = int(active.sum())
    if st["RPORV"].size != n:
        raise ST.StateError("PORV and the restart arrays don't cover the same active cells")
    k = np.nonzero(active)[0] // (dims[0] * dims[1]) + 1
    pv = st["RPORV"]
    units = (s.get("split") or {}).get("units") or {}
    components, values = [], {}
    for name, vector, _, needs, sums in IV.FIP_COMPONENTS:
        missing, reason = IV.fip_missing(needs, cell[name], have)
        components.append({"component": name, "sums": sums, "unit": units.get(vector), "missing": missing,
                           "status": "not_evaluated" if reason else "evaluated", "reason": reason,
                           "field": None if reason else float(cell[name].sum())})
        values[name] = None if reason else cell[name]
    arrays, numbers = [], {}
    for name in REGION_ARRAYS:
        a = sta.get(name)
        written = a is not None and a.size in (porv.size, n)
        numbers[name] = (a[active] if a.size == porv.size else a).astype(int) if written else np.ones(n, dtype=int)
        arrays.append({"array": name, "written": written, "note": None if written else NOT_WRITTEN})

    def row(first: int, last: int) -> dict:
        m = (k >= first) & (k <= last)
        return {"first": first, "last": last, "cells": int(m.sum()), "pore_volume": float(pv[m].sum()),
                "fluids": {c: None if v is None else float(v[m].sum()) for c, v in values.items()},
                "regions": {a: [{"value": int(x), "cells": int((m & (v == x)).sum()),
                                 "pore_volume": float(pv[m & (v == x)].sum())} for x in np.unique(v[m])]
                            for a, v in numbers.items()}}

    def block(rows: list[dict]) -> dict:
        return {"status": "available", "reason": None, "rows": rows,
                "sum": {"cells": sum(r["cells"] for r in rows), "pore_volume": sum(r["pore_volume"] for r in rows),
                        "fluids": {c: None if v is None else sum(r["fluids"][c] for r in rows)
                                   for c, v in values.items()}}}
    return {"grid": {"dims": list(dims), "active_cells": n}, "unit_system": s.get("unit_system"),
            "basis": {**IV.FIP_BASIS, "fvf_arrays": used}, "components": components, "region_arrays": arrays,
            "zones": {"status": "not_available", "reason": why, "rows": [], "sum": None} if why
            else block([{"zone": z["zone"], **row(z["first"], z["last"])} for z in zones]),
            "layers": block([row(int(x), int(x)) for x in np.unique(k)])}


def read_workspace_init_zones(cfg, deck_id: int) -> dict:
    """The rows by zone and by layer of a deck's initialization view, and whether it is still the deck's."""
    def read(con, deck, view, folder, unrst, egrid) -> dict:
        s = IV.initial_state(folder)
        geo = con.execute("SELECT geo_version_id FROM decks WHERE id = ?", (deck_id,)).fetchone()["geo_version_id"]
        return {**currency(cfg, con, deck_id, view), "geo_version_id": geo,
                **by_zone_and_layer(s, *stored_zones(con, geo, (s.get("dims") or [0, 0, 0])[2]))}
    return read_view(cfg, deck_id, read)
