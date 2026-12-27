"""A derived binary copy of a cell array file, for reading layers without parsing text (#544, D6).

A registered property file (GRDECL text) stays the source: its hash is checked before it's used, as before. The
first time Core parses one, it writes the parsed values as a flat float64 .npy named by the file's sha256 under
<file_store>/cache/geo-arrays/, and later reads memory-map that copy, so a view touches only the cells it draws.

The copy is never authoritative: it's named by the content it was parsed from, so it can't answer for another file;
one that is missing, unreadable or not a flat float64 array is parsed again from the source and rewritten; and when
the folder can't be written the parsed values are used directly. Deleting the folder changes no answer. No database
row records a copy.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np

from ..validators._util import read_cells

FOLDER = ("cache", "geo-arrays")
_SHA = re.compile(r"^[0-9a-f]{64}$")


def folder(file_store) -> Path:
    return Path(file_store).joinpath(*FOLDER)


def _copy(path: Path) -> np.ndarray | None:
    try:
        a = np.load(path, mmap_mode="r", allow_pickle=False)
    except (OSError, ValueError, EOFError):
        return None
    return a if a.ndim == 1 and a.dtype == np.float64 else None


def cells(path, sha256: str, cache: Path | None) -> np.ndarray:
    """The flat cell values of a registered file whose bytes have hash sha256 (already checked by the caller): its
    copy memory-mapped, read only, or parsed (and the copy written) when there is none. cache None: just parsed."""
    if cache is None or not _SHA.match(str(sha256 or "")):
        return read_cells(path)
    f = Path(cache) / f"{sha256}.npy"
    a = _copy(f) if f.is_file() else None
    if a is not None:
        return a
    v = read_cells(path)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.stem}.{os.getpid()}.tmp.npy")
        np.save(tmp, np.ascontiguousarray(v, dtype=np.float64), allow_pickle=False)
        os.replace(tmp, f)                                  # whole or not at all, if two readers race
    except OSError:
        return v
    return _copy(f) if _copy(f) is not None else v


def _grid_copy(path: Path) -> dict | None:
    try:
        with np.load(path, allow_pickle=False) as z:
            g = {k: z[k] for k in z.files}
    except (OSError, ValueError, EOFError, KeyError):
        return None
    if not {"dims", "coord", "zcorn", "map_coords"} <= set(g) or g["dims"].shape != (3,):
        return None
    return g


def grid(path, sha256: str, cache: Path | None):
    """The registered grid file's corner-point grid (cells.CornerGrid), from its derived copy (#544: one .npz of
    SPECGRID, COORD, ZCORN, ACTNUM, MAPAXES and the map flag, named by the file's sha256) or read from the file as
    before, writing the copy. Errors are CornerGrid.from_grdecl's: a grid it can't read raises the same."""
    from .cells import CornerGrid
    f = Path(cache) / f"{sha256}.grid.npz" if cache is not None and _SHA.match(str(sha256 or "")) else None
    g = _grid_copy(f) if f is not None and f.is_file() else None
    if g is not None:
        nx, ny, nz = (int(v) for v in g["dims"])
        return CornerGrid(nx, ny, nz, g["coord"], g["zcorn"], g.get("actnum"), g.get("mapaxes"),
                          map_coords=bool(g["map_coords"]))
    cg = CornerGrid.from_grdecl(path)
    if f is not None:
        z = {"dims": np.array([cg.nx, cg.ny, cg.nz]), "coord": cg.pillars.reshape(-1), "zcorn": cg.zc.reshape(-1),
             "map_coords": np.array(cg._map_coords)}
        if cg._source_actnum is not None:
            z["actnum"] = cg._source_actnum
        if cg._source_mapaxes is not None:
            z["mapaxes"] = cg._source_mapaxes
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f"{sha256}.{os.getpid()}.tmp.npz")
            np.savez(tmp, **z)
            os.replace(tmp, f)
        except OSError:
            pass
    return cg
