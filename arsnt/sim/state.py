"""A run's restart state as bounded slices (#546): `arsnt results state <run> --json`.

Read-only. Without a slice asked for, the run's report steps and the cell keywords at each step are listed, from the
UNRST's headers and array index; with one, one keyword at one step is read and one layer, row or column of it returned.

- A **cell keyword** is a numeric array of a report step with one value per active cell, as the restart file writes
  it. Nothing is derived: SOIL is listed only if the file has it.
- A **slice** is one layer (K), row (J) or column (I) of the grid, by 1-based cell index, as global cells: an inactive
  cell (EGRID ACTNUM 0) is null, never 0. A value the file holds as NaN or infinity is null too, and counted apart.
- **Units** are the Eclipse convention for the restart header's unit system (#546, maintainer's decision): the file
  records the unit system, not each array's unit. A keyword or unit system outside Core's table says so.
- **Provenance**: the run, its UNRST and EGRID paths, sizes and modification times, and the step's date. The files
  aren't hashed (#546, maintainer's decision).
- **Bounded**: only the asked step's array of the asked keyword is read, and of it only the slice's cells (#584): the
  UNRST's record headers are walked to that array, which must agree with opm.io's index of the step (name, count,
  type) or the slice is refused, and only the data records the slice's cells fall in are read. The slice's active
  indices come from ACTNUM's running count one layer at a time; no full-grid value array is built. ACTNUM itself is
  read whole, once per answer, with the grid dimensions from GRIDHEAD (#594). Only the slice is returned.
- **Well connections** (#558): a slice also gives the step's well connections that lie in it, read from the restart
  file's ZWEL, IWEL and ICON only (what OPM Flow connected, not the deck's COMPDAT), with ICON's status as written
  and opm-common's label for it. Connections in local grids are not read.
- **Regions** (#573): the run's INIT file of the same case gives the region numbers OPM Flow used, as its integer cell
  keywords whose names end in NUM (FIPNUM, SATNUM, EQLNUM, ...), as written; Core doesn't choose which count as
  regions. The listing gives each with its values and cells per value; a slice can be asked within one region (one
  keyword, one value), with the cells outside it null, counted apart from inactive ones, and the stats over the
  region's cells only. Nothing is read from the deck or the geo version.
- **The geo model's QC findings** (#578): where the run's grid has its geo version's dimensions (#550), the listing
  gives that version's QC findings with status warn or fail that name cells or layers, as its QC run wrote them in
  qc_summary.json (#497's `affects`, bounded at 1,000 cells per finding). Passed through: nothing is re-evaluated,
  no QC is run, the file isn't hashed.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np

from ..contract import database_state
from ..core import db
from . import eclbin

# INTEHEAD: unit system, grid dimensions, active cells, date of the report step (day, month, year)
IH_UNITS, IH_NX, IH_NY, IH_NZ, IH_NACTIVE, IH_DAY, IH_MONTH, IH_YEAR = 2, 8, 9, 10, 11, 64, 65, 66
UNIT_SYSTEMS = {1: "METRIC", 2: "FIELD", 3: "LAB", 4: "PVT-M"}
# The Eclipse convention, per keyword and unit system: what the restart arrays are written in
FRACTION = {"METRIC": "fraction", "FIELD": "fraction"}
UNITS = {
    "PRESSURE": {"METRIC": "barsa", "FIELD": "psia"},
    "SWAT": FRACTION, "SGAS": FRACTION, "SOIL": FRACTION,
    "RS": {"METRIC": "sm3/sm3", "FIELD": "Mscf/stb"},
    "RV": {"METRIC": "sm3/sm3", "FIELD": "stb/Mscf"},
    # Flow's phase densities and saturation pressures (#751)
    **{k: {"METRIC": "kg/m3", "FIELD": "lb/ft3"} for k in ("OIL_DEN", "GAS_DEN", "WAT_DEN")},
    **{k: {"METRIC": "barsa", "FIELD": "psia"} for k in ("PBUB", "PDEW")},
}
NUMERIC = ("INTE", "REAL", "DOUB")
# Well arrays (#558), by opm-common's own definitions (opm/output/eclipse/VectorItems/intehead.hpp, well.hpp and
# connection.hpp): INTEHEAD sizes; IWEL's number of connections; ICON's cell (1-based I, J, K) and status
IH_NWELLS, IH_NCWMAX, IH_NIWELZ, IH_NZWELZ, IH_NICONZ = 16, 17, 24, 27, 32
IW_NCONN = 4
IC_I, IC_J, IC_K, IC_STATUS = 1, 2, 3, 5
AXES = {"layer": "K", "row": "J", "column": "I"}


class StateError(ValueError):
    """A request this run can't answer, with the reason."""


def _restart(path: Path):
    from opm.io.ecl import ERst
    return ERst(str(path))


def _file(path: Path) -> dict:
    st = path.stat()
    return {"path": str(path), "size_bytes": st.st_size,
            "modified": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat(timespec="seconds")}


def run_files(out_dir: str | None) -> tuple[Path, Path]:
    """The run's UNRST and the EGRID of the same case. Refused when either is missing, or there are several cases."""
    if not out_dir or not str(out_dir).strip():
        raise StateError("no output folder is recorded on this run")
    d = Path(out_dir)
    if not d.is_dir():
        raise StateError(f"the run's output folder is not there: {d}")
    unrst = sorted(p for p in d.iterdir() if p.is_file() and p.suffix.upper() == ".UNRST")
    if not unrst:
        raise StateError(f"no unified restart file (.UNRST) in {d}: the run wrote no 3D state")
    if len(unrst) > 1:
        raise StateError(f"several restart files in {d} ({', '.join(p.name for p in unrst)}): which case is the "
                         "run's is not recorded")
    egrid = next((p for p in d.iterdir() if p.is_file() and p.suffix.upper() == ".EGRID"
                  and p.stem.upper() == unrst[0].stem.upper()), None)
    if egrid is None:
        raise StateError(f"no {unrst[0].stem}.EGRID in {d}: the restart arrays can't be placed on cells without it")
    return unrst[0], egrid


def init_file(unrst: Path) -> Path | None:
    """The INIT file of the restart file's case, beside it, or None (#573)."""
    return next((p for p in unrst.parent.iterdir() if p.is_file() and p.suffix.upper() == ".INIT"
                 and p.stem.upper() == unrst.stem.upper()), None)


def _region_keywords(f, nactive: int) -> list[str]:
    return [a[0] for a in f.arrays if a[1].name == "INTE" and a[0].upper().endswith("NUM") and int(a[2]) == nactive]


def _init(init: Path | None, unrst: Path, dims: tuple, actnum: np.ndarray):
    """The run's INIT file, opened and checked against its EGRID: (EclFile, region keywords). Refused with the
    reason when it's missing or for another grid."""
    from opm.io.ecl import EclFile
    if init is None:
        raise StateError(f"no {unrst.stem}.INIT in {unrst.parent}: the run's region numbers are in its INIT file")
    f = EclFile(str(init))
    if "INTEHEAD" not in [a[0] for a in f.arrays]:
        raise StateError(f"{init.name} has no INTEHEAD: its grid can't be checked against the EGRID")
    ih = np.asarray(f["INTEHEAD"])
    idims, nact = (int(ih[IH_NX]), int(ih[IH_NY]), int(ih[IH_NZ])), int(ih[IH_NACTIVE])
    if idims != dims:
        raise StateError(f"{init.name} is for a {' x '.join(map(str, idims))} grid, the EGRID is "
                         f"{' x '.join(map(str, dims))}")
    if nact != int(actnum.sum()):
        raise StateError(f"{init.name} has {nact} active cells, the EGRID has {int(actnum.sum())}")
    return f, _region_keywords(f, nact)


def regions(unrst: Path, dims: tuple, actnum: np.ndarray) -> dict:
    """The listing's regions (#573): each NUM keyword of the INIT file with its values and the cells per value; null
    with the reason where the INIT can't be read."""
    init = init_file(unrst)
    try:
        f, kws = _init(init, unrst, dims, actnum)
    except StateError as e:
        return {"regions": None, "regions_reason": str(e)}
    out = []
    for kw in kws:
        vals, counts = np.unique(np.asarray(f[kw], dtype=np.int64), return_counts=True)
        out.append({"keyword": kw, "values": [{"value": int(v), "cells": int(c)} for v, c in zip(vals, counts)]})
    return {"regions": out, "init": _file(init)}


def parse_region(text: str | None) -> tuple[str, int] | None:
    """--region NAME=N: one NUM keyword and one value (#573, D4)."""
    if text is None:
        return None
    name, eq, value = str(text).partition("=")
    name, value = name.strip().upper(), value.strip()
    if not eq or not name or not value:
        raise StateError(f"a region is NAME=N, e.g. FIPNUM=2, not {text!r}")
    if not name.endswith("NUM"):
        raise StateError(f"a region is an INIT keyword whose name ends in NUM (FIPNUM, SATNUM, ...), not {name}")
    if "," in value or " " in value:
        raise StateError(f"one region per slice: {name}={value} names several values")
    try:
        return name, int(value)
    except ValueError:
        raise StateError(f"a region value is an integer, not {value!r}") from None


def _region_mask(unrst: Path, dims: tuple, actnum: np.ndarray, region: tuple[str, int]) -> tuple[np.ndarray, Path]:
    """The global cells of one region, from the run's INIT file; refused with the reason (#573, D3)."""
    kw, value = region
    init = init_file(unrst)
    f, kws = _init(init, unrst, dims, actnum)
    if kw not in kws:
        raise StateError(f"{init.name} has no integer cell keyword {kw}; its NUM keywords are "
                         f"{', '.join(kws) or 'none'}")
    nums = np.asarray(f[kw], dtype=np.int64)
    if not (nums == value).any():
        held = np.unique(nums)
        raise StateError(f"{kw} in {init.name} holds no cell with value {value}; it holds "
                         f"{', '.join(map(str, held)) or 'none'}")
    full = np.zeros(actnum.size, bool)
    full[actnum] = nums == value
    return full, init


def _grid(egrid: Path) -> tuple[tuple[int, int, int], np.ndarray]:
    """The run grid's dimensions, from the EGRID's GRIDHEAD (items 2-4, as opm-common's EGrid takes them), and its
    ACTNUM as a mask, read once and compared with 0 as written (#594): opm.io's EGrid would read ACTNUM again."""
    from opm.io.ecl import EclFile
    f = EclFile(str(egrid))
    names = [a[0] for a in f.arrays]
    if "GRIDHEAD" not in names:
        raise StateError(f"{egrid.name} has no GRIDHEAD, so no grid dimensions")
    gh = np.asarray(f["GRIDHEAD"])
    dims = tuple(int(v) for v in gh[1:4])
    if len(dims) != 3 or min(dims) < 1:
        raise StateError(f"{egrid.name}: GRIDHEAD gives no grid dimensions ({', '.join(map(str, gh[1:4].tolist()))})")
    nx, ny, nz = dims
    actnum = (np.asarray(f["ACTNUM"]) != 0) if "ACTNUM" in names else np.ones(nx * ny * nz, bool)
    if actnum.size != nx * ny * nz:
        raise StateError(f"{egrid.name}: ACTNUM has {actnum.size} values for a {nx} x {ny} x {nz} grid")
    return (nx, ny, nz), actnum


def _header(rst, step: int) -> dict:
    ih = np.asarray(rst["INTEHEAD", step])
    dh = np.asarray(rst["DOUBHEAD", step]) if any(a[0] == "DOUBHEAD" for a in rst.arrays(step)) else None
    try:
        date = dt.date(int(ih[IH_YEAR]), int(ih[IH_MONTH]), int(ih[IH_DAY])).isoformat()
    except ValueError:
        date = None
    return {"index": int(step), "date": date,
            "elapsed_days": float(dh[0]) if dh is not None and len(dh) and math.isfinite(dh[0]) else None,
            "unit_system": UNIT_SYSTEMS.get(int(ih[IH_UNITS])),
            "dims": (int(ih[IH_NX]), int(ih[IH_NY]), int(ih[IH_NZ])), "nactive": int(ih[IH_NACTIVE])}


def _checked(head: dict, dims: tuple, actnum: np.ndarray, unrst: Path, egrid: Path) -> None:
    if head["dims"] != dims:
        raise StateError(f"report step {head['index']} of {unrst.name} is for a "
                         f"{' x '.join(map(str, head['dims']))} grid, {egrid.name} is {' x '.join(map(str, dims))}")
    if head["nactive"] != int(actnum.sum()):
        raise StateError(f"report step {head['index']} of {unrst.name} has {head['nactive']} active cells, "
                         f"{egrid.name} has {int(actnum.sum())}")


def unit(keyword: str, unit_system: str | None) -> dict:
    """The keyword's unit by the Eclipse convention, or why it isn't given."""
    if unit_system is None:
        return {"unit": None, "reason": "the restart header names no unit system Core knows"}
    u = UNITS.get(keyword.upper(), {}).get(unit_system)
    if u is None:
        return {"unit": None, "reason": f"{keyword} in {unit_system} is not in Core's Eclipse unit convention table"}
    return {"unit": u, "convention": f"Eclipse {unit_system}"}


def _cell_keywords(rst, step: int, nactive: int) -> list[str]:
    return [a[0] for a in rst.arrays(step) if a[1].name in NUMERIC and int(a[2]) == nactive]


def listing(unrst: Path, egrid: Path, grid_out: dict | None = None) -> dict:
    """The run's report steps and the cell keywords at each, from the headers and the array index only. grid_out, if
    given, receives the run grid's dims and ACTNUM as read here (for the link to its geo version, #550)."""
    dims, actnum = _grid(egrid)
    rst = _restart(unrst)
    steps, systems = [], set()
    for s in rst.report_steps:
        head = _header(rst, s)
        _checked(head, dims, actnum, unrst, egrid)
        systems.add(head["unit_system"])
        steps.append({"index": head["index"], "date": head["date"], "elapsed_days": head["elapsed_days"],
                      "keywords": _cell_keywords(rst, s, head["nactive"])})
    system = next(iter(systems)) if len(systems) == 1 else None
    if grid_out is not None:
        grid_out.update(dims=dims, actnum=actnum)
    reg = regions(unrst, dims, actnum)
    files = {"UNRST": _file(unrst), "EGRID": _file(egrid), **({"INIT": reg.pop("init")} if "init" in reg else {})}
    return {"files": files, "grid": {"dims": list(dims), "active_cells": int(actnum.sum())},
            "unit_system": system, "steps": steps, **reg}


def _plane(dims: tuple, axis: str, index: int) -> tuple[np.ndarray, list[str]]:
    """Global cell indices of the slice, as rows x columns, and what rows and columns run along (i fastest, then j,
    then k); only the slice's own indices are made (#584)."""
    nx, ny, nz = dims
    n = {"layer": nz, "row": ny, "column": nx}[axis]
    if not 1 <= index <= n:
        raise StateError(f"{AXES[axis]} {index} is outside the grid: {AXES[axis]} runs 1 to {n}")
    i, j, k = np.arange(nx), np.arange(ny), np.arange(nz)
    if axis == "layer":
        return (index - 1) * nx * ny + j[:, None] * nx + i[None, :], ["J", "I"]
    if axis == "row":
        return k[:, None] * nx * ny + (index - 1) * nx + i[None, :], ["K", "I"]
    return k[:, None] * nx * ny + j[None, :] * nx + (index - 1), ["K", "J"]


def _active_index(actnum: np.ndarray, dims: tuple, cells: np.ndarray) -> np.ndarray:
    """Each active cell of the slice's index in the restart arrays (one value per active cell, in global order), -1
    for an inactive one: ACTNUM's running count, taken one layer at a time (#584 D3)."""
    nx, ny, _ = dims
    per = nx * ny
    out = np.full(cells.shape, -1, dtype=np.int64)
    before = 0                                           # active cells in the layers below the one counted
    layers = cells // per
    for k in range(int(layers.max()) + 1):
        layer = actnum[k * per:(k + 1) * per]
        here = layers == k
        if here.any():
            run = np.cumsum(layer) - 1                   # one layer's running count
            pos = cells[here] - k * per
            out[here] = np.where(layer[pos], before + run[pos], -1)
        before += int(np.count_nonzero(layer))
    return out


def _slice_values(unrst: Path, rst, step: int, keyword: str, aidx: np.ndarray) -> np.ndarray:
    """The keyword's values at the slice's active indices (NaN where -1), read from the UNRST directly (#584 D1),
    after checking the array found is the one opm.io's index lists for the step (D2): refused otherwise."""
    listed = [(a[0], a[1].name, int(a[2])) for a in rst.arrays(step) if a[0] == keyword]
    try:
        arr = eclbin.locate(unrst, step, keyword)
    except eclbin.ReadError as e:
        raise StateError(f"the slice can't be read: {e}") from None
    if not listed or (arr.name, arr.kind, arr.count) != listed[0]:
        want = f"{listed[0][0]}, {listed[0][1]}, {listed[0][2]} values" if listed else "nothing"
        raise StateError(f"the slice can't be read: {unrst.name}'s {keyword} in report step {step} is "
                         f"{arr.kind} with {arr.count} values where opm.io's index lists {want}")
    on = aidx >= 0
    order = np.argsort(aidx[on], kind="stable")
    wanted = aidx[on][order]
    try:
        got = eclbin.read_values(unrst, arr, wanted)
    except eclbin.ReadError as e:
        raise StateError(f"the slice can't be read: {e}") from None
    vals = np.full(aidx.shape, np.nan)
    placed = np.empty(len(wanted))
    placed[order] = got
    vals[on] = placed
    return vals


def state_slice(unrst: Path, egrid: Path, step: int, keyword: str, axis: str, index: int,
                region: tuple[str, int] | None = None) -> dict:
    """One keyword at one report step, on one layer, row or column; inactive cells null. With region (keyword,
    value), within that region only: the cells outside it null and counted apart (#573)."""
    if axis not in AXES:
        raise StateError(f"a slice is a layer, row or column, not {axis!r}")
    dims, actnum = _grid(egrid)
    rst = _restart(unrst)
    if step not in list(rst.report_steps):
        raise StateError(f"{unrst.name} has no report step {step}; it has {', '.join(map(str, rst.report_steps))}")
    head = _header(rst, step)
    _checked(head, dims, actnum, unrst, egrid)
    kws = _cell_keywords(rst, step, head["nactive"])
    if keyword not in kws:
        raise StateError(f"report step {step} of {unrst.name} has no cell keyword {keyword}; it has "
                         f"{', '.join(kws) or 'none'}")
    cells, along = _plane(dims, axis, index)
    vals = _slice_values(unrst, rst, step, keyword, _active_index(actnum, dims, cells))
    files = {"UNRST": _file(unrst), "EGRID": _file(egrid)}
    inside, echo = np.ones(actnum.size, bool), {}
    if region is not None:
        inside, init = _region_mask(unrst, dims, actnum, region)
        files["INIT"] = _file(init)
    on = actnum[cells]
    mine = on & inside[cells]
    finite = mine & np.isfinite(vals)
    shown = [[float(v) if ok else None for v, ok in zip(row, oks)] for row, oks in zip(vals, finite)]
    stats = {"min": float(vals[finite].min()) if finite.any() else None,
             "max": float(vals[finite].max()) if finite.any() else None,
             "count": int(finite.sum()), "inactive": int((~on).sum()), "non_finite": int((mine & ~finite).sum())}
    if region is not None:
        stats["outside_region"] = int((on & ~mine).sum())
        echo = {"region": {"keyword": region[0], "value": region[1], "cells_in_slice": int(mine.sum())}}
    return {"files": files,
            "grid": {"dims": list(dims), "active_cells": int(actnum.sum())},
            "unit_system": head["unit_system"],
            "step": {"index": head["index"], "date": head["date"], "elapsed_days": head["elapsed_days"]},
            "keyword": keyword, **unit(keyword, head["unit_system"]),
            "slice": {"axis": axis, "index": index, "rows": along[0], "columns": along[1],
                      "shape": [int(cells.shape[0]), int(cells.shape[1])]},
            **echo, "values": shown, "stats": stats, **well_connections(rst, step, dims, axis, index)}


def status_label(status: int) -> str:
    """opm-common's reading of ICON's connection status (VectorItems/connection.hpp): > 0 open, shut otherwise."""
    return "open" if status > 0 else "shut"


def well_connections(rst, step: int, dims: tuple, axis: str | None = None, index: int | None = None) -> dict:
    """The report step's well connections as the restart file records them, in the order written; with an axis and
    index, only those in that layer, row or column. {"connections": [...]} or, where they can't be read exactly,
    {"connections": None, "connections_reason": why}. Sizes not matching INTEHEAD are never trimmed."""
    names = [a[0] for a in rst.arrays(step)]
    ih = np.asarray(rst["INTEHEAD", step])
    out: dict = {}
    if "LGRNAMES" in names:
        out["connections_note"] = "the restart file has local grids: connections in them are not read"
    nw, ncw, niw, nzw, nic = (int(ih[i]) for i in (IH_NWELLS, IH_NCWMAX, IH_NIWELZ, IH_NZWELZ, IH_NICONZ))
    if nw == 0:
        return {**out, "connections": []}

    def unread(why):
        return {**out, "connections": None, "connections_reason": f"report step {step}: {why}: connections not read"}
    missing = [k for k in ("ZWEL", "IWEL", "ICON") if k not in names]
    if missing:
        return unread(f"INTEHEAD gives {nw} wells but the file has no {', '.join(missing)}")
    if niw <= IW_NCONN or nic <= IC_STATUS or nzw < 1 or ncw < 0:
        return unread(f"INTEHEAD gives {niw} IWEL items, {nic} ICON items and {nzw} ZWEL words per well, too few "
                      "to hold a well's connections")
    zwel, iwel, icon = list(rst["ZWEL", step]), np.asarray(rst["IWEL", step]), np.asarray(rst["ICON", step])
    sizes = {"ZWEL": (len(zwel), nw * nzw), "IWEL": (iwel.size, nw * niw), "ICON": (icon.size, nw * ncw * nic)}
    wrong = [f"{k} has {got} values, INTEHEAD gives {want}" for k, (got, want) in sizes.items() if got != want]
    if wrong:
        return unread("; ".join(wrong))
    nx, ny, nz = dims
    names_w = [str(zwel[w * nzw]).strip() for w in range(nw)]
    nconn = iwel.reshape(nw, niw)[:, IW_NCONN].astype(int)
    bad = np.flatnonzero((nconn < 0) | (nconn > ncw))
    if bad.size:
        w = int(bad[0])
        return unread(f"well {names_w[w]} has {int(nconn[w])} connections, INTEHEAD allows {ncw}")
    used = np.arange(ncw)[None, :] < nconn[:, None]           # each well's first NConn slots, in the order written
    items = icon.reshape(nw, ncw, nic)[used]                  # wells in order, then connections in order
    well_of = np.repeat(np.arange(nw), nconn)
    slot_of = np.concatenate([np.arange(n) for n in nconn]) if nw else np.zeros(0, int)
    ijk = items[:, [IC_I, IC_J, IC_K]].astype(int)
    outside = np.flatnonzero(((ijk < 1) | (ijk > np.array([nx, ny, nz]))).any(axis=1))
    if outside.size:
        r = int(outside[0])
        i, j, k = (int(v) for v in ijk[r])
        return unread(f"well {names_w[well_of[r]]}'s connection {int(slot_of[r]) + 1} is at ({i}, {j}, {k}), "
                      f"outside the {nx} x {ny} x {nz} grid")
    plane = {"layer": 2, "row": 1, "column": 0}.get(axis)
    keep = np.flatnonzero(ijk[:, plane] == index) if plane is not None else np.arange(len(ijk))
    rows = [{"well": names_w[well_of[r]], "i": int(ijk[r, 0]), "j": int(ijk[r, 1]), "k": int(ijk[r, 2]),
             "status": int(items[r, IC_STATUS]), "status_label": status_label(int(items[r, IC_STATUS]))}
            for r in keep]
    return {**out, "connections": rows}


DIFF_LIST_LIMIT = 1000        # cells listed per kind of ACTNUM difference: a size limit on the answer (#550)


def _geo_actnum(con, file_store, geo_vid: int) -> dict:
    """The geo version's dimensions and ACTNUM, read as Core's geo review reads it (a registered ACTNUM, else the
    grid file's), and nothing else. A derived copy (#544) named by the registered hash is that content; the source
    is hashed only when there is no copy. A changed source is not compared. Nothing is written: no copy is made."""
    from ..core import models
    from ..core.files import sha256_of
    from ..geo import array_cache
    from ..geo.cells import expand, read_keywords
    h = models.header(con, "geo", geo_vid)
    out = {"geo_version_id": geo_vid, "model_name": h["model_name"], "version": h["version"],
           "dims": [h["nx"], h["ny"], h["nz"]] if h["nx"] and h["ny"] and h["nz"] else None}
    if out["dims"] is None:
        return {**out, "actnum": None, "actnum_source": None, "reason": "the geo version has no grid dimensions"}
    n = h["nx"] * h["ny"] * h["nz"]
    cache = array_cache.folder(file_store)

    def registered(path, sha, copy):
        if copy is not None and copy.is_file():
            return True
        return Path(path).is_file() and sha256_of(path) == sha
    row = con.execute("SELECT g.const_value, f.path, f.sha256 FROM geo_properties g LEFT JOIN files f ON f.id = "
                      "g.file_id WHERE g.version_id = ? AND g.keyword = 'ACTNUM'", (geo_vid,)).fetchone()
    if row is not None:
        if row["path"] is None:
            a = np.full(n, float(row["const_value"] or 0.0))
        elif not registered(row["path"], row["sha256"], cache / f"{row['sha256']}.npy"):
            return {**out, "actnum": None, "actnum_source": "registered ACTNUM file",
                    "reason": "the ACTNUM file changed since it was registered (or is missing): not compared"}
        else:                                     # read only: an existing copy is used, none is written
            copy = cache / f"{row['sha256']}.npy"
            a = np.asarray(array_cache.cells(row["path"], row["sha256"], cache if copy.is_file() else None))
        src = "registered ACTNUM"
    else:
        g = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (h["grid_file_id"],)).fetchone() \
            if h.get("grid_file_id") else None
        if g is None:
            return {**out, "actnum": np.ones(n, bool), "actnum_source": "none registered: every cell active"}
        copy = cache / f"{g['sha256']}.grid.npz"
        a = None
        if copy.is_file():
            try:
                with np.load(copy, allow_pickle=False) as z:
                    a = np.asarray(z["actnum"]) if "actnum" in z.files else np.ones(n)
            except (OSError, ValueError, EOFError):
                a = None
        if a is None:
            if not registered(g["path"], g["sha256"], None):
                return {**out, "actnum": None, "actnum_source": "grid file",
                        "reason": "the grid file changed since it was registered (or is missing): not compared"}
            kw = read_keywords(g["path"], {"ACTNUM"})
            a = expand(kw["ACTNUM"], int) if "ACTNUM" in kw else np.ones(n)
        src = "grid file"
    a = np.asarray(a).reshape(-1)
    if a.size != n:
        return {**out, "actnum": None, "actnum_source": src,
                "reason": f"the geo version's ACTNUM has {a.size} values for {n} cells: not compared"}
    return {**out, "actnum": a > 0, "actnum_source": src}


def _ijk(index: np.ndarray, dims: tuple) -> list[list[int]]:
    nx, ny, _ = dims
    return [[int(g % nx) + 1, int(g // nx % ny) + 1, int(g // (nx * ny)) + 1] for g in index]


def compare_grids(run_dims: tuple, run_act: np.ndarray, geo: dict) -> dict:
    """The run's grid against its geo version's, exactly: dimensions, then ACTNUM cell by cell. Geometry is not
    compared. Differing cells listed by I, J, K, up to DIFF_LIST_LIMIT of each kind; the counts are always whole."""
    out = {k: v for k, v in geo.items() if k != "actnum"}
    out["run_dims"] = list(run_dims)
    out["geometry"] = "not compared"
    if geo.get("dims") is None or geo.get("actnum") is None:
        return {**out, "same_dims": None if geo.get("dims") is None else list(run_dims) == geo["dims"],
                "actnum": None}
    if list(run_dims) != geo["dims"]:
        return {**out, "same_dims": False, "actnum": None,
                "reason": "the dimensions differ: ACTNUM not compared"}
    g, r = geo["actnum"], np.asarray(run_act, bool)
    kinds = {"active_in_both": g & r, "active_in_geo_only": g & ~r, "active_in_run_only": ~g & r,
             "inactive_in_both": ~g & ~r}
    counts = {k: int(m.sum()) for k, m in kinds.items()}
    cells = {k: _ijk(np.flatnonzero(kinds[k])[:DIFF_LIST_LIMIT], run_dims)
             for k in ("active_in_geo_only", "active_in_run_only")}
    return {**out, "same_dims": True,
            "actnum": {"counts": counts, "cells": cells, "listed_up_to": DIFF_LIST_LIMIT,
                       "same": counts["active_in_geo_only"] == 0 and counts["active_in_run_only"] == 0}}


QC_STATUSES = ("warn", "fail")    # the findings passed through (#578, maintainer's decision): warn and fail only


def _qc_cells(cells, dims: tuple) -> dict | None:
    """#497's affects.cells, checked: {count, ijk, truncated}, every cell inside the grid; None when malformed."""
    nx, ny, nz = dims
    if not (isinstance(cells, dict) and type(cells.get("count")) is int and isinstance(cells.get("ijk"), list)
            and isinstance(cells.get("truncated"), bool)):
        return None
    ijk = cells["ijk"]
    if not all(isinstance(c, list) and len(c) == 3 and all(type(v) is int for v in c) for c in ijk) \
            or cells["count"] < len(ijk):
        return None
    return {"count": cells["count"], "ijk": ijk, "truncated": cells["truncated"]}


def geo_qc(con, file_store, geo_vid: int, dims: tuple) -> dict:
    """The geo version's QC findings with status warn or fail that name cells or layers (#578), from its
    qc_summary.json as its QC run wrote it; null with the reason where it can't be read. Read only."""
    from ..core import models
    from ..notebooks import runner
    h = models.header(con, "geo", geo_vid)
    path = runner.qc_dir(file_store, h["model_name"], h["version"], kind="geo", version_id=geo_vid) / "qc_summary.json"
    if not path.is_file():
        return {"qc": None, "qc_reason": f"the geo version has no QC summary ({path})"}
    try:
        summary = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as e:
        return {"qc": None, "qc_reason": f"{path.name} can't be read as JSON: {e}"}
    findings = summary.get("findings") if isinstance(summary, dict) else None
    if not isinstance(findings, list):
        return {"qc": None, "qc_reason": f"{path.name} has no findings list"}
    nx, ny, nz = dims
    out = []
    for n, f in enumerate(findings, 1):
        if not isinstance(f, dict) or f.get("status") not in QC_STATUSES:
            continue
        affects = f.get("affects") if isinstance(f.get("affects"), dict) else {}
        cells, layers = affects.get("cells"), affects.get("layers")
        if not cells and not layers:
            continue
        item = {k: f.get(k) for k in ("area", "check", "status", "detail")}
        if cells:
            c = _qc_cells(cells, dims)
            if c is None:
                return {"qc": None, "qc_reason": f"{path.name}: finding {n} ({f.get('check')}) lists its cells in a "
                                                 "form Core doesn't read"}
            bad = next((x for x in c["ijk"] if not (1 <= x[0] <= nx and 1 <= x[1] <= ny and 1 <= x[2] <= nz)), None)
            if bad is not None:
                return {"qc": None, "qc_reason": f"{path.name}: finding {n} ({f.get('check')}) names cell "
                                                 f"({', '.join(map(str, bad))}), outside the {nx} x {ny} x {nz} grid"}
            item["cells"] = c
        if layers:
            if not (isinstance(layers, list) and all(type(k) is int for k in layers)):
                return {"qc": None, "qc_reason": f"{path.name}: finding {n} ({f.get('check')}) lists its layers in a "
                                                 "form Core doesn't read"}
            bad = next((k for k in layers if not 1 <= k <= nz), None)
            if bad is not None:
                return {"qc": None, "qc_reason": f"{path.name}: finding {n} ({f.get('check')}) names layer K {bad}, "
                                                 f"outside the grid's 1 to {nz}"}
            item["layers"] = layers
        out.append(item)
    return {"qc": {"file": _file(path), "findings_total": len(findings), "findings": out}}


def geo_link(con, file_store, run: dict, run_dims: tuple, run_act: np.ndarray) -> dict:
    """The run's deck, its geo version and the comparison of their grids (#550); or null geo with the reason."""
    deck = con.execute("SELECT id, geo_version_id FROM decks WHERE id = ?", (run["deck_id"],)).fetchone()
    if deck is None:
        return {"deck_id": run["deck_id"], "geo": None, "reason": f"deck {run['deck_id']} is not in the workspace"}
    if deck["geo_version_id"] is None:
        return {"deck_id": deck["id"], "geo": None, "reason": "the deck names no geo version"}
    geo = compare_grids(run_dims, run_act, _geo_actnum(con, file_store, deck["geo_version_id"]))
    if geo["same_dims"]:                       # #578: the geo model's QC cells mean the run's cells
        geo.update(geo_qc(con, file_store, deck["geo_version_id"], tuple(run_dims)))
    else:
        geo.update(qc=None, qc_reason="the geo version has no grid dimensions" if geo["same_dims"] is None else
                   "the dimensions differ: the geo model's QC cells aren't the run's cells")
    return {"deck_id": deck["id"], "geo": geo}


def _open(cfg):
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise ValueError(state["message"])
    con = sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
        con.close()
        raise ValueError("Workspace schema changed; run arsnt contract --json and refresh.")
    return con


def read_workspace_state(cfg, run_id: int, step: int | None = None, keyword: str | None = None,
                         axis: str | None = None, index: int | None = None, region: str | None = None) -> dict:
    """The listing (with the run's link to its geo version, #550), or with step, keyword and a slice the slice, within
    one region if asked (NAME=N, #573): strictly read-only."""
    if type(run_id) is not int or run_id < 1:
        raise ValueError("simulation run ID must be a positive integer")
    asked = [step is not None, keyword is not None, axis is not None]
    if any(asked) and not all(asked):
        raise StateError("a slice needs a report step, a keyword, and one of a layer, row or column")
    if region is not None and step is None:
        raise StateError("a region narrows a slice: ask for a report step, a keyword and a layer, row or column too")
    reg = parse_region(region)
    with closing(_open(cfg)) as con:
        row = con.execute("SELECT id, deck_id, status, out_dir FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise LookupError(f"no simulation run {run_id}")
        run = dict(row)
        unrst, egrid = run_files(run["out_dir"])
        head = {"run": {"id": run["id"], "deck_id": run["deck_id"], "status": run["status"]}}
        if step is not None:
            return {**head, **state_slice(unrst, egrid, step, keyword, axis, index, reg)}
        grid: dict = {}
        body = listing(unrst, egrid, grid)
        return {**head, **body, "geo": geo_link(con, cfg.file_store, run, grid["dims"], grid["actnum"])}
