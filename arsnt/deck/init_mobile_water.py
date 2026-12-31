"""Water that can flow above the OWC in a deck's initial state, per equilibration region (#766).

Read from the initialization view's own files, as `deck init-state` does: no Flow run and no write. The critical water
saturation is Flow's own per cell with end-point scaling on, else the stored tables' as OPM derives it (#477). Nothing
is judged: a capillary transition zone holds mobile water above the contact.
"""
from __future__ import annotations

import numpy as np

from ..sim import state as ST
from ..validators import rock_endpoints
from . import init_view as IV
from .init_state import currency, read_view

NOTE = ("Water above its critical saturation above the OWC. A capillary transition zone can explain it; nothing is "
        "judged.")
DEPTH_UNITS = {"METRIC": "m", "FIELD": "ft", "LAB": "cm"}
KEYS = {"swof": "sw", "sgof": "sg", "swfn": "sw", "sgfn": "sg", "sof3": "so"}


def table_swcr(con, res_version_id: int | None) -> dict[int, float]:
    """SWCR per SATNUM from the res version's tables, by #477's derivation; those it can't derive are left out."""
    tables = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE version_id = ? ORDER BY satnum, {key}",
                                               (res_version_id,))] for t, key in KEYS.items()}
    one, two = tables["swof"] or tables["sgof"], tables["swfn"] or tables["sgfn"] or tables["sof3"]
    if one and two:
        return {}                                      # OPM refuses a mix of the two families
    rows = rock_endpoints.evaluate(tables, "SWOF" if one else "SWFN", lambda table, row: None, lambda v: v,
                                   lambda v: {"number": v})
    found = {r["satnum"]: r["values"]["SWCR"] for r in rows}
    return {s: float(v["value"]["number"]) for s, v in found.items() if v["state"] == "evaluated"}


def _sum(m: np.ndarray, pv: np.ndarray) -> dict:
    return {"cells": int(m.sum()), "pore_volume": float(pv[m].sum())}


def mobile_water(s: dict, contacts: list[dict], tables: dict[int, float]) -> dict:
    """The rows for initial_state's dict `s`; `tables` is table_swcr's."""
    st, sta, dims = s["state"], s["static"], s.get("dims")
    porv = sta.get("PORV")
    if porv is None or "DEPTH" not in sta or not dims:
        raise ST.StateError("the INIT file has no PORV, DEPTH or grid dimensions")
    active = porv > 0
    n = int(active.sum())

    def per_cell(name, of=sta):
        a = of.get(name)
        return None if a is None else a[active] if a.size == porv.size else a if a.size == n else None
    depth, dz, eqln, satn, sw = (per_cell("DEPTH"), per_cell("DZ"), per_cell("EQLNUM"), per_cell("SATNUM"),
                                 per_cell("SWAT", st))
    if depth is None:
        raise ST.StateError("DEPTH and PORV don't cover the same active cells")
    rporv = per_cell("RPORV", st)
    pv, pv_name = (rporv, "RPORV") if rporv is not None else (porv[active], "PORV")
    eql, sat = (np.ones(n, dtype=int) if a is None else a.astype(int) for a in (eqln, satn))
    scaling, swcr, source, why = IV.endpoint_scaling(s), None, None, None
    if scaling is None:
        why = "the INIT file has no LOGIHEAD item for end-point scaling, so which SWCR Flow uses can't be told"
    elif scaling:
        swcr = per_cell("SWCR")
        source, why = ("init", None) if swcr is not None else (
            None, "end-point scaling is on, and the INIT file has no SWCR per cell")
    else:
        source, swcr = "tables", np.array([tables.get(int(k), np.nan) for k in sat], dtype=float)
    if sw is None:
        why = "Flow wrote no SWAT in the initial state"
    by_region = {int(c.get("eqlnum", 1)): c for c in contacts}
    regions = []
    for r in (int(x) for x in np.unique(eql)):
        sel = eql == r
        owc = (by_region.get(r) or {}).get("owc_depth")
        row = {"eqlnum": r, "owc_depth": owc, "cells": int(sel.sum())}
        above = sel & (depth < owc) if owc is not None else None
        reason = why or ("the res model stores no OWC for this region" if above is None else None)
        if reason is None and source == "tables":
            lacking = sorted({int(k) for k in sat[above]} - set(tables))
            if lacking:
                reason = (f"no critical water saturation from the stored tables for SATNUM "
                          f"{', '.join(map(str, lacking))}")
        if reason:
            regions.append({**row, "status": "not_evaluated", "reason": reason})
            continue
        known = np.isfinite(sw) & np.isfinite(swcr)
        excess = np.where(known, sw - np.where(known, swcr, 0.0), -np.inf)
        mobile = above & (excess > IV.SATURATION_TOL)
        top = float(depth[mobile].min()) if mobile.any() else None
        ends = swcr[above & np.isfinite(swcr)]
        cut = IV.depth_bins(depth[sel], dz[sel] if dz is not None else None)
        bins = []
        if cut is not None:
            step, start, idx = cut
            for b in np.unique(idx[above[sel]]):
                m = np.zeros(n, dtype=bool)
                m[np.nonzero(sel)[0][idx == b]] = True
                bins.append({"top": start + b * step, "bottom": start + (b + 1) * step, "above": _sum(m & above, pv),
                             "mobile": _sum(m & mobile, pv)})
        regions.append({**row, "status": "available", "reason": None, "above": _sum(above, pv),
                        "mobile": _sum(mobile, pv), "unknown_cells": int((above & ~known).sum()),
                        "shallowest_depth": top, "height_above_owc": None if top is None else float(owc) - top,
                        "max_excess": float(excess[mobile].max()) if mobile.any() else None,
                        "swcr": {"min": float(ends.min()), "max": float(ends.max())} if ends.size else None,
                        "bin_thickness": cut[0] if cut else None, "bins": bins,
                        "bins_reason": None if cut else IV.NO_THICKNESS})
    system = s.get("unit_system")
    return {"grid": {"dims": list(dims), "active_cells": n}, "unit_system": system,
            "units": {"depth": DEPTH_UNITS.get(system)}, "pore_volume": pv_name, "endpoint_scaling": scaling,
            "swcr_source": source, "saturation_tolerance": IV.SATURATION_TOL, "judged": False, "note": NOTE,
            "regions": regions}


def read_workspace_mobile_water(cfg, deck_id: int) -> dict:
    """The rows of a deck's initialization view, and whether it is still the deck's."""
    def read(con, deck, view, folder, unrst, egrid) -> dict:
        res = con.execute("SELECT res_version_id FROM decks WHERE id = ?", (deck_id,)).fetchone()["res_version_id"]
        contacts = [dict(r) for r in con.execute("SELECT * FROM contacts WHERE version_id = ? ORDER BY eqlnum", (res,))]
        return {**currency(cfg, con, deck_id, view),
                **mobile_water(IV.initial_state(folder), contacts, table_swcr(con, res))}
    return read_view(cfg, deck_id, read)
