"""ADDZCORN applied to ZCORN (#174). OPM Flow refuses ADDZCORN (Volve adds fault throws with it), so the importer
adds the shifts to the deck's ZCORN itself and the built deck has no ADDZCORN. The rules are OPM's parser's
(opm-common EclipseGrid::addZCORN), checked against its cell depths:

- a box IX1-IX2, JY1-JY2, KZ1-KZ2 moves every corner of its cells; where IX1A, IX2A, JY1A, JY2A are one cell
  beyond the box (their default), the neighbouring cells' corners on the box's pillars move too, so no fault opens;
- with IX1, IX2, JY1 or JY2 zero, one corner of the cell (max(IX1, IX2), max(JY1, JY2)) moves: the corner on the
  side whose limit is not zero (0 66 51 0: cell 66, 51, its high-I low-J corner);
- ACTION moves the top corners, the bottom corners, or both (BOTH or ALL, the default).
"""
from __future__ import annotations

import numpy as np

# corner c of a cell: 0 (low i, low j), 1 (high i, low j), 2 (low i, high j), 3 (high i, high j)
_DI, _DJ = (0, 1, 0, 1), (0, 0, 1, 1)


class AddZcornError(ValueError):
    pass


def _items(rec: list) -> list:
    return (list(rec) + [None] * 12)[:12]


def corner_shifts(recs: list[list], nx: int, ny: int, nz: int) -> np.ndarray:
    """The shift of every ZCORN value (in ZCORN order) from ADDZCORN's records, applied in order."""
    shift = np.zeros(8 * nx * ny * nz)

    def add(v, i, j, k, c, top, bottom):
        if not (0 <= i < nx and 0 <= j < ny and 0 <= k < nz):
            return
        base = k * 8 * nx * ny + (2 * j + _DJ[c]) * 2 * nx + 2 * i + _DI[c]
        if top:
            shift[base] += v
        if bottom:
            shift[base + 4 * nx * ny] += v

    for rec in recs:
        v, ix1, ix2, jy1, jy2, kz1, kz2, ix1a, ix2a, jy1a, jy2a, action = _items(rec)
        if None in (v, ix1, ix2, jy1, jy2, kz1, kz2):
            raise AddZcornError(f"ADDZCORN record {rec}: the value and the box (items 1-7) are needed")
        v, ix1, ix2, jy1, jy2, kz1, kz2 = float(v), *(int(x) for x in (ix1, ix2, jy1, jy2, kz1, kz2))
        action = str(action or "BOTH").strip("'").upper()
        action = "BOTH" if action == "ALL" else action
        if action not in ("TOP", "BOTTOM", "BOTH"):
            raise AddZcornError(f"ADDZCORN: ACTION must be TOP, BOTTOM, BOTH or ALL, not {action}")
        top, bottom = action in ("TOP", "BOTH"), action in ("BOTTOM", "BOTH")
        if kz2 < kz1:
            raise AddZcornError(f"ADDZCORN record {rec}: KZ2 is below KZ1")
        ks = range(kz1 - 1, kz2)
        if 0 in (ix1, ix2, jy1, jy2):                       # one corner of one cell
            i, j = max(ix1, ix2) - 1, max(jy1, jy2) - 1
            cs = [c for c, on in ((0, ix1 > 0 and jy2 > 0), (1, ix2 > 0 and jy2 > 0),
                                  (2, ix1 > 0 and jy1 > 0), (3, ix2 > 0 and jy1 > 0)) if on]
            for k in ks:
                for c in cs:
                    add(v, i, j, k, c, top, bottom)
            continue
        if ix2 < ix1 or jy2 < jy1:
            raise AddZcornError(f"ADDZCORN record {rec}: IX2 and JY2 must not be below IX1 and JY1")
        d = lambda x, dflt: dflt if x is None or int(x) == -1 else int(x)  # noqa: E731
        ix1a, ix2a = d(ix1a, max(0, ix1 - 1)), d(ix2a, min(nx, ix2 + 1))
        jy1a, jy2a = d(jy1a, max(0, jy1 - 1)), d(jy2a, min(ny, jy2 + 1))
        left, right, low, high = ix1a == ix1 - 1, ix2a == ix2 + 1, jy1a == jy1 - 1, jy2a == jy2 + 1
        i0, i1, j0, j1 = ix1 - 1, ix2 - 1, jy1 - 1, jy2 - 1        # the box, 0-based, inclusive
        for k in ks:
            for j in range(j0, j1 + 1):
                for i in range(i0, i1 + 1):
                    for c in range(4):
                        add(v, i, j, k, c, top, bottom)
                if left:
                    add(v, i0 - 1, j, k, 1, top, bottom)
                    add(v, i0 - 1, j, k, 3, top, bottom)
                if right:
                    add(v, i1 + 1, j, k, 0, top, bottom)
                    add(v, i1 + 1, j, k, 2, top, bottom)
            for i in range(i0, i1 + 1):
                if low:
                    add(v, i, j0 - 1, k, 2, top, bottom)
                    add(v, i, j0 - 1, k, 3, top, bottom)
                if high:
                    add(v, i, j1 + 1, k, 0, top, bottom)
                    add(v, i, j1 + 1, k, 1, top, bottom)
            for on, i, j, c in ((left and low, i0 - 1, j0 - 1, 3), (right and low, i1 + 1, j0 - 1, 2),
                                (left and high, i0 - 1, j1 + 1, 1), (right and high, i1 + 1, j1 + 1, 0)):
                if on:
                    add(v, i, j, k, c, top, bottom)
    return shift


def zcorn_text(z: np.ndarray) -> str:
    """ZCORN as deck text, equal neighbours written N*value, each value as Python writes it (exact)."""
    z = np.asarray(z, dtype=float)
    starts = np.flatnonzero(np.r_[True, z[1:] != z[:-1]])
    counts = np.diff(np.r_[starts, len(z)])
    toks = [f"{n}*{float(z[s])!r}" if n > 1 else repr(float(z[s]))
            for s, n in zip(starts.tolist(), counts.tolist())]
    return "ZCORN\n" + "\n".join(" ".join(toks[i:i + 8]) for i in range(0, len(toks), 8)) + " /\n"
