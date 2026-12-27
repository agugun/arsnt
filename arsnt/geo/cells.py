"""Cells of a corner-point grid (#151): which cell a point is in, cell corners and volumes.

The geo modeler's own grids are regular areally (render.areal), so a point's column is a division. A grid from other
software (Petrel, RMS, an EGRID) has sloping, rotated pillars and split (faulted) nodes, so here a point is found the
general way: the pillars give each column's quadrilateral at the point's depth, the column's ZCORN gives each layer's
top and bottom there (bilinear in the column), and the point is in the cell whose top and bottom bound it.

    g = CornerGrid.from_grdecl("GRID.GRDECL")      # SPECGRID/COORD/ZCORN[/ACTNUM][/MAPAXES]
    g.locate(x, y, z)                              # (i, j, k) 1-based, or None outside the grid

Depths are positive down (ZCORN as Eclipse writes it). x, y are map coordinates; a grid given in MAPAXES' local
axes (GRIDUNIT without MAP) is located through MAPAXES.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

_TOKEN = re.compile(r"^(\d+)\*(.*)$")


_NO_DATA = {"ECHO", "NOECHO", "GRID", "EDIT", "PROPS", "REGIONS", "SOLUTION", "SUMMARY", "SCHEDULE", "RUNSPEC",
            "NONNC", "INIT", "NEWTRAN", "OLDTRAN", "ENDBOX", "END"}
MULTI_RECORD = {"FAULTS", "MULTFLT", "EQUALS", "COPY", "ADD", "MULTIPLY", "MULTREGT", "MINVALUE", "MAXVALUE"}
_TOK_RE = re.compile(r"'[^']*'|\"[^\"]*\"|/|[^\s/'\"]+")


def read_keywords(path: str | Path, names: set[str] | None = None, *, order: list | None = None,
                  _seen: set | None = None) -> dict[str, list]:
    """The keywords of a GRDECL-style file: {KEYWORD: its tokens up to '/'}, or for FAULTS, MULTFLT and the edit
    keywords {KEYWORD: [record tokens, ...]} (comments dropped, quotes kept, N*v as written: the values are the file's
    own text). INCLUDE files are read in place (relative to the including file). names: only these keywords' data
    are kept. order: appended with (keyword, file) as they come, every keyword (kept or not)."""
    path = Path(path)
    seen = _seen if _seen is not None else set()
    if path.resolve() in seen:
        raise ValueError(f"{path.name} includes itself")
    seen.add(path.resolve())
    out: dict[str, list] = {}
    cur: str | None = None
    rec: list[str] = []
    recs: list[list[str]] = []
    with open(path, errors="replace") as f:
        for line in f:
            line = line.split("--", 1)[0]
            ended = False
            for tok in _TOK_RE.findall(line):
                if ended:
                    break                           # after a record's '/', the rest of the line is a comment
                ended = tok == "/"
                if cur is None:
                    if tok == "/" or tok[0] in "'\"" or not re.match(r"^[A-Za-z]", tok):
                        continue                    # stray data or a terminator outside a keyword
                    cur, rec, recs = tok.upper(), [], []
                    if order is not None:
                        order.append((cur, str(path)))
                    if cur in _NO_DATA:
                        out.setdefault(cur, [])
                        cur = None
                    continue
                if tok != "/":
                    rec.append(tok)
                    continue
                if cur == "INCLUDE":
                    inc = Path(rec[0].strip("'\"")) if rec else None
                    if inc is None:
                        raise ValueError(f"{path.name}: INCLUDE without a file name")
                    inc = inc if inc.is_absolute() else path.parent / inc
                    if not inc.is_file():
                        raise ValueError(f"{path.name}: the included file {inc} is not there")
                    for k, v in read_keywords(inc, names, order=order, _seen=seen).items():
                        out[k] = v
                    cur = None
                elif cur in MULTI_RECORD:
                    if rec:
                        recs.append(rec)
                        rec = []
                    else:                           # an empty record ends the keyword
                        if names is None or cur in names:
                            out[cur] = out.get(cur, []) + recs
                        cur = None
                else:
                    if names is None or cur in names:
                        out[cur] = rec
                    cur = None
    if cur is not None and cur in MULTI_RECORD and recs and (names is None or cur in names):
        out[cur] = out.get(cur, []) + recs
    return out


def expand(tokens: list[str], dtype=float) -> np.ndarray:
    """Tokens with Eclipse repeats (N*value) as an array."""
    vals: list = []
    for t in tokens:
        m = _TOKEN.match(t)
        if m:
            vals.extend([dtype(m.group(2))] * int(m.group(1)))
        else:
            vals.append(dtype(t))
    return np.asarray(vals, dtype=dtype)


def mapaxes_transform(mapaxes) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """MAPAXES (x1 y1 x0 y0 x2 y2: a point on the y axis, the origin, a point on the x axis) as origin and unit axes."""
    if mapaxes is None or len(mapaxes) < 6:
        return None
    m = np.asarray(mapaxes[:6], dtype=float)
    o = m[2:4]
    ex, ey = m[4:6] - o, m[0:2] - o
    if not np.linalg.norm(ex) or not np.linalg.norm(ey):
        return None
    return o, ex / np.linalg.norm(ex), ey / np.linalg.norm(ey)


class CornerGrid:
    def __init__(self, nx: int, ny: int, nz: int, coord, zcorn, actnum=None, mapaxes=None, map_coords: bool = True):
        self.nx, self.ny, self.nz = int(nx), int(ny), int(nz)
        # as given (#544: the grid's derived copy keeps them to build the same grid again)
        self._source_actnum = None if actnum is None else np.asarray(actnum, dtype=int).reshape(-1)
        self._source_mapaxes = None if mapaxes is None else np.asarray(mapaxes, dtype=float).reshape(-1)
        self._map_coords = bool(map_coords)
        c = np.asarray(coord, dtype=float)
        if c.size != 6 * (nx + 1) * (ny + 1):
            raise ValueError(f"COORD has {c.size} values; a {nx} x {ny} grid needs {6 * (nx + 1) * (ny + 1)}")
        z = np.asarray(zcorn, dtype=float)
        if z.size != 8 * nx * ny * nz:
            raise ValueError(f"ZCORN has {z.size} values; a {nx} x {ny} x {nz} grid needs {8 * nx * ny * nz}")
        self.pillars = c.reshape(ny + 1, nx + 1, 2, 3)           # [j, i, top/bottom, xyz]
        self.zc = z.reshape(2 * nz, 2 * ny, 2 * nx)               # [2k+kp, 2j+jp, 2i+ip]
        self.actnum = (np.ones(nx * ny * nz, dtype=int) if actnum is None else np.asarray(actnum, dtype=int)
                       ).reshape(nz, ny, nx)
        # a local grid (MAPAXES, coordinates not in map units): map points are turned into grid coordinates
        self._tf = None if map_coords else mapaxes_transform(mapaxes)
        top, bot = self.pillars[:, :, 0, :2], self.pillars[:, :, 1, :2]
        lo = np.minimum(top, bot)
        hi = np.maximum(top, bot)
        # each column's areal box over the pillars' whole length (a quick filter before the exact test)
        self._lo = np.minimum.reduce([lo[:-1, :-1], lo[:-1, 1:], lo[1:, :-1], lo[1:, 1:]])
        self._hi = np.maximum.reduce([hi[:-1, :-1], hi[:-1, 1:], hi[1:, :-1], hi[1:, 1:]])
        self._last: tuple[int, int] | None = None

    # ------------------------------------------------------------ construction
    @classmethod
    def from_grdecl(cls, path: str | Path) -> "CornerGrid":
        kw = read_keywords(path, {"SPECGRID", "COORD", "ZCORN", "ACTNUM", "MAPAXES", "GRIDUNIT"})
        if "SPECGRID" not in kw or "COORD" not in kw or "ZCORN" not in kw:
            raise ValueError(f"{Path(path).name}: SPECGRID, COORD and ZCORN are needed")
        nx, ny, nz = (int(v) for v in kw["SPECGRID"][:3])
        unit = [t.strip("'\"").upper() for t in kw.get("GRIDUNIT", [])]
        return cls(nx, ny, nz, expand(kw["COORD"]), expand(kw["ZCORN"]),
                   expand(kw["ACTNUM"], int) if "ACTNUM" in kw else None,
                   expand(kw["MAPAXES"]) if "MAPAXES" in kw else None,
                   map_coords=len(unit) > 1 and unit[1] == "MAP" or "MAPAXES" not in kw)

    # ------------------------------------------------------------ geometry
    def to_grid_xy(self, x: float, y: float) -> tuple[float, float]:
        if self._tf is None:
            return x, y
        o, ex, ey = self._tf
        d = np.array([x, y]) - o
        return float(d @ ex), float(d @ ey)

    def _pillar_xy(self, z: float) -> np.ndarray:
        """Every pillar's x, y at depth z (straight pillars; a horizontal one keeps its top point)."""
        p = self.pillars
        dz = p[:, :, 1, 2] - p[:, :, 0, 2]
        t = np.divide(z - p[:, :, 0, 2], dz, out=np.zeros_like(dz), where=np.abs(dz) > 1e-9)
        return p[:, :, 0, :2] + t[..., None] * (p[:, :, 1, :2] - p[:, :, 0, :2])

    def _columns_at(self, x: float, y: float, z: float, near: tuple[int, int] | None = None) -> list[tuple]:
        """Columns (j, i) 0-based whose quadrilateral at depth z holds (x, y), with the point's (u, v) in it."""
        xy = self._pillar_xy(z)
        if near is not None:
            j0, i0 = near
            js = range(max(0, j0 - 1), min(self.ny, j0 + 2))
            is_ = range(max(0, i0 - 1), min(self.nx, i0 + 2))
            cand = [(j, i) for j in js for i in is_]
        else:
            m = (self._lo[..., 0] <= x) & (x <= self._hi[..., 0]) & (self._lo[..., 1] <= y) & (y <= self._hi[..., 1])
            cand = list(zip(*np.nonzero(m)))
        out = []
        for j, i in cand:
            q = np.array([xy[j, i], xy[j, i + 1], xy[j + 1, i + 1], xy[j + 1, i]])
            uv = _inverse_bilinear(q, np.array([x, y]))
            if uv is not None:
                out.append((int(j), int(i), uv))
        return out

    def layer_bounds(self, j: int, i: int, u: float, v: float) -> tuple[np.ndarray, np.ndarray]:
        """Top and bottom depth of every layer of column (j, i) at (u, v) in its quadrilateral (0-based)."""
        w = np.array([(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v])       # (ip, jp) = 00, 10, 01, 11
        zc = self.zc[:, 2 * j:2 * j + 2, 2 * i:2 * i + 2]                          # [2k+kp, jp, ip]
        corners = np.stack([zc[:, 0, 0], zc[:, 0, 1], zc[:, 1, 0], zc[:, 1, 1]], axis=-1)
        z = corners @ w
        return z[0::2], z[1::2]

    def locate(self, x: float, y: float, z: float, *, active_only: bool = True) -> tuple[int, int, int] | None:
        """The cell (i, j, k), 1-based, that holds the map point (x, y) at depth z; None outside the grid (or in an
        inactive cell, with active_only)."""
        x, y = self.to_grid_xy(x, y)
        cols = self._columns_at(x, y, z, self._last) if self._last else []
        if not cols:
            cols = self._columns_at(x, y, z)
        for j, i, (u, v) in cols:
            top, bot = self.layer_bounds(j, i, u, v)
            ks = np.flatnonzero((top <= z) & (z < bot))
            for k in ks:
                if not active_only or self.actnum[k, j, i]:
                    self._last = (j, i)
                    return i + 1, j + 1, int(k) + 1
        return None

    def corners(self) -> np.ndarray:
        """Every cell's 8 corners, [k, j, i, kp, jp, ip, xyz]."""
        nx, ny, nz = self.nx, self.ny, self.nz
        z = self.zc.reshape(nz, 2, ny, 2, nx, 2).transpose(0, 2, 4, 1, 3, 5)       # [k, j, i, kp, jp, ip]
        p = self.pillars
        pil = np.empty((ny, nx, 2, 2, 2, 3))                                       # [j, i, jp, ip, top/bot, xyz]
        for jp in (0, 1):
            for ip in (0, 1):
                pil[:, :, jp, ip] = p[jp:jp + ny, ip:ip + nx]
        top, bot = pil[..., 0, :], pil[..., 1, :]                                  # [j, i, jp, ip, xyz]
        dz = bot[..., 2] - top[..., 2]
        out = np.empty((nz, ny, nx, 2, 2, 2, 3))
        for kp in (0, 1):
            zz = z[:, :, :, kp]                                                    # [k, j, i, jp, ip]
            t = np.divide(zz - top[None, ..., 2], dz[None], out=np.zeros_like(zz), where=np.abs(dz[None]) > 1e-9)
            out[:, :, :, kp, :, :, :2] = top[None, ..., :2] + t[..., None] * (bot - top)[None, ..., :2]
            out[:, :, :, kp, :, :, 2] = zz
        return out

    def volumes(self) -> np.ndarray:
        """Bulk volume of every cell [k, j, i]: the hexahedron split into six tetrahedra along its main diagonal."""
        c = self.corners().reshape(self.nz, self.ny, self.nx, 8, 3)               # corner n = 4 kp + 2 jp + ip
        tets = ((0, 1, 3, 7), (0, 3, 2, 7), (0, 2, 6, 7), (0, 6, 4, 7), (0, 4, 5, 7), (0, 5, 1, 7))
        v = np.zeros((self.nz, self.ny, self.nx))
        for a, b, cc, d in tets:
            v += np.abs(np.einsum("...i,...i->...", c[..., b, :] - c[..., a, :],
                                  np.cross(c[..., cc, :] - c[..., a, :], c[..., d, :] - c[..., a, :]))) / 6.0
        return v


def _inverse_bilinear(q: np.ndarray, p: np.ndarray, tol: float = 1e-9) -> tuple[float, float] | None:
    """(u, v) in [0, 1]^2 with bilinear(q, u, v) = p, q the corners in order 00, 10, 11, 01; None if outside."""
    a, b, c, d = q
    if np.isnan(q).any():
        return None
    u, v = 0.5, 0.5
    for _ in range(20):
        f = (1 - u) * (1 - v) * a + u * (1 - v) * b + u * v * c + (1 - u) * v * d - p
        du = (1 - v) * (b - a) + v * (c - d)
        dv = (1 - u) * (d - a) + u * (c - b)
        det = du[0] * dv[1] - du[1] * dv[0]
        if abs(det) < 1e-12:
            return None
        su = (f[0] * dv[1] - f[1] * dv[0]) / det
        sv = (du[0] * f[1] - du[1] * f[0]) / det
        u, v = u - su, v - sv
        if abs(su) < tol and abs(sv) < tol:
            break
    e = 1e-7
    return (u, v) if -e <= u <= 1 + e and -e <= v <= 1 + e else None
