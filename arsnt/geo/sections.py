"""Imported grids' sections by depth, and faults on layer maps and sections (#535; G01/G02 of
agugun/arsnt-studio#98).

Sections (D1, D2): an imported corner-point grid's cells drawn between their own top and bottom depths, from the cell
geometry Core already reads from the registered grid file (geo_import_qc_lib.cell_geometry: the mean depth of each
cell's four top and four bottom corners, and its centre x, y in map coordinates). Along the section's row (along x) or
column (along y) the horizontal axis is the distance between the cell centres of each column (their mean over the
layers), from the first column, in the grid's length unit. The cells are sampled on depth bins as the built model's
section is (geo_qc_lib.fig_section: SECTION_BINS). An inactive cell, or one whose bottom isn't below its top
(inverted or zero thickness), draws nothing. A throw in ZCORN shows as it is in the geometry: nothing is detected.

Faults (D3, D4, D6): as the FAULTS records Core stored with the version (its geo `faults` table), with MULTFLT from
`fault_multipliers` ("MULTFLT 1, not set" where there is none). Nothing is detected, judged or checked.
  layer map  a segment whose K1-K2 holds the layer is drawn on its cells' faces, on the map's cell-index axes (a
             cell (i, j) spans i +- 0.5, j +- 0.5): X on the +i face, X- on the -i face, Y and Y- likewise in j, and Z
             or Z- as the cell's outline
  section    a face that crosses the section is drawn at its position between the cell centres, from the top of K1
             to the bottom of K2 at that column: X and X- faces on a section along x (a row), Y and Y- along y.
             Faces parallel to the section (Y along x, X along y) and Z faces don't cross it and aren't drawn.
"""
from __future__ import annotations

import numpy as np

from ..notebooks import geo_import_qc_lib as iq
from . import grid_quality as GQ
from . import volumes as VOL

SECTION_BINS = 240            # as geo_qc_lib.fig_section's default nbins
FAULT_COLOUR = "#d62728"


# ---------------------------------------------------------------- loading
def load_faults(con, data: dict) -> None:
    """The version's FAULTS segments and MULTFLT, as stored (#535)."""
    vid = data["version_id"]
    data["faults"] = [dict(r) for r in con.execute(
        "SELECT fault_name, i1, i2, j1, j2, k1, k2, face FROM faults WHERE version_id = ? ORDER BY id", (vid,))]
    data["fault_multipliers"] = {r["fault_name"]: float(r["mult"]) for r in con.execute(
        "SELECT fault_name, mult FROM fault_multipliers WHERE version_id = ?", (vid,))}


def multflt(data: dict, name: str) -> str:
    m = (data.get("fault_multipliers") or {}).get(name)
    return "MULTFLT 1, not set" if m is None else f"MULTFLT {m:g}"


# ---------------------------------------------------------------- sections by depth
def _geometry(data: dict) -> dict | None:
    """The corner-point grid's cell geometry (top, bottom, centre x, y per [k, j, i]), read once; None without one."""
    if "_corner_geometry" not in data:
        cg = VOL.corner_grid(data) if data.get("layer_depths") is None else None
        data["_corner_geometry"] = iq.cell_geometry({"grid": cg}) if cg is not None else None
    return data["_corner_geometry"]


def by_depth(data: dict) -> bool:
    """An imported (or deck) grid whose cells Core can place by depth: one with a corner-point geometry."""
    return data.get("layer_depths") is None and _geometry(data) is not None


def columns(data: dict, along: str, i: int, j: int) -> dict:
    """The section's columns (0-based i, j): their distance from the first column, and each cell's top and bottom
    [k, column], with the active cells."""
    m = _geometry(data)
    sl = (slice(None), j, slice(None)) if along == "x" else (slice(None), slice(None), i)
    x, y = np.nanmean(m["x"][sl], axis=0), np.nanmean(m["y"][sl], axis=0)
    pos = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    act = VOL.active({**data, VOL.FILTER_MASK: None})[sl]     # a cell filter (#520) only marks cells left out
    return {"pos": pos, "top": m["top"][sl], "bottom": m["bottom"][sl], "active": act, "slice": sl,
            "unit": GQ.length_unit(data)}


def raster(values: np.ndarray, c: dict, nbins: int = SECTION_BINS) -> tuple[np.ndarray, np.ndarray]:
    """Depth bins and the [bin, column] picture of a [k, column] array: each active cell with its bottom below its
    top fills the bins whose centre is between them."""
    top, bot = c["top"], c["bottom"]
    draw = c["active"] & np.isfinite(top) & np.isfinite(bot) & (bot > top)
    if draw.any():
        lo, hi = float(top[draw].min()), float(bot[draw].max())
    else:
        lo, hi = 0.0, 1.0
    edges = np.linspace(lo, hi, nbins + 1)
    z = 0.5 * (edges[1:] + edges[:-1])
    img = np.full((nbins, top.shape[1]), np.nan)
    zz = z[:, None]
    with np.errstate(invalid="ignore"):
        for k in range(top.shape[0]):                             # one layer at a time, over all columns
            hit = draw[k][None, :] & (zz >= top[k][None, :]) & (zz < bot[k][None, :])
            img = np.where(hit, np.broadcast_to(values[k][None, :], img.shape), img)
    return z, img


def layer_at(c: dict, col: int, depth: float) -> int | None:
    """The 0-based layer of a section column at a depth: the active cell whose top and bottom hold it."""
    for k in range(c["top"].shape[0]):
        if c["active"][k, col] and c["top"][k, col] <= depth < c["bottom"][k, col]:
            return k
    return None


def column_at(c: dict, x: float) -> int:
    return int(np.argmin(np.abs(c["pos"] - float(x))))


def layer_lines(c: dict):
    """Each layer's top as a thin line, and the last layer's bottom (D2)."""
    import plotly.graph_objects as go
    out = []
    lines = [c["top"][k] for k in range(c["top"].shape[0])] + [c["bottom"][-1]]
    for z in lines:
        out.append(go.Scatter(x=c["pos"], y=np.where(np.isfinite(z), z, np.nan), mode="lines", showlegend=False,
                              hoverinfo="skip", line=dict(color="rgba(0,0,0,0.35)", width=0.7), meta={"role": "skip"}))
    return out


# ---------------------------------------------------------------- faults
def _segments(data: dict):
    for f in data.get("faults") or []:
        yield f, str(f.get("face", "")).upper()


def map_trace(data: dict, layer: int):
    """D3: the faults on one layer, on the layer map's cell-index axes; None where no segment reaches the layer."""
    import plotly.graph_objects as go
    xs, ys, text, names = [], [], [], {}
    for f, face in _segments(data):
        if not f["k1"] <= layer <= f["k2"]:
            continue
        label = f"{f['fault_name']} ({face}) · {multflt(data, f['fault_name'])}"
        names[f["fault_name"]] = names.get(f["fault_name"], 0) + 1
        for i in range(f["i1"], f["i2"] + 1):
            for j in range(f["j1"], f["j2"] + 1):
                if face in ("X", "X-"):
                    x = i + 0.5 if face == "X" else i - 0.5
                    pts = [(x, j - 0.5), (x, j + 0.5)]
                elif face in ("Y", "Y-"):
                    y = j + 0.5 if face == "Y" else j - 0.5
                    pts = [(i - 0.5, y), (i + 0.5, y)]
                else:                                             # Z, Z-: the cell's outline on its layer
                    pts = [(i - 0.5, j - 0.5), (i + 0.5, j - 0.5), (i + 0.5, j + 0.5), (i - 0.5, j + 0.5),
                           (i - 0.5, j - 0.5)]
                for p in pts:
                    xs.append(p[0])
                    ys.append(p[1])
                    text.append(label)
                xs.append(None)
                ys.append(None)
                text.append(None)
    if not names:
        return None, {}
    return go.Scatter(x=xs, y=ys, mode="lines", text=text, line=dict(color=FAULT_COLOUR, width=3), showlegend=False,
                      name="faults", meta={"role": "faults"}, hovertemplate="%{text}<extra>fault</extra>"), names


def section_trace(data: dict, c: dict, along: str, i: int, j: int):
    """D4: the faces crossing a section (0-based i, j of the row or column), at their position between the cell
    centres, from the top of K1 to the bottom of K2 at that column; None where none crosses it."""
    import plotly.graph_objects as go
    pos, n = c["pos"], len(c["pos"])
    xs, ys, text, names = [], [], [], {}
    for f, face in _segments(data):
        if along == "x" and face in ("X", "X-") and f["j1"] <= j + 1 <= f["j2"]:
            cells = range(f["i1"], f["i2"] + 1)
        elif along == "y" and face in ("Y", "Y-") and f["i1"] <= i + 1 <= f["i2"]:
            cells = range(f["j1"], f["j2"] + 1)
        else:
            continue
        label = f"{f['fault_name']} ({face}) · {multflt(data, f['fault_name'])}"
        drawn = False
        for cell in cells:
            col = cell - 1
            if not 0 <= col < n:
                continue
            nb = col + 1 if face in ("X", "Y") else col - 1
            x = 0.5 * (pos[col] + pos[nb]) if 0 <= nb < n else float(pos[col])
            k1, k2 = f["k1"] - 1, min(f["k2"], c["top"].shape[0]) - 1
            if k1 > k2:
                continue
            z0, z1 = c["top"][k1, col], c["bottom"][k2, col]
            if not (np.isfinite(z0) and np.isfinite(z1)):
                continue
            xs += [x, x, None]
            ys += [float(z0), float(z1), None]
            text += [label, label, None]
            drawn = True
        if drawn:
            names[f["fault_name"]] = names.get(f["fault_name"], 0) + 1
    if not names:
        return None, {}
    return go.Scatter(x=xs, y=ys, mode="lines", text=text, line=dict(color=FAULT_COLOUR, width=3), showlegend=False,
                      name="faults", meta={"role": "faults"}, hovertemplate="%{text}<extra>fault</extra>"), names


def fault_stats(names: dict) -> list[dict]:
    """The faults a picture draws: each name with its segment count."""
    return [{"name": k, "segments": v} for k, v in sorted(names.items())]


# ---------------------------------------------------------------- layer maps in map coordinates (#540)
# An imported grid's layer map in map x, y (D5 of #535): each cell's top face, the quadrilateral through its four top
# corners (CornerGrid.corners(), MAPAXES applied), as two triangles of one flat mesh3d (z = 0) coloured per cell
# (intensitymode "cell"): exact colours in one trace, no colour classes. Faults on the face's shared top edge.
def map_available(data: dict) -> bool:
    """A layer map in map coordinates needs a corner-point geometry (not a built model, not a deck-only grid)."""
    return data.get("layer_depths") is None and not data.get("areal") and VOL.corner_grid(data) is not None


def top_corners(data: dict) -> np.ndarray:
    """[k, j, i, jp, ip, xy]: the four top corners of every cell in map x, y; read once."""
    if "_top_corners" not in data:
        data["_top_corners"] = VOL.corner_grid(data).corners()[:, :, :, 0, :, :, :2]
    return data["_top_corners"]


QUAD = ((0, 0), (0, 1), (1, 1), (1, 0))          # (jp, ip): around the top face


def map_cells(data: dict, layer: int, draw: np.ndarray):
    """The cells drawn (a [j, i] mask) as mesh3d vertices and triangles: four vertices per cell, two triangles
    (around QUAD), in the order of np.argwhere(draw). Returns x, y, i, j, k and the (j, i) of each cell."""
    tc = top_corners(data)[layer - 1]
    ji = np.argwhere(draw)
    q = np.stack([tc[ji[:, 0], ji[:, 1], jp, ip] for jp, ip in QUAD], axis=1)      # [cell, 4, xy]
    base = 4 * np.arange(len(ji))
    tri = np.concatenate([np.stack([base, base + 1, base + 2], 1), np.stack([base, base + 2, base + 3], 1)], 0)
    order = np.argsort(np.concatenate([np.arange(len(ji))] * 2), kind="stable")    # cell by cell: t0, t1, t0, ...
    tri = tri[order]
    return q[..., 0].ravel(), q[..., 1].ravel(), tri[:, 0], tri[:, 1], tri[:, 2], ji


def mesh(x, y, i, j, k, intensity=None, **kw):
    import plotly.graph_objects as go
    n = len(x)
    return go.Mesh3d(x=x, y=y, z=np.zeros(n), i=i, j=j, k=k, flatshading=True,
                     **({"intensity": intensity, "intensitymode": "cell"} if intensity is not None else {}), **kw)


def cell_at_map(data: dict, layer: int, draw: np.ndarray, x: float, y: float) -> tuple[int, int] | None:
    """D5: the 0-based (i, j) of the drawn cell whose top face holds (x, y), from the triangles drawn; None if none."""
    tc = top_corners(data)[layer - 1]
    ji = np.argwhere(draw)
    if not len(ji):
        return None
    q = np.stack([tc[ji[:, 0], ji[:, 1], jp, ip] for jp, ip in QUAD], axis=1)      # [cell, 4, xy]
    p = np.array([float(x), float(y)])
    for a, b, c in ((0, 1, 2), (0, 2, 3)):
        hit = _in_triangle(p, q[:, a], q[:, b], q[:, c])
        if hit.any():
            jj, ii = ji[int(np.argmax(hit))]
            return int(ii), int(jj)
    return None


def _in_triangle(p, a, b, c) -> np.ndarray:
    v0, v1, v2 = c - a, b - a, p - a
    d00, d01, d02 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v0 * v2).sum(1)
    d11, d12 = (v1 * v1).sum(1), (v1 * v2).sum(1)
    den = d00 * d11 - d01 * d01
    with np.errstate(divide="ignore", invalid="ignore"):
        u = (d11 * d02 - d01 * d12) / den
        v = (d00 * d12 - d01 * d02) / den
    eps = 1e-9
    return (den != 0) & (u >= -eps) & (v >= -eps) & (u + v <= 1 + eps)


def map_fault_trace(data: dict, layer: int):
    """D4: the faults on the layer, each FAULTS face along its cells' shared top edge in map x, y; None if none."""
    import plotly.graph_objects as go
    tc = top_corners(data)[layer - 1]
    nx, ny = data["nx"], data["ny"]
    xs, ys, text, names = [], [], [], {}
    edges = {"X": ((0, 1), (1, 1)), "X-": ((0, 0), (1, 0)), "Y": ((1, 0), (1, 1)), "Y-": ((0, 0), (0, 1))}
    for f, face in _segments(data):
        if not f["k1"] <= layer <= f["k2"]:
            continue
        label = f"{f['fault_name']} ({face}) · {multflt(data, f['fault_name'])}"
        drawn = False
        for i in range(f["i1"], f["i2"] + 1):
            for j in range(f["j1"], f["j2"] + 1):
                if not (1 <= i <= nx and 1 <= j <= ny):
                    continue
                c = tc[j - 1, i - 1]
                pts = [c[jp, ip] for jp, ip in edges[face]] if face in edges else \
                    [c[jp, ip] for jp, ip in QUAD + ((0, 0),)]               # Z, Z-: the top face's outline
                for p in pts:
                    xs.append(float(p[0]))
                    ys.append(float(p[1]))
                    text.append(label)
                xs.append(None)
                ys.append(None)
                text.append(None)
                drawn = True
        if drawn:
            names[f["fault_name"]] = names.get(f["fault_name"], 0) + 1
    if not names:
        return None, {}
    return go.Scatter3d(x=xs, y=ys, z=[None if v is None else 0.0 for v in xs], mode="lines", text=text,
                        line=dict(color=FAULT_COLOUR, width=5), showlegend=False, name="faults",
                        meta={"role": "faults"}, hovertemplate="%{text}<extra>fault</extra>"), names


def cell_centre_xy(data: dict, layer: int, i: int, j: int) -> tuple[float, float]:
    """The mean of a cell's four top corners in map x, y (0-based i, j)."""
    c = top_corners(data)[layer - 1, j, i]
    return float(c[..., 0].mean()), float(c[..., 1].mean())
