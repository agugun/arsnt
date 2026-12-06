"""Small corner-point grids as other software exports them (#151): rotated, sloping pillars, a fault with a throw
(split ZCORN), FAULTS and MULTFLT, two SATNUM regions, some inactive cells."""
from __future__ import annotations

from pathlib import Path

import numpy as np

NX, NY, NZ = 6, 5, 3
DX, DY = 100.0, 120.0
ROT = np.radians(30.0)                  # i axis 30 deg anticlockwise from east
ORIGIN = (452000.0, 6780000.0)
TOP, DZ, DIP = 2000.0, 10.0, 0.02       # top depth, layer thickness, dip along i (m/m)
THROW = 15.0                            # the fault between i = 3 and i = 4 drops the east block


def node_xy(i: float, j: float) -> tuple[float, float]:
    u, v = i * DX, j * DY
    return (ORIGIN[0] + u * np.cos(ROT) - v * np.sin(ROT), ORIGIN[1] + u * np.sin(ROT) + v * np.cos(ROT))


def surface(i_node: float, k: int, east: bool) -> float:
    return TOP + DIP * i_node * DX + k * DZ + (THROW if east else 0.0)


def arrays():
    """coord, zcorn, actnum, poro, permx, satnum in Eclipse order."""
    coord = []
    for j in range(NY + 1):
        for i in range(NX + 1):
            x, y = node_xy(i, j)
            coord += [x, y, TOP - 50.0, x + 5.0, y + 3.0, TOP + 200.0]   # pillars lean a little
    # corner x, y on a sloping pillar depend on depth: the cell corners lie on the pillar lines by construction
    z = np.zeros((2 * NZ, 2 * NY, 2 * NX))
    for k in range(NZ):
        for kp in (0, 1):
            for j in range(NY):
                for jp in (0, 1):
                    for i in range(NX):
                        for ip in (0, 1):
                            z[2 * k + kp, 2 * j + jp, 2 * i + ip] = surface(i + ip, k + kp, east=i >= 3)
    act = np.ones((NZ, NY, NX), dtype=int)
    act[2, 0, 0] = 0
    act[2, 0, 1] = 0
    kk, jj, ii = np.meshgrid(range(NZ), range(NY), range(NX), indexing="ij")
    poro = 0.15 + 0.02 * kk + 0.005 * ii
    permx = 50.0 * (1 + ii) * (1 + jj)
    satnum = np.where(ii >= 3, 2, 1)
    return (np.array(coord), z.reshape(-1), act.reshape(-1), poro.reshape(-1), permx.reshape(-1),
            satnum.reshape(-1))


def _kw(name, vals, fmt="{:.6g}"):
    toks = [fmt.format(v) for v in vals]
    return f"{name}\n" + "\n".join(" " + " ".join(toks[i:i + 6]) for i in range(0, len(toks), 6)) + "\n/\n\n"


def write_grdecl(folder: Path, *, units: str | None = "METRES", props_apart: bool = True,
                 mapaxes: bool = False, multflt: bool = True) -> list[Path]:
    """A Petrel-style export: the geometry file (with FAULTS, and MULTFLT if multflt) and a property file. Returns
    the paths."""
    coord, zcorn, act, poro, permx, satnum = arrays()
    folder.mkdir(parents=True, exist_ok=True)
    g = folder / "FIELD_GRID.GRDECL"
    text = "-- exported by a geomodelling package\nPINCH\n/\n\n"
    if mapaxes:
        text += "MAPAXES\n 0 1 0 0 1 0 /\n\n"
    if units:
        text += f"GRIDUNIT\n '{units}' '' /\n\n"
    text += f"SPECGRID\n {NX} {NY} {NZ} 1 F /\n\n"
    text += _kw("COORD", coord, "{:.3f}") + _kw("ZCORN", zcorn, "{:.4f}") + _kw("ACTNUM", act, "{:d}")
    text += "FAULTS\n 'F1' 3 3 1 5 1 3 'X' /\n 'F1' 3 3 1 1 1 1 'X' /\n/\n\n"
    if multflt:
        text += "MULTFLT\n 'F1' 0.1 /\n/\n\n"
    props = _kw("PORO", poro, "{:.4f}") + _kw("PERMX", permx, "{:.2f}") + _kw("SATNUM", satnum, "{:d}") + \
        _kw("FACIES", satnum, "{:d}")
    if props_apart:
        g.write_text(text)
        p = folder / "FIELD_PROPS.GRDECL"
        p.write_text(props)
        return [g, p]
    g.write_text(text + props)
    return [g]


def cell_centre(i: int, j: int, k: int) -> tuple[float, float, float]:
    """The centre (x, y, depth) of cell (i, j, k), 1-based, as the sample grid makes it."""
    east = i - 1 >= 3
    zt = (surface(i - 1, k - 1, east) + surface(i, k - 1, east)) / 2
    zb = (surface(i - 1, k, east) + surface(i, k, east)) / 2
    zm = (zt + zb) / 2
    # pillars lean (5, 3) over 250 m: the corners move with depth
    t = (zm - (TOP - 50.0)) / 250.0
    x, y = node_xy(i - 0.5, j - 0.5)
    return x + 5.0 * t, y + 3.0 * t, zm


def corner_points() -> np.ndarray:
    """The sample grid's corners [k, j, i, kp, jp, ip, xyz] (map coordinates, depth down)."""
    from arsnt.geo.cells import CornerGrid
    coord, zcorn, act, *_ = arrays()
    return CornerGrid(NX, NY, NZ, coord, zcorn, act).corners()


def write_resqml(folder: Path, *, local_crs: bool = True, z_up: bool = False, feet_z: bool = False) -> Path:
    """The sample grid as a RESQML 2.0.1 package (.epc + .h5) made with resqpy: in a local CRS (offset to the grid's
    origin) if local_crs, z up (elevations) if z_up, z in feet (x, y in metres) if feet_z."""
    import resqpy.model as rq
    import resqpy.property as rqp
    from resqpy.crs import Crs
    from resqpy.rq_import import grid_from_cp
    _, _, act, poro, permx, satnum = arrays()
    folder.mkdir(parents=True, exist_ok=True)
    epc = folder / "sample.epc"
    m = rq.new_model(str(epc), quiet=True)
    xo, yo = ORIGIN if local_crs else (0.0, 0.0)
    crs = Crs(m, xy_units="m", z_units="ft" if feet_z else "m", z_inc_down=not z_up, x_offset=xo, y_offset=yo)
    crs.create_xml()
    cp = corner_points().copy()
    cp[..., 0] -= xo
    cp[..., 1] -= yo
    if feet_z:
        cp[..., 2] /= 0.3048
    if z_up:
        cp[..., 2] *= -1.0
    g = grid_from_cp(m, cp, crs.uuid, active_mask=act.reshape(NZ, NY, NX).astype(bool), known_to_be_straight=True)
    g.write_hdf5()
    g.create_xml(title="SampleGrid")
    shape = (NZ, NY, NX)
    for arr, kw, kind, facet, uom, disc in ((poro, "PORO", "porosity", None, "m3/m3", False),
                                            (permx, "PERMI", "permeability rock", "I", "mD", False),
                                            (satnum, "SATNUM", "region initialization", None, None, True)):
        rqp.Property.from_array(m, arr.reshape(shape).astype(int if disc else float), "sample", kw, g.uuid,
                                property_kind=kind, indexable_element="cells", facet_type="direction" if facet else None,
                                facet=facet, uom=uom, discrete=disc)
    m.store_epc()
    return epc
