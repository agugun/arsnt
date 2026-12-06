"""OpenWorks interpretation exports, as Equinor gives Volve's (#191): horizons, fault sticks and fault polygons.

Horizon (`Horizons/.../Hugin_Fm_Top+...+DEPTH.dat`): a `#` header (the export's CRS, as "Source cartographic system
name: ST_ED50_UTM31N_P23031_T1133"), then the survey, the horizon's name, the interpreter, the domain (DEPTH or TIME),
a remark line, and inline, crossline, x, y, z per point, comma-delimited. One export can hold several horizons, one
after the other (#202).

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


def read_horizons(path: Path) -> list[pd.DataFrame]:
    """Every horizon in the export, in order: one export can hold several, each its own survey, name, interpreter,
    domain and remark lines then its points (Volve's Seabed+VelBuild file: the Seabed in depth, then Hod in time,
    #202). x, y, z per point; attrs: name, domain (DEPTH or TIME), survey, crs."""
    with open(path, encoding="latin-1", errors="replace") as f:
        lines = f.read().splitlines()
    crs = _crs([x for x in lines if x.startswith("#")])
    sections, info, pts = [], [], []

    def close():
        if pts:
            sections.append((info, pts))

    for x in lines:
        if x.startswith("#"):
            continue
        if x.count(",") >= 4:
            pts.append(x)
        else:
            if pts:                       # a header line after points: the next horizon starts
                close()
                info, pts = [], []
            if x.strip():
                info.append(x.strip())
    close()
    out = []
    for i, (info, body) in enumerate(sections):
        h = pd.DataFrame(np.loadtxt(body, delimiter=",", usecols=(2, 3, 4), ndmin=2), columns=["x", "y", "z"])
        info = [x for x in info if x != ","]
        domain = next((x for x in info if x.upper() in ("DEPTH", "TIME")), None)
        h.attrs.update({"survey": info[0] if info else None,
                        "name": info[1] if len(info) > 1 else (Path(path).stem if i == 0 else f"{Path(path).stem} {i + 1}"),
                        "domain": domain.upper() if domain else None, "crs": crs})
        out.append(h)
    if not out:
        raise ValueError("no horizon points (inline, crossline, x, y, z)")
    return out


def read_horizon(path: Path, name: str | None = None) -> pd.DataFrame:
    """The export's horizon called name, or its first."""
    hs = read_horizons(path)
    if name is None:
        return hs[0]
    for h in hs:
        if h.attrs["name"] == name:
            return h
    raise ValueError(f"{Path(path).name} has no horizon {name!r}: it holds {', '.join(h.attrs['name'] for h in hs)}")


def _summary(h: pd.DataFrame) -> dict:
    return {"name": h.attrs["name"], "domain": h.attrs["domain"], "points": len(h),
            "z": [float(h.z.min()), float(h.z.max())], "z_unit": "m" if h.attrs["domain"] == "DEPTH" else "ms"}


def horizon_inspect(path: Path) -> dict:
    """The first horizon as the file's meta; with more than one, 'horizons' lists each (#202)."""
    hs = read_horizons(path)
    h = hs[0]
    out = {**_summary(h), "survey": h.attrs["survey"], "crs": h.attrs["crs"],
           "x": [float(h.x.min()), float(h.x.max())], "y": [float(h.y.min()), float(h.y.max())]}
    out = {k: out[k] for k in ("name", "domain", "survey", "crs", "points", "x", "y", "z", "z_unit")}
    if len(hs) > 1:
        out["horizons"] = [_summary(x) for x in hs]
    return out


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
