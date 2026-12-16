"""Bring your own geo model (#151): a corner-point grid made in other software (Petrel, RMS, a simulator's EGRID)
imported as a geo model version, reviewed and approved like one the geo modeler builds.

    arsnt geo import <files...> --name <model>        GRDECL (one or more files: geometry, then properties),
                                                      EGRID [+ INIT], or RESQML 2.0.1 (.epc with its .h5)
    arsnt study build geo <study> --import [file...]  the study's grid files, filed by the data manager

Every format becomes the same thing: GRID.GRDECL (SPECGRID, COORD, ZCORN, ACTNUM, MAPAXES, GRIDUNIT) and one include
file per cell array, in <file_store>/models/geo/<model>_v<N>/, with the faults and MULTFLT in the geo tables. The res,
well and deck steps then work on it as on a built grid; the grid's region arrays (SATNUM, EQLNUM, FIPNUM, ROCKNUM) are
kept with the version for the res model, which takes them with the rule {"from": "grid"}.

    GRDECL  the file's own number tokens are written back unchanged (OPM reads them to the same doubles); edit
            keywords (BOX, EQUALS, COPY, MULTIPLY, ADD) are refused: export the final arrays
    EGRID   COORD, ZCORN, ACTNUM, MAPAXES, GRIDUNIT; with an INIT, its PORO, PERM*, NTG and regions (written by a run
            for its active cells only: the others are left inactive)
    RESQML  through resqpy (`pip install 'arsnt[resqml]'`): an IJK grid's corner points, its active cells and its
            porosity, permeability, net to gross and region properties; local CRS offsets and rotation applied

Checked on import (refused): dimensions and array lengths, units (from the file, or given), layers that go up
(k must increase with depth). Reported in the QC notebook (geo_import_qc.ipynb): orientation, active cells, collapsed
and inverted cells, property ranges, faults, the study's well paths against the grid, volumes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..core.errors import INVALID_INPUT, ToolError
from .cells import CornerGrid, expand, read_keywords

GEOMETRY = {"SPECGRID", "COORD", "ZCORN", "ACTNUM", "MAPAXES", "GRIDUNIT", "MAPUNITS", "DIMENS"}
GEO_ARRAYS = ("PORO", "PERMX", "PERMY", "PERMZ", "NTG", "MULTX", "MULTY", "MULTZ", "MULTX-", "MULTY-", "MULTZ-",
              "MULTPV", "PVTNUM")
INT_ARRAYS = {"PVTNUM", "SATNUM", "EQLNUM", "FIPNUM", "ROCKNUM", "ACTNUM"}
REGION_ARRAYS = ("SATNUM", "EQLNUM", "FIPNUM", "ROCKNUM")
EDITS = {"BOX", "EQUALS", "COPY", "ADD", "MULTIPLY", "MINVALUE", "MAXVALUE", "OPERATE", "COPYBOX", "ADDZCORN"}
IGNORED = {"ECHO", "NOECHO", "GRID", "COORDSYS", "GDORIENT", "NONNC", "INIT", "ENDBOX", "PINCH", "MINPV", "END"}
LENGTH_M = {"METRES": 1.0, "METERS": 1.0, "M": 1.0, "FEET": 0.3048, "FT": 0.3048, "CM": 0.01}
UNITS = {"METRIC": "METRES", "FIELD": "FEET"}
FORMATS = {".grdecl": "grdecl", ".inc": "grdecl", ".grd": "grdecl", ".egrid": "egrid", ".init": "init",
           ".epc": "resqml"}


@dataclass
class Grid:
    """A grid as read: geometry and arrays as number tokens (str, exact as written) or arrays."""
    nx: int
    ny: int
    nz: int
    coord: object
    zcorn: object
    actnum: np.ndarray | None = None
    arrays: dict = field(default_factory=dict)          # keyword -> tokens or array (every cell, Eclipse order)
    faults: list = field(default_factory=list)          # {fault_name, i1, i2, j1, j2, k1, k2, face}
    multflt: dict = field(default_factory=dict)
    length_unit: str | None = None                      # METRES / FEET as the file says, None if it doesn't
    mapaxes: list | None = None
    map_coords: bool = True                             # coordinates in map units (GRIDUNIT ... MAP), not MAPAXES' axes
    fmt: str = ""
    files: list = field(default_factory=list)
    left_out: list = field(default_factory=list)        # keywords or properties not imported
    notes: list = field(default_factory=list)           # what was done on the way, for the assumptions

    @property
    def ncell(self) -> int:
        return self.nx * self.ny * self.nz


def values(x, dtype=float) -> np.ndarray:
    """An array of the values, from the file's tokens (N*v expanded) or an array."""
    if isinstance(x, list) and x and isinstance(x[0], str):
        return expand(x, dtype)
    return np.asarray(x, dtype=dtype)


def _unq(t: str) -> str:
    return t.strip("'\"").strip().upper()


# ---------------------------------------------------------------- readers
def read_grdecl(paths: list[str | Path]) -> Grid:
    """One grid from GRDECL files (the geometry and the property files Petrel or RMS export, in any order)."""
    kws: dict[str, object] = {}
    order: list = []
    for p in paths:
        try:
            for k, v in read_keywords(p, order=order).items():
                kws[k] = v
        except (OSError, ValueError) as e:
            raise ToolError(INVALID_INPUT, f"{Path(p).name}: {e}") from e
    edits = sorted({k for k, _ in order} & EDITS)
    if edits:
        where = sorted({Path(f).name for k, f in order if k in edits})
        raise ToolError(INVALID_INPUT, f"{', '.join(edits)} in {', '.join(where)}: grid edits aren't imported; export "
                                       f"the final arrays from the software that made the grid")
    if "SPECGRID" in kws:
        dims = kws["SPECGRID"][:3]
    elif "DIMENS" in kws:
        dims = kws["DIMENS"][:3]
    else:
        raise ToolError(INVALID_INPUT, "no SPECGRID (or DIMENS) in " + ", ".join(Path(p).name for p in paths) +
                                       ": the grid's size is needed")
    nx, ny, nz = (int(v) for v in dims)
    for k in ("COORD", "ZCORN"):
        if k not in kws:
            raise ToolError(INVALID_INPUT, f"no {k} in {', '.join(Path(p).name for p in paths)}: a corner-point grid "
                                           "needs COORD and ZCORN (a grid of DX/DY/DZ/TOPS is built with arsnt geo build)")
    unit = [_unq(t) for t in kws.get("GRIDUNIT", [])]
    mapunit = [_unq(t) for t in kws.get("MAPUNITS", [])]
    g = Grid(nx, ny, nz, kws["COORD"], kws["ZCORN"], fmt="grdecl", files=[str(p) for p in paths])
    g.length_unit = unit[0] if unit and unit[0] else (mapunit[0] if mapunit else None)
    if "MAPAXES" in kws:
        g.mapaxes = [float(x) for x in expand(kws["MAPAXES"])]
        g.map_coords = len(unit) > 1 and unit[1] == "MAP"
    if "ACTNUM" in kws:
        g.actnum = values(kws["ACTNUM"], int)
    for k, v in kws.items():
        if k in GEO_ARRAYS or k in REGION_ARRAYS:
            g.arrays[k] = v
    for r in kws.get("FAULTS", []):
        try:
            g.faults.append({"fault_name": r[0].strip("'\""), "i1": int(r[1]), "i2": int(r[2]), "j1": int(r[3]),
                             "j2": int(r[4]), "k1": int(r[5]), "k2": int(r[6]), "face": _unq(r[7])})
        except (IndexError, ValueError) as e:
            raise ToolError(INVALID_INPUT, f"FAULTS record {' '.join(r)}: needs a name, I1 I2 J1 J2 K1 K2 and a face") from e
    for r in kws.get("MULTFLT", []):
        g.multflt[r[0].strip("'\"")] = float(r[1])
    known = GEOMETRY | set(GEO_ARRAYS) | set(REGION_ARRAYS) | {"FAULTS", "MULTFLT", "INCLUDE"} | IGNORED
    g.left_out = sorted({k for k, _ in order} - known)
    if "MINPV" in kws or "PINCH" in kws:
        g.notes.append("MINPV and PINCH in the grid file not imported: they are deck options, set on the geo version "
                       "if needed")
    return g


def _eclfile(path):
    from opm.io.ecl import EclFile
    try:
        return EclFile(str(path))
    except (RuntimeError, ValueError) as e:
        raise ToolError(INVALID_INPUT, f"{Path(path).name} can't be read as an Eclipse binary file: {e}") from e


def _arr(f, name):
    names = [a[0] for a in f.arrays]
    return np.asarray(f[names.index(name)]) if name in names else None


def read_egrid(egrid: str | Path, init: str | Path | None = None) -> Grid:
    """One grid from an EGRID (the geometry a simulator wrote), with an INIT's properties if given."""
    f = _eclfile(egrid)
    gh = _arr(f, "GRIDHEAD")
    if gh is None or _arr(f, "COORD") is None or _arr(f, "ZCORN") is None:
        raise ToolError(INVALID_INPUT, f"{Path(egrid).name}: no GRIDHEAD, COORD or ZCORN (only corner-point EGRIDs "
                                       f"of one grid are imported)")
    nx, ny, nz = (int(v) for v in gh[1:4])
    g = Grid(nx, ny, nz, _arr(f, "COORD").astype(float), _arr(f, "ZCORN").astype(float), fmt="egrid",
             files=[str(egrid)])
    act = _arr(f, "ACTNUM")
    g.actnum = (act > 0).astype(int) if act is not None else None
    unit = [str(u).strip().upper() for u in (_arr(f, "GRIDUNIT") if _arr(f, "GRIDUNIT") is not None else [])]
    g.length_unit = unit[0] if unit and unit[0] else None
    ma = _arr(f, "MAPAXES")
    if ma is not None:
        g.mapaxes = [float(x) for x in ma]
        g.map_coords = len(unit) > 1 and unit[1] == "MAP"
    big = float(np.abs(g.coord).max()) if g.coord.size else 0.0
    if big >= 1e5:
        g.notes.append(f"x, y from the EGRID's single-precision COORD: within {float(np.spacing(np.float32(big))):g} "
                       f"of the original at these coordinates")
    if any(a[0] == "LGR" or a[0] == "LGRNAMES" for a in f.arrays):
        g.notes.append("local grid refinements in the EGRID not imported: the main grid only")
    if init is None:
        return g
    fi = _eclfile(init)
    g.files.append(str(init))
    ih = _arr(fi, "INTEHEAD")
    run_unit = {1: "METRES", 2: "FEET", 3: "CM"}.get(int(ih[2])) if ih is not None and len(ih) > 2 else None
    if g.length_unit is None:
        g.length_unit = run_unit
    act = g.actnum if g.actnum is not None else np.ones(g.ncell, dtype=int)
    nact = int(act.sum())
    names = [a[0] for a in fi.arrays]
    for k in (*GEO_ARRAYS, *REGION_ARRAYS):
        if k not in names:
            continue
        v = _arr(fi, k)
        if v.size == g.ncell:
            full = v
        elif v.size == nact:
            full = np.zeros(g.ncell, dtype=v.dtype)
            full[np.flatnonzero(act)] = v
        else:
            raise ToolError(INVALID_INPUT, f"{Path(init).name}: {k} has {v.size} values for {nact} active cells of "
                                           f"{Path(egrid).name}: the INIT is not from this grid's run")
        if k in INT_ARRAYS and k in REGION_ARRAYS + ("PVTNUM",):
            full = np.where(act > 0, full, np.maximum(full, 1))
        g.arrays[k] = full.astype(int) if k in INT_ARRAYS else full.astype(float)
    g.left_out = sorted(set(names) & {"PORV", "DX", "DY", "DZ", "DEPTH", "TOPS", "TRANX", "TRANY", "TRANZ",
                                      "MULTX", "MULTY", "MULTZ"} - set(g.arrays))
    g.notes.append(f"properties from {Path(init).name} (a run's INIT: values for its {nact} active cells; the other "
                   f"cells stay inactive)")
    return g


def read_resqml(epc: str | Path, grid_title: str | None = None) -> Grid:
    """One IJK grid of a RESQML 2.0.1 package (.epc and its .h5), through resqpy."""
    try:
        import resqpy.grid as rgrid
        import resqpy.model as rq
    except ImportError as e:
        raise ToolError(INVALID_INPUT, "RESQML needs resqpy, an optional part of ARSNT: pip install 'arsnt[resqml]' "
                                       "(or export the grid as GRDECL)") from e
    try:
        m = rq.Model(str(epc))
    except Exception as e:  # noqa: BLE001  resqpy raises plain exceptions and asserts on a bad package
        raise ToolError(INVALID_INPUT, f"{Path(epc).name} can't be opened as a RESQML package: {e}") from e
    uuids = list(m.uuids(obj_type="IjkGridRepresentation"))
    titles = [m.title(uuid=u) for u in uuids]
    if not uuids:
        raise ToolError(INVALID_INPUT, f"{Path(epc).name} holds no IJK grid (IjkGridRepresentation)")
    if grid_title:
        pick = [u for u, t in zip(uuids, titles) if t == grid_title]
        if not pick:
            raise ToolError(INVALID_INPUT, f"no grid {grid_title!r} in {Path(epc).name}; it has {titles}")
        u = pick[0]
    elif len(uuids) > 1:
        raise ToolError(INVALID_INPUT, f"{Path(epc).name} has {len(uuids)} grids {titles}: say which (--grid)")
    else:
        u = uuids[0]
    g0 = rgrid.Grid(m, uuid=u)
    nz, ny, nx = (int(v) for v in g0.extent_kji)
    cp = np.array(g0.corner_points(cache_cp_array=True), dtype=float)       # [k, j, i, kp, jp, ip, xyz]
    crs = g0.crs if g0.crs is not None else None
    if crs is None:
        from resqpy.crs import Crs
        crs = Crs(m, uuid=g0.crs_uuid)
    notes = []
    flat = cp.reshape(-1, 3)
    moved = bool(crs.x_offset or crs.y_offset or crs.z_offset or crs.rotation or not crs.z_inc_down
                 or crs.axis_order != "easting northing")
    crs.local_to_global_array(flat, global_z_inc_down=True)        # in place: map x, y and depth (positive down)
    if moved:
        notes.append(f"local CRS (offset {crs.x_offset:g}, {crs.y_offset:g}, {crs.z_offset:g}; rotation "
                     f"{crs.rotation:g} {crs.rotation_units}; z {'down' if crs.z_inc_down else 'up'}) turned into map "
                     f"coordinates and depth")
    cp = flat.reshape(cp.shape)
    zu, xyu = str(crs.z_units).lower(), str(crs.xy_units).lower()
    if zu != xyu:
        zf = {"m": 1.0, "ft": 0.3048, "cm": 0.01}.get(zu)
        xf = {"m": 1.0, "ft": 0.3048, "cm": 0.01}.get(xyu)
        if zf is None or xf is None:
            raise ToolError(INVALID_INPUT, f"RESQML units {xyu} (x, y) and {zu} (z) can't be made one length unit")
        cp[..., 2] *= zf / xf
        notes.append(f"z from {zu} to {xyu}, the x, y unit")
    if np.isnan(cp).any():
        raise ToolError(INVALID_INPUT, f"grid {titles[uuids.index(u)]!r} has cells without geometry (NaN corner "
                                       f"points): not supported")
    # layer order: k must go down
    dz = cp[:, :, :, 1, :, :, 2].mean() - cp[:, :, :, 0, :, :, 2].mean()
    if dz < 0:
        cp = cp[::-1, :, :, ::-1]
        notes.append("k reversed so that it increases with depth")
    zcorn = cp[..., 2].transpose(0, 3, 1, 4, 2, 5).reshape(-1)          # [k, kp, j, jp, i, ip]
    coord, worst = _pillars(cp, nx, ny, nz)
    if worst > 0.01:
        notes.append(f"split pillars that aren't one straight line: corner x, y moved up to {worst:.3g} onto the "
                     f"Eclipse pillar")
    g = Grid(nx, ny, nz, coord, zcorn, fmt="resqml", files=[str(epc)], length_unit=
             {"m": "METRES", "ft": "FEET", "cm": "CM"}.get(xyu), notes=notes)
    try:
        inactive = g0.extract_inactive_mask()
    except Exception:  # noqa: BLE001
        inactive = None
    if inactive is not None:
        a = (~np.asarray(inactive, dtype=bool)).astype(int)
        g.actnum = (a[::-1] if dz < 0 else a).reshape(-1)
    pc = g0.extract_property_collection()
    for part in pc.parts():
        kind = str(pc.property_kind_for_part(part) or "").lower()
        title = str(pc.citation_title_for_part(part) or "")
        facet = str(pc.facet_for_part(part) or "").upper()
        if kind == "active" or title.upper() in ("ACTIVE", "ACTNUM"):
            continue                                       # the active cells: ACTNUM, read above
        if pc.indexable_for_part(part) != "cells" or pc.time_index_for_part(part) is not None:
            g.left_out.append(title or kind)
            continue
        kw = _resqml_keyword(kind, title, facet)
        if kw is None or kw in g.arrays:
            g.left_out.append(title or kind)
            continue
        v = np.asarray(pc.cached_part_array_ref(part), dtype=float)
        if v.shape != (nz, ny, nx):
            g.left_out.append(title or kind)
            continue
        v = v[::-1] if dz < 0 else v
        uom = str(pc.uom_for_part(part) or "").lower()
        if kw.startswith("PERM") and uom not in ("md", "", "none"):
            f = {"darcy": 1000.0, "d": 1000.0, "m2": 1.0 / 9.869233e-16}.get(uom)
            if f is None:
                g.left_out.append(f"{title or kind} (permeability in {uom})")
                continue
            v = v * f
            g.notes.append(f"{kw} from {uom} to mD")
        if kw in ("PORO", "NTG") and uom in ("%", "percent"):
            v = v / 100.0
        v = v.reshape(-1)                                  # NaN (undefined) stays, for _undefined
        g.arrays[kw] = np.nan_to_num(v).astype(int) if kw in INT_ARRAYS else v.astype(float)
    return g


def _resqml_keyword(kind: str, title: str, facet: str) -> str | None:
    t = title.upper()
    if t in GEO_ARRAYS or t in REGION_ARRAYS:
        return t
    if kind == "porosity":
        return "PORO"
    if kind == "net to gross ratio":
        return "NTG"
    if kind in ("permeability rock", "rock permeability", "permeability thickness"):
        if kind == "permeability thickness":
            return None
        return {"I": "PERMX", "J": "PERMY", "K": "PERMZ", "": "PERMX", "IJ": "PERMX", "IJK": "PERMX"}.get(facet)
    if kind in ("region initialization", "fluid boundary") and t:
        return next((r for r in REGION_ARRAYS if r in t), None)
    return None


def _pillars(cp: np.ndarray, nx: int, ny: int, nz: int) -> tuple[np.ndarray, float]:
    """COORD from corner points: each pillar a straight line through its top and bottom points (the mean of the
    columns around it); returns how far (in x, y) a corner lies off its pillar at its depth."""
    top = np.full((ny + 1, nx + 1, 3), 0.0)
    bot = np.full((ny + 1, nx + 1, 3), 0.0)
    n = np.zeros((ny + 1, nx + 1))
    for jp in (0, 1):
        for ip in (0, 1):
            top[jp:jp + ny, ip:ip + nx] += cp[0, :, :, 0, jp, ip]
            bot[jp:jp + ny, ip:ip + nx] += cp[-1, :, :, 1, jp, ip]
            n[jp:jp + ny, ip:ip + nx] += 1
    top /= n[..., None]
    bot /= n[..., None]
    same = np.abs(bot[..., 2] - top[..., 2]) < 1e-6           # a pillar with no length: make it vertical
    bot[same] = top[same] + np.array([0.0, 0.0, 1.0])
    coord = np.concatenate([top, bot], axis=-1).reshape(-1)
    g = CornerGrid(nx, ny, nz, coord, cp[..., 2].transpose(0, 3, 1, 4, 2, 5).reshape(-1))
    worst = float(np.abs(g.corners()[..., :2] - cp[..., :2]).max()) if cp.size else 0.0
    return coord, worst


def read_files(files: list[str | Path], *, grid_title: str | None = None) -> Grid:
    """The grid from its files: GRDECL file(s), an EGRID (+ INIT, + GRDECL property files), or a RESQML package."""
    paths = [Path(p).expanduser() for p in files]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise ToolError(INVALID_INPUT, f"not found: {', '.join(missing)}")
    kinds = {p: FORMATS.get(p.suffix.lower()) or ("grdecl" if _looks_grdecl(p) else None) for p in paths}
    unknown = [p.name for p, k in kinds.items() if k is None]
    if unknown:
        raise ToolError(INVALID_INPUT, f"not a grid file ARSNT reads: {', '.join(unknown)} (GRDECL, EGRID + INIT, or "
                                       f"RESQML .epc)")
    by = {k: [p for p in paths if kinds[p] == k] for k in ("grdecl", "egrid", "init", "resqml")}
    if by["resqml"]:
        if len(paths) > 1:
            raise ToolError(INVALID_INPUT, "a RESQML package is imported on its own (its .h5 is found next to it)")
        return read_resqml(by["resqml"][0], grid_title)
    if by["egrid"]:
        if len(by["egrid"]) > 1 or len(by["init"]) > 1:
            raise ToolError(INVALID_INPUT, "one EGRID (and at most one INIT) at a time")
        g = read_egrid(by["egrid"][0], by["init"][0] if by["init"] else None)
        if by["grdecl"]:                       # properties exported separately
            extra = read_grdecl_props(by["grdecl"], g)
            g.files += [str(p) for p in by["grdecl"]]
            g.notes.append(f"{', '.join(sorted(extra))} from {', '.join(p.name for p in by['grdecl'])}")
        elif not by["init"]:
            g.notes.append("no INIT file: the grid has no properties; give its INIT (or GRDECL property files)")
        return g
    if by["init"]:
        raise ToolError(INVALID_INPUT, "an INIT holds properties only: give its EGRID too")
    return read_grdecl(by["grdecl"])


def read_grdecl_props(paths: list[Path], g: Grid) -> set[str]:
    got = set()
    for p in paths:
        for k, v in read_keywords(p).items():
            if k in GEO_ARRAYS or k in REGION_ARRAYS:
                g.arrays[k] = v
                got.add(k)
            elif k in EDITS:
                raise ToolError(INVALID_INPUT, f"{k} in {p.name}: grid edits aren't imported; export the final arrays")
    return got


def _looks_grdecl(p: Path) -> bool:
    """A text file whose first keyword is one a grid export holds (Norne's .prop files, an .INC without a name)."""
    try:
        with open(p, errors="replace") as f:
            head = f.read(20000).upper()
    except OSError:
        return False
    names = "|".join(re.escape(k) for k in sorted(GEOMETRY | set(GEO_ARRAYS) | set(REGION_ARRAYS) |
                                                   {"FAULTS", "MULTFLT", "MAPAXES"}))
    first = next((line.split()[0] for line in head.splitlines() if line.strip() and not line.lstrip().startswith("--")),
                 "")
    return bool(re.fullmatch(f"({names})", first))


# ---------------------------------------------------------------- units and checks
def to_units(g: Grid, unit_system: str | None) -> str:
    """The grid in the unit system asked for (lengths only: COORD, ZCORN, MAPAXES; mD and fractions don't change).
    Returns the version's unit system. Refuses a grid whose length unit isn't known."""
    have = g.length_unit
    if have is None:
        if unit_system is None:
            raise ToolError(INVALID_INPUT, "the grid file doesn't say its units (no GRIDUNIT or MAPUNITS): give them "
                                           "(--units METRIC for metres, FIELD for feet)")
        have = UNITS[unit_system]
        g.length_unit = have
        g.notes.append(f"lengths in {have.lower()}, as given (the file doesn't say)")
    if have not in LENGTH_M:
        raise ToolError(INVALID_INPUT, f"grid unit {have} isn't one ARSNT converts (METRES, FEET, CM)")
    want = unit_system or ("FIELD" if LENGTH_M[have] == 0.3048 else "METRIC")
    f = LENGTH_M[have] / LENGTH_M[UNITS[want]]
    if abs(f - 1.0) > 1e-12:
        g.coord = values(g.coord) * f
        g.zcorn = values(g.zcorn) * f
        if g.mapaxes:
            g.mapaxes = [x * f for x in g.mapaxes]
        g.notes.append(f"lengths converted from {have.lower()} to {UNITS[want].lower()} (x {f:.6g}): COORD, ZCORN"
                       + (", MAPAXES" if g.mapaxes else "") + "; permeability (mD) and fractions unchanged")
    g.length_unit = UNITS[want]
    return want


def check(g: Grid) -> CornerGrid:
    """What makes a grid unusable, refused here; the rest is for the QC notebook."""
    n = g.ncell
    if min(g.nx, g.ny, g.nz) < 1:
        raise ToolError(INVALID_INPUT, f"grid size {g.nx} x {g.ny} x {g.nz}")
    for k, v in (("COORD", g.coord), ("ZCORN", g.zcorn)):
        need = 6 * (g.nx + 1) * (g.ny + 1) if k == "COORD" else 8 * n
        size = values(v).size
        if size != need:
            raise ToolError(INVALID_INPUT, f"{k} has {size} values; a {g.nx} x {g.ny} x {g.nz} grid needs {need}")
    if g.actnum is not None and g.actnum.size != n:
        raise ToolError(INVALID_INPUT, f"ACTNUM has {g.actnum.size} values for {n} cells")
    for k, v in g.arrays.items():
        size = values(v).size
        if size != n:
            raise ToolError(INVALID_INPUT, f"{k} has {size} values for {n} cells")
    if "PORO" not in g.arrays:
        raise ToolError(INVALID_INPUT, "no porosity (PORO) with the grid: give its property file(s) too")
    if "PERMX" not in g.arrays:
        raise ToolError(INVALID_INPUT, "no permeability (PERMX) with the grid: give its property file(s) too")
    cg = CornerGrid(g.nx, g.ny, g.nz, values(g.coord), values(g.zcorn), g.actnum, g.mapaxes, g.map_coords)
    act = cg.actnum.astype(bool)
    top, bot = cell_tops_bottoms(cg)
    if act.any() and np.median((top + bot)[act]) < 0:
        raise ToolError(INVALID_INPUT, "the depths are negative (elevations): ZCORN must be depths, positive down")
    if act.any() and ((bot - top)[act] < 0).mean() > 0.5:
        raise ToolError(INVALID_INPUT, "the layers go up (most active cells' bottoms are above their tops): ZCORN "
                                       "must be depths, positive down, with k increasing downwards")
    return cg


UNDEFINED = -9998.0      # at or below: no value (Petrel and RMS write -9999 or -99999 for cells without one)


def _undefined(g: Grid) -> None:
    """Cells without PORO or PERMX (NaN, or -9999 as Petrel writes undefined values) can't hold or pass fluid: they
    are made inactive, and every array's undefined values become 0. Said in the notes."""
    n = g.ncell
    gone = lambda v: np.isnan(v) | (v <= UNDEFINED)  # noqa: E731
    bad = np.zeros(n, dtype=bool)
    for kw in ("PORO", "PERMX", "PERMY", "PERMZ", "NTG"):
        if kw in g.arrays:
            v = values(g.arrays[kw])
            if v.size != n:
                return                                     # check() refuses it
            bad |= gone(v)
    for kw, x in list(g.arrays.items()):
        v = values(x, int if kw in INT_ARRAYS else float)
        if v.size == n and not np.issubdtype(v.dtype, np.integer) and gone(v).any():
            v = v.copy()
            v[gone(v)] = 0.0
            g.arrays[kw] = v
        elif v.size == n and np.issubdtype(v.dtype, np.integer) and (v <= UNDEFINED).any():
            g.arrays[kw] = np.where(v <= UNDEFINED, 0, v)
    if not bad.any():
        return
    act = np.ones(n, dtype=int) if g.actnum is None else np.asarray(g.actnum, dtype=int).copy()
    newly = int((bad & (act > 0)).sum())
    act[bad] = 0
    g.actnum = act
    if newly:
        g.notes.append(f"{newly:,} cell{'s' if newly != 1 else ''} with no PORO or PERMX (NaN, or -9999 as Petrel "
                       f"writes an undefined value) made inactive")


def cell_tops_bottoms(cg: CornerGrid) -> tuple[np.ndarray, np.ndarray]:
    """Mean top and bottom depth of every cell [k, j, i] (the mean of its four corners)."""
    z = cg.zc.reshape(cg.nz, 2, cg.ny, 2, cg.nx, 2)
    return z[:, 0].mean(axis=(2, 4)), z[:, 1].mean(axis=(2, 4))


def _fill_regions(g: Grid) -> None:
    """Region arrays need a region >= 1 in every cell: inactive cells' 0 become 1 (they hold nothing); an active
    cell without a region is refused."""
    act = g.actnum.astype(bool) if g.actnum is not None else np.ones(g.ncell, dtype=bool)
    for k in [k for k in g.arrays if k in INT_ARRAYS]:
        v = values(g.arrays[k]).astype(float)
        if (v != np.round(v)).any():
            raise ToolError(INVALID_INPUT, f"{k} must be whole numbers")
        bad = int(((v < 1) & act).sum())
        if bad:
            raise ToolError(INVALID_INPUT, f"{k} is below 1 in {bad:,} active cells: every active cell needs a region")
        if (v < 1).any():
            g.arrays[k] = np.where(v < 1, 1, v).astype(int)
            g.notes.append(f"{k}: inactive cells without a region set to 1")


# ---------------------------------------------------------------- files
def _tokens(v, is_int: bool) -> list[str]:
    if isinstance(v, list) and v and isinstance(v[0], str):
        return v                                            # the source's own text
    a = np.asarray(v)
    if is_int:
        return [str(int(x)) for x in a]
    return [repr(float(x)) for x in a]


def _compress(toks: list[str]) -> list[str]:
    out, i = [], 0
    while i < len(toks):
        j = i
        while j + 1 < len(toks) and toks[j + 1] == toks[i] and "*" not in toks[i]:
            j += 1
        out.append(f"{j - i + 1}*{toks[i]}" if j > i else toks[i])
        i = j + 1
    return out


def _write_kw(f, name: str, toks: list[str]) -> None:
    f.write(f"{name}\n")
    for i in range(0, len(toks), 8):
        f.write(" " + " ".join(toks[i:i + 8]) + "\n")
    f.write("/\n\n")


def write_files(g: Grid, out: Path) -> dict:
    """GRID.GRDECL and one include file per array, in out. Returns {grid, arrays: {kw: path}, regions: {kw: path}}."""
    out.mkdir(parents=True, exist_ok=True)
    gp = out / "GRID.GRDECL"
    with open(gp, "w") as f:
        f.write(f"-- {g.nx} x {g.ny} x {g.nz} corner-point grid imported by arsnt from "
                f"{', '.join(Path(p).name for p in g.files)} ({g.fmt})\n\n")
        if g.mapaxes:
            _write_kw(f, "MAPAXES", [repr(float(x)) for x in g.mapaxes])
        f.write(f"GRIDUNIT\n '{g.length_unit}' '{'MAP' if g.map_coords else ''}' /\n\n")
        f.write(f"SPECGRID\n {g.nx} {g.ny} {g.nz} 1 F /\n\n")
        _write_kw(f, "COORD", _tokens(g.coord, False))
        _write_kw(f, "ZCORN", _compress(_tokens(g.zcorn, False)))
        if g.actnum is not None:
            _write_kw(f, "ACTNUM", _compress([str(int(x)) for x in g.actnum]))
    arrays, regions = {}, {}
    for k, v in g.arrays.items():
        p = out / f"{k.replace('-', 'M')}.INC"
        with open(p, "w") as f:
            _write_kw(f, k, _compress(_tokens(v, k in INT_ARRAYS)))
        (regions if k in REGION_ARRAYS else arrays)[k] = str(p)
    return {"grid": str(gp), "arrays": arrays, "regions": regions}


# ---------------------------------------------------------------- a study's grid files
IMPORTABLE = (".grdecl", ".egrid", ".init", ".epc", ".inc", ".grd")


def study_grid_files(con, study: str, names: list[str] | None = None) -> tuple[list[Path], list[int]]:
    """The grid files the study's data manager filed (data/grids/), checked to be the files loaded: the ones named
    (by file name, inbox path or stem), or all the importable ones. Returns their paths and file ids."""
    from ..data import store
    sid = store.study_id(con, study)
    rows = [dict(r) for r in con.execute("SELECT id, file_id, path, original FROM data_files WHERE study_id = ? AND "
                                         "format = 'grid' ORDER BY original", (sid,))]
    if names:
        pick = []
        for n in names:
            hit = [r for r in rows if n in (r["original"], Path(r["original"]).name, Path(r["original"]).stem)]
            if not hit:
                raise ToolError(INVALID_INPUT, f"no grid file {n!r} filed for study {study}; filed: "
                                               f"{[r['original'] for r in rows] or 'none'}")
            pick += [r for r in hit if r not in pick]
    else:
        pick = [r for r in rows if Path(r["original"]).suffix.lower() in IMPORTABLE]
        if not pick:
            raise ToolError(INVALID_INPUT, f"no grid file filed for study {study}: put the grid (GRDECL, EGRID + INIT, "
                                           f"or RESQML .epc with its .h5) in the inbox and have the data manager load it")
        egrids = [r for r in pick if Path(r["original"]).suffix.lower() in (".egrid", ".epc")]
        if len(egrids) > 1 or (egrids and len(pick) > 1 and Path(egrids[0]["original"]).suffix.lower() == ".epc"):
            raise ToolError(INVALID_INPUT, f"study {study} has several grid files ({[r['original'] for r in pick]}): "
                                           f"name the ones to import")
    paths = [store.verified_path(con, r["id"]) for r in pick]
    for r in pick:                                     # a RESQML package's .h5 must be the one loaded too
        if Path(r["original"]).suffix.lower() == ".epc":
            for h in rows:
                if Path(h["original"]).suffix.lower() == ".h5" and Path(h["original"]).parent == Path(r["original"]).parent:
                    store.verified_path(con, h["id"])
    return paths, [r["file_id"] for r in pick]


# ---------------------------------------------------------------- the geo version
def import_geo_model(cfg, files: list[str | Path], *, name: str, units: str | None = None,
                     unit_system: str | None = None, grid_title: str | None = None, kv_kh: float = 0.1,
                     minpv: float | None = None, pinch: float | None = None,
                     description: str | None = None, source_file_ids: list[int] | None = None,
                     data_source: dict | None = None, wells=None) -> dict:
    """Read the grid, check it, write its files, and make a geo version of model `name` (submitted for review).
    units: the grid's units when the file doesn't say (METRIC / FIELD); unit_system: the version's (a study's), the
    grid is converted to it (default: the grid's own). wells: a DataFrame of well paths (well_name, md, x, y, tvd) for
    the QC notebook's wells-against-grid check. minpv, pinch: the deck's MINPV and PINCH threshold for this grid (a
    grid file doesn't carry them; they decide which thin or small cells OPM keeps active)."""
    import pandas as pd

    from ..core.models import review_state
    from ..notebooks import runner
    from ..servers.data_server import DataService
    from ..servers.data_server import wrap as dwrap

    for u in (units, unit_system):
        if u is not None and u not in UNITS:
            raise ToolError(INVALID_INPUT, f"units are METRIC or FIELD, not {u}")
    g = read_files(files, grid_title=grid_title)
    if g.length_unit is None and units:
        g.length_unit = UNITS[units]
        g.notes.append(f"lengths in {UNITS[units].lower()}, as given (the file doesn't say)")
    target = to_units(g, unit_system)
    _undefined(g)
    cg = check(g)
    _fill_regions(g)
    assumptions = [f"imported from {', '.join(Path(p).name for p in g.files)} ({g.fmt.upper()}): geometry and cell "
                   f"arrays taken as given; no tops or logs behind them"]
    if "PERMY" not in g.arrays:
        g.arrays["PERMY"] = values(g.arrays["PERMX"]).copy()
        assumptions.append("PERMY = PERMX (no PERMY in the grid's files)")
    if "PERMZ" not in g.arrays:
        g.arrays["PERMZ"] = values(g.arrays["PERMX"]) * kv_kh
        assumptions.append(f"PERMZ = {kv_kh:g} x PERMX (no PERMZ in the grid's files)")
    assumptions += g.notes
    if g.left_out:
        assumptions.append(f"not imported: {', '.join(g.left_out[:20])}" +
                           (f" and {len(g.left_out) - 20} more" if len(g.left_out) > 20 else ""))
    if g.mapaxes and not g.map_coords:
        assumptions.append("coordinates in MAPAXES' local axes: well paths are turned into them to place the wells")
    if minpv is not None or pinch is not None:
        assumptions.append("deck options for this grid: " + ", ".join(
            x for x in (f"MINPV {minpv:g}" if minpv is not None else "", f"PINCH {pinch:g}" if pinch is not None else "")
            if x))
    regions = sorted(k for k in g.arrays if k in REGION_ARRAYS)
    if regions:
        assumptions.append(f"region arrays {', '.join(regions)} kept for the res model (its rule {{\"from\": \"grid\"}})")

    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name)
    svc = DataService("geo", cfg)

    def D(n, **k):
        r = dwrap(svc, n)(**k)
        if not r.get("ok"):
            raise ToolError(r.get("code", "ERROR"), r.get("message", "failed"), r.get("details"))
        return r

    existing = [m["version"] for m in svc.list_models(kind="geo")["models"] if m["model_name"] == name]
    out = cfg.file_store / "models" / "geo" / f"{slug}_v{(max(existing) if existing else 0) + 1}"
    written = write_files(g, out)

    act = cg.actnum.astype(bool)
    bulk = cg.volumes()
    poro = values(g.arrays["PORO"]).reshape(g.nz, g.ny, g.nx)
    ntg = values(g.arrays["NTG"]).reshape(g.nz, g.ny, g.nx) if "NTG" in g.arrays else 1.0
    pv = float((bulk * poro * ntg)[act].sum())
    top, base = float(cg.zc.min()), float(cg.zc.max())

    if source_file_ids is not None:
        src = list(source_file_ids)
    else:
        src = [D("register_file", path=str(p), kind="grid")["file_id"] for p in g.files]
    gid = D("register_file", path=written["grid"], kind="grid")["file_id"]
    region_ids = {k: D("register_file", path=p, kind="property", note=f"{k} from the imported grid, for the res "
                       f"model")["file_id"] for k, p in written["regions"].items()}
    spec = {"grid_import": {"format": g.fmt, "files": [str(p) for p in g.files], "length_unit": g.length_unit,
                            "mapaxes": g.mapaxes, "map_coords": g.map_coords, "left_out": g.left_out,
                            "regions": region_ids, "region_paths": written["regions"], "kv_kh": kv_kh if "PERMZ" not in g.arrays else None},
            **({"data_source": data_source} if data_source else {})}
    v = D("create_version", kind="geo", model_name=name, source_file_ids=src, header={
        "unit_system": target, "grid_type": "corner_point", "nx": g.nx, "ny": g.ny, "nz": g.nz, "grid_file_id": gid,
        **({"minpv": minpv} if minpv is not None else {}),
        **({"pinch_threshold": pinch} if pinch is not None else {}),
        "user_description": description, "assumptions_json": assumptions, "spec_json": spec})
    vid = v["version_id"]
    props = [{"keyword": k, "file_id": D("register_file", path=p, kind="property")["file_id"]}
             for k, p in written["arrays"].items()]
    D("write_tables", kind="geo", version_id=vid, table="geo_properties", rows=props)
    if g.faults:
        D("write_tables", kind="geo", version_id=vid, table="faults", rows=g.faults)
    if g.multflt:
        D("write_tables", kind="geo", version_id=vid, table="fault_multipliers",
          rows=[{"fault_name": k, "mult": m} for k, m in g.multflt.items()])
    val = D("run_validator", kind="geo", version_id=vid)
    if not val["passed"]:
        return {"ok": False, "status": "draft", "version_id": vid, "validator": val,
                "spoken_summary": val["spoken_summary"] + " The draft is kept for fixing."}

    folder = runner.qc_dir(cfg.file_store, name, v["version"], kind="geo", version_id=vid)
    folder.mkdir(parents=True, exist_ok=True)
    wells_file = None
    if wells is not None and len(wells):
        wells_file = "wells.csv"
        pd.DataFrame(wells).to_csv(folder / wells_file, index=False)
    runner.write_payload(folder, {
        "model_name": name, "version": v["version"], "version_id": vid, "db_path": str(cfg.database),
        "import": spec["grid_import"], "unit_system": target, "assumptions": assumptions,
        "validator_warnings": val["warnings"], "wells_file": wells_file})
    nb = runner.run_qc("geo_import", folder, cfg.database, vid, timeout=cfg.qc_timeout_s)
    if not nb["ok"]:
        return {"ok": False, "status": "draft", "version_id": vid, "qc_notebook": nb["notebook"],
                "error": nb["error"], "spoken_summary": f"The QC notebook failed ({nb['error']}). The draft is kept; "
                f"open {nb['notebook']} to see the failing cell."}
    D("register_file", path=nb["notebook"], kind="qc_report", note=f"executed QC notebook, geo version {vid}")
    D("register_file", path=nb["payload"], kind="qc_report", note=f"QC payload, geo version {vid}")
    if wells_file:
        D("register_file", path=str(folder / wells_file), kind="qc_report", note=f"well paths, geo version {vid}")
    rid = D("register_file", path=nb["html"], kind="qc_report")["file_id"]
    s = nb["summary"]
    qc_extra = {"qc_notebook": nb["notebook"], "qc_findings": s["counts"], "qc_overall": s["overall"],
                "qc_notebook_sha256": nb["notebook_sha256"]}
    pv_key, pv_val = ("pore_volume_rm3", pv) if target == "METRIC" else ("pore_volume_rb", pv / 5.614583)
    sub = D("submit_for_review", kind="geo", version_id=vid, qc_report_file_id=rid, metrics={
        "cells": g.ncell, "active_cells": int(act.sum()), pv_key: round(pv_val),
        "faults": len({f["fault_name"] for f in g.faults}), "imported_from": g.fmt,
        **{k: x for k, x in qc_extra.items() if k != "qc_notebook"}})
    n_active, n_faults = int(act.sum()), len({f["fault_name"] for f in g.faults})
    # the grid's arrays let go before Flow starts on the static view: on a big grid both don't fit in memory
    g.coord = g.zcorn = g.actnum = None
    g.arrays = {}
    del cg, act, bulk, poro, ntg
    import gc
    gc.collect()
    from .static_view import after_build
    sv = after_build(cfg, svc.con, vid)
    say = sv.pop("static_view_say")
    unit = "reservoir cubic metres" if target == "METRIC" else "reservoir barrels"
    findings = (f" The QC notebook flags {s['counts']['fail']} fail and {s['counts']['warn']} warn finding(s) for the "
                f"reviewer." if s["overall"] != "pass" else "")
    return {"ok": True, "status": sub["header"]["status"], "version_id": vid, "version": v["version"],
            "qc_report": nb["html"], **qc_extra, **sv, "grid": f"{g.nx} x {g.ny} x {g.nz}",
            "active_cells": n_active, pv_key: round(pv_val), "depth_range": [round(top, 1), round(base, 1)],
            "faults": n_faults, "regions": regions, "assumptions": assumptions,
            "spoken_summary": f"Geo model {name} version {v['version']} {review_state(sub)}: imported "
                              f"{g.fmt.upper()} grid {g.nx} by {g.ny} by {g.nz}, {n_active:,} active cells, "
                              f"pore volume {pv_val / 1e6:.1f} million {unit}"
                              + (f", {n_faults} fault{'s' if n_faults != 1 else ''}" if n_faults else "")
                              + "." + findings + say}
