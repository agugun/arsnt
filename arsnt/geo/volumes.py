"""Cell volumes of a geo version and their sums by layer, zone or region (#504; G07/G08 of agugun/arsnt-studio#98).

One computation per cell, used by the geo review and by both geo QC notebooks, so their totals agree:

    bulk (gross rock) volume  the cell geometry Core already uses: thickness x dx x dy on a built model's regular
                              areal grid, the corner-point hexahedron (CornerGrid.volumes) on an imported grid
    net rock volume           bulk x NTG
    pore volume               bulk x NTG x PORO

Convention (D1 on #504): PORO is the net porosity, as Core has always taken it, so pore volume = bulk x NTG x PORO.
A model whose PORO is a gross porosity would count NTG twice; nothing here detects that, and the output states the
convention. NTG is 1 where the model has none, and the output says so. No hydrocarbon pore volume (D2): that waits
for saturation data and initialisation QA/QC.

Which cells: active cells (ACTNUM > 0, or every cell without ACTNUM) with a cell geometry. Inactive cells, active
cells without a geometry, and active cells missing PORO or NTG are counted, never folded into the volumes. A group's
rows and the totals are sums over the same cells, so the totals are the same whichever way the cells are grouped.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

CONVENTION = ("pore volume = bulk x NTG x PORO, PORO taken as net porosity; net rock volume = bulk x NTG "
              "(D1 on agugun/arsnt#504)")
UNITS = {"METRIC": {"bulk": "m3", "net": "m3", "pore": "rm3"},
         "FIELD": {"bulk": "ft3", "net": "ft3", "pore": "rft3"}}


# ---------------------------------------------------------------- per cell
def bulk_from_layers(layer_depths: np.ndarray, dx: float, dy: float) -> np.ndarray:
    """A built model's cell bulk volume [k, j, i]: layer thickness x dx x dy on its regular areal grid."""
    ld = np.asarray(layer_depths, dtype=float)
    return (ld[1:] - ld[:-1]) * dx * dy


def cell_volumes(bulk, poro, ntg=None) -> dict[str, np.ndarray]:
    """Bulk, net rock and pore volume of every cell (NaN where a value is missing). ntg None: NTG 1."""
    bulk = np.asarray(bulk, dtype=float)
    net = bulk * (1.0 if ntg is None else np.asarray(ntg, dtype=float))
    return {"bulk": bulk, "net": net, "pore": net * np.asarray(poro, dtype=float)}


# ---------------------------------------------------------------- a version's geometry (review data)
def cell_bulk(data: dict) -> np.ndarray | None:
    """The version's cell bulk volume [k, j, i], or None where the review data has no cell geometry. Read once and
    kept on data: a built model's layer depths and areal grid, else the registered corner-point grid file."""
    if "_bulk" in data:
        return data["_bulk"]
    bulk = None
    shape = (data["nz"], data["ny"], data["nx"])
    if data.get("layer_depths") is not None and data.get("areal"):
        bulk = bulk_from_layers(data["layer_depths"], data["areal"]["dx"], data["areal"]["dy"])
    elif corner_grid(data) is not None:
        bulk = corner_grid(data).volumes()
    if bulk is not None and bulk.shape != shape:
        bulk = None
    data["_bulk"] = bulk
    return bulk


def corner_grid(data: dict):
    """The version's corner-point grid (CornerGrid) from its registered grid file, or None: read once, kept on data.
    The file's sha256 was checked when the review data was loaded."""
    if "_corner_grid" not in data:
        cg = None
        if data.get("_grid_path"):
            from . import array_cache
            try:                                                    # #544: from the grid's derived copy, if any
                cg = array_cache.grid(Path(data["_grid_path"]), data.get("_grid_sha256"), data.get("_array_cache"))
            except (ValueError, KeyError, IndexError, OSError):   # not a corner-point grid Core can read
                cg = None
            if cg is not None and (cg.nx, cg.ny, cg.nz) != (data["nx"], data["ny"], data["nz"]):
                cg = None
        data["_corner_grid"] = cg
    return data["_corner_grid"]


def has_corner_grid(data: dict) -> bool:
    """Whether the version's cell geometry comes from its corner-point grid (#544): a grid Core reads, with the
    version's dimensions. Answers what views exist without computing the geometry (which every such grid has)."""
    return not (data.get("layer_depths") is not None and data.get("areal")) and corner_grid(data) is not None


def cell_geometry(data: dict) -> dict | None:
    """The corner-point grid's cell geometry (geo_import_qc_lib.cell_geometry), computed once and kept on data for
    every view that uses it (#544: grid quality, sections and maps shared one computation); None without a grid."""
    if "_cell_geometry" not in data:
        from ..notebooks import geo_import_qc_lib as iq
        cg = corner_grid(data)
        data["_cell_geometry"] = iq.cell_geometry({"grid": cg}) if cg is not None else None
    return data["_cell_geometry"]


def units(data: dict) -> dict | None:
    """Volume units from the version's unit system; None where it isn't recorded."""
    return UNITS.get(str((data.get("header") or {}).get("unit_system") or "").upper())


# ---------------------------------------------------------------- which cells (#514)
FILTER_MASK = "_filter_mask"                # a review view's cell filter (review_views.filtered): the cells it keeps


def cells_kept(data: dict) -> np.ndarray:
    """The cells a view works over: every cell, or those a review view's cell filter keeps (#514)."""
    m = data.get(FILTER_MASK)
    return np.ones((data["nz"], data["ny"], data["nx"]), dtype=bool) if m is None else m


def active(data: dict) -> np.ndarray:
    """Active cells (ACTNUM > 0, or every cell without ACTNUM) among the cells kept."""
    arr = data["arrays"]
    act = np.asarray(arr["ACTNUM"]) > 0 if "ACTNUM" in arr else np.ones((data["nz"], data["ny"], data["nx"]), dtype=bool)
    return act & cells_kept(data)


def inactive(data: dict) -> np.ndarray:
    """Inactive cells among the cells kept: a cell the filter leaves out is neither active nor inactive here."""
    return cells_kept(data) & ~active(data)


# ---------------------------------------------------------------- sums by group
def _sums(m: np.ndarray, vol: dict, arr: dict) -> dict:
    """Volumes and counts over the cells m."""
    out = {"active_cells": int(m.sum()), "bulk": float(vol["bulk"][m].sum())}
    net, pore = vol["net"][m], vol["pore"][m]
    out["net"] = float(net[np.isfinite(net)].sum())
    out["pore"] = float(pore[np.isfinite(pore)].sum()) if "PORO" in arr else None
    for kw in ("PORO", "NTG"):
        if kw in arr:
            v = np.asarray(arr[kw], dtype=float)[m]
            ok = np.isfinite(v)
            out[f"missing_{kw.lower()}"] = int((~ok).sum())
            out[f"mean_{kw.lower()}_by_cell"] = float(v[ok].mean()) if ok.any() else None
    return out


def _label(v) -> str:
    return f"{int(v)}" if float(v).is_integer() else f"{float(v):g}"


def table(data: dict, by: str, zones: list[dict] | None = None) -> dict:
    """Volumes of the version's active cells by "layer", "zone" (zones: name, first and last layer) or a region
    keyword, with totals over the same cells. data must have a cell geometry (cell_bulk)."""
    arr = data["arrays"]
    shape = (data["nz"], data["ny"], data["nx"])
    bulk = cell_bulk(data)
    act = active(data)
    geom = act & np.isfinite(bulk)
    vol = cell_volumes(bulk, arr.get("PORO", np.full(shape, np.nan)), arr.get("NTG"))
    rows = []
    kept = cells_kept(data)
    if by == "layer":
        k = np.broadcast_to(np.arange(1, data["nz"] + 1)[:, None, None], shape)
        for n in range(1, data["nz"] + 1):
            if (kept & (k == n)).any():           # a layer a cell filter leaves out entirely has no row (#514)
                rows.append({"group": str(n), "layer": n, **_sums(geom & (k == n), vol, arr)})
    elif by == "zone":
        k = np.broadcast_to(np.arange(1, data["nz"] + 1)[:, None, None], shape)
        for z in zones or []:
            m = (k >= z["first"]) & (k <= z["last"])
            if (kept & m).any():
                rows.append({"group": z["zone"], "layers": [z["first"], z["last"]], **_sums(geom & m, vol, arr)})
    else:
        r = np.asarray(arr[by], dtype=float)
        ok = np.isfinite(r)
        for v in np.unique(r[geom & ok]):
            rows.append({"group": _label(v), "region": int(v) if float(v).is_integer() else float(v),
                         **_sums(geom & (r == v), vol, arr)})
        if (geom & ~ok).any():                    # active cells with no region value: their own row, so totals add up
            rows.append({"group": "no value", "region": None, **_sums(geom & ~ok, vol, arr)})
    notes = []
    if "NTG" not in arr:
        notes.append("no NTG in this model: NTG 1, net rock volume equals bulk volume")
    if "PORO" not in arr:
        notes.append("no PORO in this model: no pore volume")
    if units(data) is None:
        notes.append("the version records no unit system: volumes are in its grid's length unit cubed")
    return {"by": by, "units": units(data), "convention": CONVENTION, "rows": rows,
            "totals": _sums(geom, vol, arr),
            "cells": {"inactive": int(inactive(data).sum()), "no_geometry": int((act & ~np.isfinite(bulk)).sum())},
            "notes": notes}


METRICS = ("active_cells", "bulk", "net", "pore")


def compare(this: dict, base: dict) -> list[dict]:
    """Two versions' tables (same by), matched by group: never by position. A group in one version only says so."""
    b = {r["group"]: r for r in base["rows"]}
    t = {r["group"]: r for r in this["rows"]}
    out = []
    for g in [r["group"] for r in this["rows"]] + [r["group"] for r in base["rows"] if r["group"] not in t]:
        x, y = t.get(g), b.get(g)
        row = {"group": g, "in": "both" if x and y else ("this" if x else "base")}
        for m in METRICS:
            xv, yv = (x or {}).get(m), (y or {}).get(m)
            row[m] = {"this": xv, "base": yv,
                      "difference": None if xv is None or yv is None else xv - yv}
        out.append(row)
    return out
