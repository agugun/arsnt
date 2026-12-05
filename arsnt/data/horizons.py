"""OpenWorks interpretation exports, as Equinor gives Volve's (#191): horizons, fault sticks and fault polygons.

Horizon (`Horizons/.../Hugin_Fm_Top+...+DEPTH.dat`): a `#` header (the export's CRS, as "Source cartographic system
name: ST_ED50_UTM31N_P23031_T1133"), then the survey, the horizon's name, the interpreter, the domain (DEPTH or TIME),
a remark line, and inline, crossline, x, y, z per point, comma-delimited.

Fault sticks (`Faults/Volve_Official_Faults.dat`): fixed columns (the folder's README): x 3-12, y 14-24, TWT 26-36,
the point's number on its stick at 52, the fault's name from 53.

Fault polygons (`Fault_polygons/*.dat`): a `!` header, "New Mapping Polygon Set", then per polygon a "Mapping
Polygon" line, a line with its number of points, and x, y, z per point.

The data manager files them (horizons as surfaces, faults as faults) with what is said here; the geo modeler can take
a depth horizon as a surface of the grid (geo.json "horizons").
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd


def _head(path: Path, n: int = 80) -> list[str]:
    with open(path, encoding="latin-1", errors="replace") as f:
        return [next(f, "") for _ in range(n)]


def is_horizon(path: Path) -> bool:
    h = "".join(_head(path))
    return "3DHorizon" in h or ("Item:horizonName" in h and "Item:z" in h)


def is_fault_polygons(path: Path) -> bool:
    return any(x.startswith("New Mapping Polygon Set") for x in _head(path, 200))


def is_fault_sticks(path: Path) -> bool:
    rows = [x for x in _head(path, 20) if x.strip()]
    return bool(rows) and all(re.match(r"^\s+\d+\.\d+\s+\d+\.\d+\s+-?\d+\.\d+", x) and len(x) > 60 for x in rows)


def _crs(lines: list[str]) -> str | None:
    for x in lines:
        m = re.search(r"(?:Source|Target export data file) cartographic system name:\s*(\S+)", x) or \
            re.search(r"^\S\s+name\s*:\s*(\S+)", x)
        if m:
            return m.group(1)
    return None


def read_horizon(path: Path) -> pd.DataFrame:
    """x, y, z per point; attrs: name, domain (DEPTH or TIME), survey, crs."""
    with open(path, encoding="latin-1", errors="replace") as f:
        lines = f.read().splitlines()
    header = [x for x in lines if x.startswith("#")]
    body = [x for x in lines if not x.startswith("#")]
    info = [x.strip() for x in body[:6]]
    first = next(i for i, x in enumerate(body) if x.count(",") >= 4)
    pts = np.loadtxt(body[first:], delimiter=",", usecols=(2, 3, 4), ndmin=2)
    out = pd.DataFrame(pts, columns=["x", "y", "z"])
    domain = next((x for x in info if x.upper() in ("DEPTH", "TIME")), None)
    out.attrs.update({"survey": info[0] if info else None, "name": info[1] if len(info) > 1 else Path(path).stem,
                      "domain": domain.upper() if domain else None, "crs": _crs(header)})
    return out


def horizon_inspect(path: Path) -> dict:
    h = read_horizon(path)
    return {"name": h.attrs["name"], "domain": h.attrs["domain"], "survey": h.attrs["survey"], "crs": h.attrs["crs"],
            "points": len(h), "x": [float(h.x.min()), float(h.x.max())], "y": [float(h.y.min()), float(h.y.max())],
            "z": [float(h.z.min()), float(h.z.max())], "z_unit": "m" if h.attrs["domain"] == "DEPTH" else "ms"}


def read_fault_sticks(path: Path) -> pd.DataFrame:
    rows = []
    with open(path, encoding="latin-1", errors="replace") as f:
        for x in f:
            if len(x) > 53 and x[2:12].strip():
                rows.append((float(x[2:12]), float(x[13:24]), float(x[25:36]), x[52:100].strip()))
    return pd.DataFrame(rows, columns=["x", "y", "twt", "fault"])


def fault_sticks_inspect(path: Path) -> dict:
    s = read_fault_sticks(path)
    return {"faults": int(s["fault"].nunique()), "points": len(s), "domain": "TIME", "z_unit": "ms",
            "crs": "UTM zone 31N (the folder's README)"}


def read_fault_polygons(path: Path) -> pd.DataFrame:
    """x, y, z and the polygon's number per point."""
    with open(path, encoding="latin-1", errors="replace") as f:
        lines = [x for x in f.read().splitlines() if not x.startswith("!")]
    rows, poly, left = [], 0, 0
    for i, x in enumerate(lines):
        if x.startswith("Mapping Polygon"):
            poly += 1
            left = int(lines[i + 1].split()[2])
            continue
        if left and re.match(r"^\s+-?\d", x):
            v = x.split()
            rows.append((float(v[0]), float(v[1]), float(v[2]), poly))
            left -= 1
    return pd.DataFrame(rows, columns=["x", "y", "z", "polygon"])


def fault_polygons_inspect(path: Path) -> dict:
    with open(path, encoding="latin-1", errors="replace") as f:
        head = f.read(20000)
    p = read_fault_polygons(path)
    domain = "TIME" if " TIME " in head else "DEPTH" if " DEPTH " in head else None
    return {"polygons": int(p["polygon"].nunique()), "points": len(p), "domain": domain,
            "crs": _crs(head.splitlines())}


def surface_at(horizon: pd.DataFrame, gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    """The horizon's depth at points (gx, gy): linear between its points, the nearest point outside them."""
    from scipy.interpolate import griddata
    pts = horizon[["x", "y"]].to_numpy()
    z = griddata(pts, horizon["z"].to_numpy(), (gx, gy), method="linear")
    gap = ~np.isfinite(z)
    if gap.any():
        z[gap] = griddata(pts, horizon["z"].to_numpy(), (gx[gap], gy[gap]), method="nearest")
    return z
