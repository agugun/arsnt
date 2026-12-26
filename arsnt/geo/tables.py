"""Grid summary and cell property tables of a geo version (#516; GT01 and GT02 of agugun/arsnt-studio#98, rules
Geo.GRID and Geo.PROP).

GT01 (`summary`): one row per item, each with a stable key, a label, the value, its unit and where Core read it.
Nothing is inferred: Core records no CRS and no depth datum, so both say "not recorded" (D3 on #516).

GT02 (`cells`): one row per cell in global-index order, a page at a time (D2: 200 rows by default, at most 1,000).
  ijk           1-based, as in the deck
  global_index  i + nx * (j + ny * k), 0-based on 0-based i, j, k (rule Geo.GRID): a row's stable ID
  active_index  0-based among the active cells in global order; None for an inactive cell
  depth, bulk_volume, pore_volume   from Core's cell geometry (#506) and volumes (#504); None without a geometry
  values        each property and region keyword's stored value; a missing value (NaN) is None, never 0. An inactive
                cell's stored values are shown as stored, with active False.
Each keyword's source (`sources`): the file Core holds it in, imported or built (with whether its sha256 still matches
the registered one), or a constant.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import grid_quality as GQ
from . import volumes as VOL

DEFAULT_LIMIT = 200          # D2 on #516: rows per page, a transport cap and not an engineering value
MAX_LIMIT = 1000
NOT_RECORDED = "not recorded"
GLOBAL_INDEX = "i + nx * (j + ny * k), 0-based (i, j, k from 0)"
ACTIVE_INDEX = "0-based among the active cells in global order; none for an inactive cell"


# ---------------------------------------------------------------- where each keyword comes from
def sources(con, version_id: int, data: dict) -> dict:
    """{keyword: source} for the version's stored keywords: its geo_properties (file or constant), an imported grid's
    region files and its ACTNUM in the grid file. kind: imported, built or constant."""
    from ..core import models
    from ..core.files import sha256_of
    h = models.header(con, "geo", version_id)
    gi = (h.get("spec_json") or {}).get("grid_import") if isinstance(h.get("spec_json"), dict) else None
    kind = "imported" if gi else "built" if not data.get("db_only") else "stored"

    def from_file(path, sha):
        return {"kind": kind, "file": Path(path).name,
                "sha256_matches": bool(Path(path).is_file() and sha256_of(path) == sha)}
    out = {}
    for p in con.execute("SELECT g.keyword, g.const_value, f.path, f.sha256 FROM geo_properties g LEFT JOIN files f "
                         "ON f.id = g.file_id WHERE g.version_id = ? ORDER BY g.keyword", (version_id,)):
        if p["path"] is not None:
            out[p["keyword"]] = from_file(p["path"], p["sha256"])
        elif p["const_value"] is not None:
            out[p["keyword"]] = {"kind": "constant", "value": float(p["const_value"])}
    for kw, fid in sorted(((gi or {}).get("regions") or {}).items()):
        r = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (fid,)).fetchone()
        if r:
            out[kw] = from_file(r["path"], r["sha256"])
    if "ACTNUM" not in out and h.get("grid_file_id"):
        g = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (h["grid_file_id"],)).fetchone()
        if g:
            out["ACTNUM"] = {**from_file(g["path"], g["sha256"]), "in": "grid file"}
    return out


def source_text(s: dict | None) -> str:
    if not s:
        return NOT_RECORDED
    if s["kind"] == "constant":
        return f"constant {s['value']:g}"
    what = {"imported": "imported file", "built": "file written by the build", "stored": "stored file"}[s["kind"]]
    return (f"{what} {s['file']}" + (f" ({s['in']})" if s.get("in") else "")
            + ("" if s["sha256_matches"] else ", changed since it was registered (sha256 differs): not read"))


# ---------------------------------------------------------------- GT01
def _row(key, label, value, unit=None, source=None) -> dict:
    return {"key": key, "label": label, "value": NOT_RECORDED if value is None else value, "unit": unit,
            "source": source}


def _grid_keywords(data: dict) -> dict:
    """GRIDUNIT, MAPUNITS and MAPAXES as the registered grid file records them; {} without one."""
    path = data.get("_grid_path")
    if not path:
        return {}
    from .cells import read_keywords
    kw = read_keywords(path, {"GRIDUNIT", "MAPUNITS", "MAPAXES"})
    return {k: " ".join(x for x in (t.strip("'\"") for t in v) if x) for k, v in kw.items()}


def summary(data: dict, zones: list[dict]) -> dict:
    h = data.get("header") or {}
    gi = (h.get("spec_json") or {}).get("grid_import") if isinstance(h.get("spec_json"), dict) else None
    act = VOL.active({**data, VOL.FILTER_MASK: None})
    n = int(act.size)
    length = GQ.length_unit(data)
    if gi:
        origin = (f"imported ({gi.get('format')}) from " + ", ".join(Path(f).name for f in gi.get("files") or [])
                  if gi.get("files") else f"imported ({gi.get('format')})")
    elif not data.get("db_only"):
        origin = "built by ARSNT from tops and logs"
    else:
        origin = "read from the database alone (no QC payload)"
    if gi:
        coords = ("map coordinates" if gi.get("map_coords", True)
                  else "grid coordinates, located on the map through MAPAXES")
    elif data.get("areal"):
        a = data["areal"]
        coords = f"regular areal grid: origin ({a['x0']:g}, {a['y0']:g}), cells {a['dx']:g} x {a['dy']:g}"
    else:
        coords = "cell indices only (no cell positions in the review data)"
    gk = _grid_keywords(data)
    header, grid = "version header", "grid file"
    rows = [_row("model", "Model", data.get("model_name"), source=header),
            _row("version", "Version", data.get("version"), source=header),
            _row("version_id", "Version id", data.get("version_id"), source=header),
            _row("status", "Status", h.get("status"), source=header),
            _row("origin", "Origin", origin, source="import record" if gi else header),
            _row("grid_type", "Grid type", h.get("grid_type"), source=header),
            _row("nx", "NX", data["nx"], source=header), _row("ny", "NY", data["ny"], source=header),
            _row("nz", "NZ", data["nz"], source=header),
            _row("cells_total", "Cells", n, source="NX x NY x NZ"),
            _row("cells_active", "Active cells", int(act.sum()),
                 source="ACTNUM > 0" if "ACTNUM" in data["arrays"] else "every cell (no ACTNUM)"),
            _row("cells_inactive", "Inactive cells", n - int(act.sum()),
                 source="ACTNUM 0" if "ACTNUM" in data["arrays"] else "none (no ACTNUM)"),
            _row("unit_system", "Unit system", h.get("unit_system"), source=header),
            _row("length_unit", "Length unit", length, source="unit system"),
            _row("coordinates", "Coordinates", coords, source="import record" if gi else "areal grid"),
            _row("mapaxes", "MAPAXES", gk.get("MAPAXES") or ("none in the grid file" if gk or gi else None),
                 source=grid if data.get("_grid_path") else None),
            _row("gridunit", "GRIDUNIT", gk.get("GRIDUNIT") or ("none in the grid file" if gk or gi else None),
                 source=grid if data.get("_grid_path") else None),
            _row("mapunits", "MAPUNITS", gk.get("MAPUNITS") or ("none in the grid file" if gk or gi else None),
                 source=grid if data.get("_grid_path") else None),
            _row("depth_convention", "Depth convention", "positive down (true vertical depth)", unit=length,
                 source="ZCORN and the layer depths, as Eclipse writes them"),
            _row("crs", "Coordinate reference system", None, source="Core records none (D3)"),
            _row("depth_datum", "Depth datum", None, source="Core records none (D3)")]
    if zones:
        rows.append(_row("zones", "Zones", ", ".join(f"{z['zone']} (layers {z['first']}-{z['last']})" for z in zones),
                         source="model spec"))
    src = data.get("sources") or {}
    for kw in ["ACTNUM", *data["keywords"]] if "ACTNUM" in data["arrays"] else data["keywords"]:
        rows.append(_row(f"property:{kw}", kw, source_text(src.get(kw)), source="property record"))
    return {"rows": rows, "sources": {k: src.get(k) for k in data["keywords"]}}


# ---------------------------------------------------------------- GT02
def page_of(data: dict, kept: np.ndarray, cell: list[int], limit: int) -> int | None:
    """The offset of the page holding a 1-based cell among the cells kept, None when it isn't kept."""
    i, j, k = (int(c) - 1 for c in cell)
    g = i + data["nx"] * (j + data["ny"] * k)
    order = np.flatnonzero(kept.ravel())
    pos = int(np.searchsorted(order, g))
    if pos >= order.size or order[pos] != g:
        return None
    return pos // limit * limit


def _value(v):
    if not np.isfinite(v):
        return None
    return int(v) if float(v).is_integer() else float(v)


def cells(data: dict, offset: int, limit: int) -> dict:
    """A page of rows over the cells kept (every cell, or a cell filter's: VOL.cells_kept), in global-index order."""
    nx, ny, nz = data["nx"], data["ny"], data["nz"]
    kept = VOL.cells_kept(data).ravel()
    act = VOL.active({**data, VOL.FILTER_MASK: None}).ravel()
    active_index = np.where(act, np.cumsum(act) - 1, -1)
    order = np.flatnonzero(kept)
    page = order[offset:offset + limit]
    g = GQ.geometry(data)
    depth = bulk = pore = None
    if g is not None:
        depth, bulk = np.asarray(g["depth"], float).ravel(), np.asarray(g["bulk_volume"], float).ravel()
        if "PORO" in data["arrays"]:
            pore = np.asarray(VOL.cell_volumes(g["bulk_volume"], data["arrays"]["PORO"],
                                               data["arrays"].get("NTG"))["pore"], float).ravel()
    arrs = {kw: np.asarray(data["arrays"][kw], float).ravel() for kw in data["keywords"]}
    rows = []
    for n in page:
        k, rem = divmod(int(n), nx * ny)
        j, i = divmod(rem, nx)
        rows.append({"id": int(n), "ijk": [i + 1, j + 1, k + 1], "global_index": int(n),
                     "active_index": int(active_index[n]) if act[n] else None, "active": bool(act[n]),
                     "depth": None if depth is None else _value(depth[n]),
                     "bulk_volume": None if bulk is None else _value(bulk[n]),
                     "pore_volume": None if pore is None else _value(pore[n]),
                     "values": {kw: _value(a[n]) for kw, a in arrs.items()}})
    vu = VOL.units(data) or {}
    return {"rows": rows, "total": int(order.size), "offset": offset, "limit": limit, "keywords": data["keywords"],
            "units": {"depth": GQ.length_unit(data), "bulk_volume": vu.get("bulk"), "pore_volume": vu.get("pore")},
            "units_recorded": bool(vu), "geometry": g is not None,
            "sources": {k: (data.get("sources") or {}).get(k) for k in data["keywords"]},
            "global_index": GLOBAL_INDEX, "active_index": ACTIVE_INDEX, "grid": [nx, ny, nz]}


# ---------------------------------------------------------------- GT03 (#526)
def property_stats(data: dict, region_keywords: list[str], by: str | None = None, weight: str = "cells") -> dict:
    """GT03 (#526): Core's statistics (distributions.stats, #500) of every property keyword, over the version's
    active cells with a value, or split by a region keyword's IDs (D2: the same as #514's filter on that ID). data may
    carry a cell filter (VOL.FILTER_MASK, D4): the rows are then over its cells. A region keyword has no row of its
    own, and a region ID with no active cell gives none (D5). The weight and percentile method are stated once (D3);
    each row has stats()'s other fields unchanged."""
    from . import distributions as D
    kept = VOL.cells_kept(data)
    act = VOL.active(data)
    props = [k for k in data["keywords"] if k not in region_keywords]
    if by is None:
        groups = [(None, data)]
    else:
        r = np.asarray(data["arrays"][by], dtype=float)
        ids = np.unique(r[act & np.isfinite(r)])
        groups = [(_value(v), {**data, VOL.FILTER_MASK: kept & (r == v)}) for v in ids]
    rows, method = [], None
    for rid, d in groups:
        for kw in props:
            st = D.stats(data["arrays"][kw], d, weight, False, kw)
            method = st.pop("percentiles")
            st.pop("weight")
            rows.append({"keyword": kw, "region": None if by is None else {"kw": by, "id": rid}, **st})
    return {"rows": rows, "by": by, "weight": weight, "keywords": props,
            "percentiles": method or ("Pn: n % of the " + ("cells" if weight == "cells" else "pore volume")
                                      + " below (P10 low)"),
            "basis": ("over the active cells with a value" + (f", by {by} ID (the cells with that ID)" if by else "")
                      + "; statistics as the distributions view gives them (linear values), weighted "
                      + ("by cell" if weight == "cells" else "by pore volume"))}
