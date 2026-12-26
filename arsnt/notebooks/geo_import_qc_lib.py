"""Helpers for the QC notebook of an imported geo grid (geo_import_qc.ipynb, #151).

The grid came from other software, so there are no tops or logs to check it against: the checks are about whether
the grid is a sound simulation grid and fits the study. Read only: the version's grid and arrays are read from their
registered files (sha256 checked), its tables from the database. Every check returns a finding {area, check, status,
detail}, and a check that finds cells, layers or wells at fault records them under "affects" (#497).

    grid        orientation (k down, handedness), active cells, collapsed and inverted cells, cell sizes, depths
    properties  porosity, permeability and NTG ranges, zero porosity in active cells, kv/kh
    faults      segments inside the grid, MULTFLT on known faults
    wells       the study's well paths placed in the grid: wells that miss it point at a coordinate system mismatch
    volumes     bulk and pore volume, per layer
"""
from __future__ import annotations

import html
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from ..core.files import sha256_of
from ..geo.cells import CornerGrid
from ..validators._util import read_array
from .qc_lib import LAYOUT, cells_affected, finding, show_findings, show_list, write_summary  # noqa: F401  (used by the notebook)
from .qc_lib import evidence_of, limit, observed_range, observed_value

M = "geo_import_qc_lib"           # #529: where the limits below are set

PORO_HIGH = 0.40           # porosity above this is unusual for reservoir rock
PERM_HIGH = 20000.0        # mD
THIN_M = 0.01              # an active cell thinner than this (m, or the grid's unit) is collapsed
WELL_STEP = 5.0            # well paths sampled every 5 (m or ft) of MD to place them in the grid


def _ro(db_path):
    con = sqlite3.connect(f"file:{Path(db_path).expanduser()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def load(payload_path: str | Path, db_path: str | Path | None = None, version_id: int | None = None) -> dict:
    """The payload plus the version as stored: header, the grid (a CornerGrid), arrays [k, j, i], faults, wells."""
    payload_path = Path(payload_path)
    data = json.loads(payload_path.read_text())
    db_path = db_path or data.get("db_path")
    version_id = int(version_id or data.get("version_id"))
    con = _ro(db_path)
    try:
        h = dict(con.execute("SELECT * FROM geo_model_versions WHERE id = ?", (version_id,)).fetchone())
        nx, ny, nz = h["nx"], h["ny"], h["nz"]
        faults = [dict(r) for r in con.execute("SELECT * FROM faults WHERE version_id = ? ORDER BY id", (version_id,))]
        mult = [dict(r) for r in con.execute("SELECT * FROM fault_multipliers WHERE version_id = ?", (version_id,))]
        files, arrays = [], {}
        for p in con.execute("SELECT g.keyword, g.const_value, f.path, f.sha256 FROM geo_properties g "
                             "LEFT JOIN files f ON f.id = g.file_id WHERE g.version_id = ? ORDER BY g.keyword",
                             (version_id,)):
            if p["path"] is None:
                arrays[p["keyword"]] = np.full((nz, ny, nx), float(p["const_value"]))
                continue
            same = Path(p["path"]).is_file() and sha256_of(p["path"]) == p["sha256"]
            files.append({"keyword": p["keyword"], "path": p["path"], "same": same})
            if same:
                v = np.asarray(read_array(p["path"]), dtype=float)
                if v.size == nx * ny * nz:
                    arrays[p["keyword"]] = v.reshape((nz, ny, nx))
        g = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (h["grid_file_id"],)).fetchone()
        gsame = Path(g["path"]).is_file() and sha256_of(g["path"]) == g["sha256"]
        files.insert(0, {"keyword": "GRID (COORD/ZCORN)", "path": g["path"], "same": gsame})
        imp = data.get("import") or {}
        for kw, fid in (imp.get("regions") or {}).items():
            r = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (fid,)).fetchone()
            if r:
                same = Path(r["path"]).is_file() and sha256_of(r["path"]) == r["sha256"]
                files.append({"keyword": f"{kw} (for the res model)", "path": r["path"], "same": same})
                if same:
                    v = np.asarray(read_array(r["path"]), dtype=float)
                    if v.size == nx * ny * nz:
                        arrays[kw] = v.reshape((nz, ny, nx))
    finally:
        con.close()
    data.update(header=h, nx=nx, ny=ny, nz=nz, faults=faults, multipliers=mult, arrays=arrays, files=files,
                tables_from_db=True, grid=CornerGrid.from_grdecl(g["path"]) if gsame else None)
    wf = data.get("wells_file")
    data["well_paths"] = pd.read_csv(payload_path.parent / wf) if wf and (payload_path.parent / wf).is_file() else \
        pd.DataFrame(columns=["well_name", "md", "x", "y", "tvd"])
    data["wells"] = place_wells(data)
    return data


def header(data: dict):
    from IPython.display import HTML
    imp = data.get("import") or {}
    act = int(data["grid"].actnum.sum()) if data["grid"] is not None else 0
    return HTML(f"<h1>Geo model QC: {html.escape(data['model_name'])} version {data['version']} (imported grid)</h1>"
                f"<p>Imported {data.get('created_at', '')} from "
                f"{html.escape(', '.join(Path(p).name for p in imp.get('files', [])))} ({imp.get('format', '').upper()})"
                f" &middot; grid {data['nx']} x {data['ny']} x {data['nz']}, {act:,} active cells &middot; "
                f"{data.get('unit_system', '')} &middot; arrays read from their registered files, tables from the "
                f"database</p>")


def unit(data: dict) -> str:
    return "ft" if data.get("unit_system") == "FIELD" else "m"


# ---------------------------------------------------------------- geometry
def cell_geometry(data: dict) -> dict:
    """Per cell [k, j, i]: top, bottom, thickness, centre x, y, lateral sizes, bulk volume."""
    if "_geom" in data:
        return data["_geom"]
    g = data["grid"]
    c = g.corners()                                            # [k, j, i, kp, jp, ip, xyz]
    top, bot = c[:, :, :, 0, :, :, 2].mean(axis=(3, 4)), c[:, :, :, 1, :, :, 2].mean(axis=(3, 4))
    mid = c.mean(axis=(3, 4, 5))
    dx = np.linalg.norm((c[:, :, :, :, :, 1, :2] - c[:, :, :, :, :, 0, :2]).mean(axis=(3, 4)), axis=-1)
    dy = np.linalg.norm((c[:, :, :, :, 1, :, :2] - c[:, :, :, :, 0, :, :2]).mean(axis=(3, 4)), axis=-1)
    # handedness: the i and j directions of the top face, seen from above
    e1 = (c[0, :, :, 0, :, 1, :2] - c[0, :, :, 0, :, 0, :2]).mean(axis=(0, 1, 2))
    e2 = (c[0, :, :, 0, 1, :, :2] - c[0, :, :, 0, 0, :, :2]).mean(axis=(0, 1, 2))
    data["_geom"] = {"top": top, "bottom": bot, "thickness": bot - top, "x": mid[..., 0], "y": mid[..., 1],
                     "depth": mid[..., 2], "dx": dx, "dy": dy, "bulk": g.volumes(),
                     "cross": float(e1[0] * e2[1] - e1[1] * e2[0])}
    return data["_geom"]


def grid_checks(data: dict) -> list[dict]:
    area, out = "grid", []
    g = data["grid"]
    if g is None:
        return [finding(area, "Grid file readable", "fail", "the grid file changed since it was registered")]
    m = cell_geometry(data)
    act = g.actnum.astype(bool)
    n = act.sum()
    out.append(finding(area, "Active cells", "pass" if n else "fail",
                       f"{n:,} of {act.size:,} ({100 * n / act.size:.0f} %)",
                       observed=observed_value(n, "active cells"), limits=[limit("fail", "at or below", 0)],
                       evidence=evidence_of(f"{M}.grid_checks", "a grid with no active cell fails")))
    inv_cells = act & (m["thickness"] < -1e-6)
    inv = int(inv_cells.sum())
    out.append(finding(area, "Layers increase with depth (k down)", "fail" if inv else "pass",
                       f"{inv:,} active cells have their bottom above their top" if inv else
                       "every active cell's bottom is below its top",
                       {"cells": cells_affected(inv_cells)} if inv else None,
                       observed=observed_value(inv, "active cells with their bottom above their top (by more than "
                                                    "1e-6)"), limits=[limit("fail", "above", 0)],
                       evidence=evidence_of(f"{M}.grid_checks", "an active cell whose bottom is above its top fails")))
    thin_cells = act & (np.abs(m["thickness"]) < THIN_M)
    thin = int(thin_cells.sum())
    out.append(finding(area, "No collapsed active cells", "warn" if thin else "pass",
                       f"{thin:,} active cells thinner than {THIN_M} {unit(data)} (OPM may pinch them out)" if thin
                       else f"thinnest active cell {np.abs(m['thickness'][act]).min():.2f} {unit(data)}"
                       if n else "no active cells", {"cells": cells_affected(thin_cells)} if thin else None,
                       observed=observed_value(np.abs(m["thickness"][act]).min(), "thinnest active cell", unit(data))
                       if n else None, limits=[limit("warn", "below", THIN_M, unit(data))] if n else None,
                       evidence=evidence_of(f"{M}.THIN_M", "an active cell thinner than this (m, or the grid's unit) "
                                                           "is collapsed") if n else None))
    out.append(finding(area, "Grid orientation", "pass",
                       ("right-handed" if m["cross"] > 0 else "left-handed") + " i, j seen from above (OPM handles "
                       "both); i runs " + _bearing(g) + ", k down"))
    if n:
        out.append(finding(area, "Depth range", "pass" if m["top"][act].min() >= 0 else "warn",
                           f"{m['top'][act].min():,.1f} to {m['bottom'][act].max():,.1f} {unit(data)} "
                           f"(active cells)",
                           observed=observed_value(m["top"][act].min(), "shallowest top of an active cell", unit(data)),
                           limits=[limit("warn", "below", 0, unit(data))],
                           evidence=evidence_of(f"{M}.grid_checks", "an active cell above depth 0 warns")))
        out.append(finding(area, "Cell sizes", "pass",
                           f"dx {np.median(m['dx'][act]):,.0f}, dy {np.median(m['dy'][act]):,.0f}, thickness "
                           f"{np.median(m['thickness'][act]):,.2f} {unit(data)} (medians of active cells)"))
    return out


def _bearing(g: CornerGrid) -> str:
    p = g.pillars[:, :, 0, :2]
    d = (p[:, -1] - p[:, 0]).mean(axis=0)
    az = (np.degrees(np.arctan2(d[0], d[1])) + 360) % 360
    return f"at {az:.0f} deg from grid north"


def property_checks(data: dict) -> list[dict]:
    area, out = "properties", []
    arr, g = data["arrays"], data["grid"]
    act = g.actnum.astype(bool) if g is not None else np.ones((data["nz"], data["ny"], data["nx"]), dtype=bool)
    if "PORO" in arr:
        p = arr["PORO"][act]
        high_cells, zero_cells = act & (arr["PORO"] > PORO_HIGH), act & (arr["PORO"] <= 0)
        high, zero = int(high_cells.sum()), int(zero_cells.sum())
        out.append(finding(area, f"Porosity within 0-{PORO_HIGH:g}", "warn" if high else "pass",
                           f"{high:,} active cells above {PORO_HIGH:g} (max {p.max():.3f})" if high else
                           f"{p.min():.3f} to {p.max():.3f}, mean {p.mean():.3f}",
                           {"cells": cells_affected(high_cells)} if high else None,
                           observed=observed_value(p.max(), "largest PORO of an active cell"),
                           limits=[limit("warn", "above", PORO_HIGH)],
                           evidence=evidence_of(f"{M}.PORO_HIGH", "porosity above this is unusual for reservoir rock")))
        out.append(finding(area, "Active cells have porosity", "warn" if zero else "pass",
                           f"{zero:,} active cells with porosity 0 (OPM makes them inactive)" if zero else
                           "every active cell has porosity above 0", {"cells": cells_affected(zero_cells)} if zero else None,
                           observed=observed_value(p.min(), "smallest PORO of an active cell"),
                           limits=[limit("warn", "at or below", 0)],
                           evidence=evidence_of(f"{M}.property_checks",
                                                "an active cell with porosity 0 is made inactive by OPM")))
    if "PERMX" in arr:
        k = arr["PERMX"][act]
        high_cells = act & (arr["PERMX"] > PERM_HIGH)
        high = int(high_cells.sum())
        out.append(finding(area, f"Permeability up to {PERM_HIGH:,.0f} mD", "warn" if high else "pass",
                           f"{high:,} active cells above {PERM_HIGH:,.0f} mD (max {k.max():,.0f})" if high else
                           f"PERMX {k.min():.3g} to {k.max():,.0f} mD, geometric mean "
                           f"{np.exp(np.log(np.maximum(k, 1e-6)).mean()):.1f} mD",
                           {"cells": cells_affected(high_cells)} if high else None,
                           observed=observed_value(k.max(), "largest PERMX of an active cell", "mD"),
                           limits=[limit("warn", "above", PERM_HIGH, "mD")],
                           evidence=evidence_of(f"{M}.PERM_HIGH", "permeability above this (mD) is flagged")))
        if "PERMZ" in arr:
            r = arr["PERMZ"][act] / np.maximum(arr["PERMX"][act], 1e-12)
            big_cells = act & (arr["PERMZ"] / np.maximum(arr["PERMX"], 1e-12) > 1.0 + 1e-9)
            big = int(big_cells.sum())
            out.append(finding(area, "kv/kh at most 1", "warn" if big else "pass",
                               f"{big:,} active cells with PERMZ above PERMX" if big else
                               f"median kv/kh {np.median(r):.3g}", {"cells": cells_affected(big_cells)} if big else None,
                               observed=observed_value(r.max(), "largest PERMZ / PERMX of an active cell"),
                               limits=[limit("warn", "above", 1.0)],
                               evidence=evidence_of(f"{M}.property_checks", "PERMZ above PERMX (by more than 1e-9 "
                                                                            "relative) warns")))
    if "NTG" in arr:
        t = arr["NTG"][act]
        ok = t.min() >= 0 and t.max() <= 1
        out.append(finding(area, "Net to gross within 0-1", "pass" if ok else "fail",
                           f"{t.min():.3f} to {t.max():.3f}, mean {t.mean():.3f}",
                           None if ok else {"cells": cells_affected(act & ((arr["NTG"] < 0) | (arr["NTG"] > 1)))},
                           observed=observed_range(t.min(), t.max(), "NTG of the active cells"),
                           limits=[limit("fail", "below", 0), limit("fail", "above", 1)],
                           evidence=evidence_of(f"{M}.property_checks", "net to gross is a fraction, 0 to 1")))
    else:
        out.append(finding(area, "Net to gross", "n/a", "no NTG: OPM takes 1 everywhere"))
    return out


def fault_checks(data: dict) -> list[dict]:
    area, out = "faults", []
    f = pd.DataFrame(data["faults"])
    if f.empty:
        return [finding(area, "Faults", "n/a", "no FAULTS with the grid (its throws are in ZCORN; OPM connects "
                                                "across them by the geometry)")]
    nx, ny, nz = data["nx"], data["ny"], data["nz"]
    bad = f[(f.i1 < 1) | (f.j1 < 1) | (f.k1 < 1) | (f.i2 > nx) | (f.j2 > ny) | (f.k2 > nz)]
    out.append(finding(area, "Fault segments inside the grid", "fail" if len(bad) else "pass",
                       f"{len(bad)} segments outside: {sorted(set(bad.fault_name))[:10]}" if len(bad) else
                       f"{f.fault_name.nunique()} faults, {len(f)} segments",
                       observed=observed_value(len(bad), "fault segments outside the grid"),
                       limits=[limit("fail", "above", 0)],
                       evidence=evidence_of(f"{M}.fault_checks", "a FAULTS segment outside the grid's I, J, K fails")))
    names = set(f.fault_name)
    unknown = sorted({m["fault_name"] for m in data["multipliers"]} - names)
    out.append(finding(area, "MULTFLT on known faults", "fail" if unknown else "pass",
                       f"MULTFLT for faults not in FAULTS: {unknown}" if unknown else
                       f"{len(data['multipliers'])} multipliers" if data["multipliers"] else "no MULTFLT (all 1)",
                       observed=observed_value(len(unknown), "MULTFLT faults not in FAULTS"),
                       limits=[limit("fail", "above", 0)],
                       evidence=evidence_of(f"{M}.fault_checks", "a MULTFLT for a fault FAULTS doesn't name fails")))
    return out


# ---------------------------------------------------------------- wells
def place_wells(data: dict) -> pd.DataFrame:
    """The study's well paths sampled every WELL_STEP of MD and placed in the grid: one row per well and cell
    (i, j, k 1-based) it passes through; a well that misses the grid has one row with i = 0."""
    cols = ["well_name", "i", "j", "k", "md_top", "md_base", "tvd_top", "tvd_base", "active"]
    wp, g = data["well_paths"], data["grid"]
    if wp.empty or g is None:
        return pd.DataFrame(columns=cols)
    rows = []
    for name, pts in wp.groupby("well_name"):
        pts = pts.sort_values("md")
        md = np.arange(pts["md"].min(), pts["md"].max() + WELL_STEP / 2, WELL_STEP)
        x, y, z = (np.interp(md, pts["md"], pts[c]) for c in ("x", "y", "tvd"))
        hits = {}
        for s in range(len(md)):
            c = g.locate(x[s], y[s], z[s], active_only=False)
            if c:
                h = hits.setdefault(c, [md[s], md[s], z[s], z[s]])
                h[1], h[3] = md[s], z[s]
        if not hits:
            rows.append({"well_name": name, "i": 0, "j": 0, "k": 0, "md_top": np.nan, "md_base": np.nan,
                         "tvd_top": float(z.min()), "tvd_base": float(z.max()), "active": False})
        for (i, j, k), (m0, m1, z0, z1) in hits.items():
            rows.append({"well_name": name, "i": i, "j": j, "k": k, "md_top": m0, "md_base": m1, "tvd_top": z0,
                         "tvd_base": z1, "active": bool(g.actnum[k - 1, j - 1, i - 1])})
    return pd.DataFrame(rows, columns=cols)


def well_checks(data: dict) -> list[dict]:
    area, w = "wells", data["wells"]
    if data["well_paths"].empty:
        return [finding(area, "Wells against the grid", "n/a", "no well paths loaded (in a study, the data manager's "
                                                                 "surveys are placed in the grid)")]
    names = sorted(data["well_paths"]["well_name"].astype(str).unique())
    missed = sorted(w[w.i == 0].well_name.astype(str))
    inactive = sorted(set(w[(w.i > 0)].well_name.astype(str)) - set(w[(w.i > 0) & w.active].well_name.astype(str)))
    out = [finding(area, "Well paths pass through the grid", "warn" if missed else "pass",
                   f"{len(missed)} of {len(names)} wells miss the grid ({', '.join(missed[:10])}): a different "
                   f"coordinate system or datum?" if missed else f"all {len(names)} wells pass through it",
                   {"wells": missed}, observed=observed_value(len(missed), "wells that miss the grid"),
                   limits=[limit("warn", "above", 0)],
                   evidence=evidence_of(f"{M}.well_checks", "a well path that passes through no cell warns"))]
    if inactive:
        out.append(finding(area, "Well paths reach active cells", "warn",
                           f"only inactive cells along {', '.join(inactive[:10])}", {"wells": inactive},
                           observed=observed_value(len(inactive), "wells through inactive cells only"),
                           limits=[limit("warn", "above", 0)],
                           evidence=evidence_of(f"{M}.well_checks", "a well path through inactive cells only warns")))
    return out


# ---------------------------------------------------------------- volumes
def volumes(data: dict) -> pd.DataFrame:
    """Bulk and pore volume of the active cells per layer (pore volume = bulk x NTG x PORO), from the geo volume
    computation the review shares (arsnt.geo.volumes, #504)."""
    from ..geo import volumes as VOL
    m, arr, g = cell_geometry(data), data["arrays"], data["grid"]
    act = g.actnum.astype(bool)
    pv = VOL.cell_volumes(m["bulk"], arr.get("PORO", 0.0), arr.get("NTG"))["pore"]
    rows = [{"layer": k + 1, "active_cells": int(act[k].sum()), "bulk": float(m["bulk"][k][act[k]].sum()),
             "pore_volume": float(pv[k][act[k]].sum()),
             "mean_phi": float(arr["PORO"][k][act[k]].mean()) if "PORO" in arr and act[k].any() else np.nan}
            for k in range(data["nz"])]
    return pd.DataFrame(rows)


def volume_checks(data: dict) -> list[dict]:
    v = volumes(data)
    u = unit(data)
    empty = list(v[v.active_cells == 0].layer)
    out = [finding("volumes", "Pore volume", "pass" if v.pore_volume.sum() > 0 else "fail",
                   f"{v.pore_volume.sum() / 1e6:,.2f} million r{u}3 in {v.active_cells.sum():,} active cells "
                   f"(bulk {v.bulk.sum() / 1e6:,.1f} million {u}3)",
                   observed=observed_value(v.pore_volume.sum(), "pore volume of the active cells", f"r{u}3"),
                   limits=[limit("fail", "at or below", 0, f"r{u}3")],
                   evidence=evidence_of(f"{M}.volume_checks", "a grid with no pore volume fails"))]
    if empty:
        out.append(finding("volumes", "Every layer has active cells", "warn",
                           f"layers without active cells: {empty[:20]}", {"layers": [int(k) for k in empty]},
                           observed=observed_value(len(empty), "layers without active cells"),
                           limits=[limit("warn", "above", 0)],
                           evidence=evidence_of(f"{M}.volume_checks", "a layer with no active cell warns")))
    return out


def file_checks(data: dict) -> list[dict]:
    changed = [f["keyword"] for f in data["files"] if not f["same"]]
    return [finding("files", "Grid and arrays are the registered files", "fail" if changed else "pass",
                    f"changed or missing since registration: {changed}" if changed else
                    f"{len(data['files'])} files, sha256 as registered",
                    observed=observed_value(len(changed), "files changed or missing since registration"),
                    limits=[limit("fail", "above", 0)],
                    evidence=evidence_of(f"{M}.file_checks", "a file whose sha256 differs from the registered one, "
                                                             "or that is missing, fails"))]


def run_all_checks(data: dict) -> list[dict]:
    out = file_checks(data)
    for fn in (grid_checks, property_checks, fault_checks, well_checks, volume_checks):
        try:
            out += fn(data)
        except Exception as e:  # noqa: BLE001  a check that can't run is a finding, not a crash
            out.append(finding(fn.__name__.replace("_checks", ""), "check could run", "warn", f"{type(e).__name__}: {e}"))
    return out


# ---------------------------------------------------------------- plots
def fig_layer_maps(data: dict, kw: str, log: bool = False):
    """The property on the top, middle and bottom layers, at the cells' x, y (inactive cells blank)."""
    m, a, g = cell_geometry(data), data["arrays"][kw], data["grid"]
    nz = data["nz"]
    ks = sorted({0, nz // 2, nz - 1})
    fig = make_subplots(rows=1, cols=len(ks), subplot_titles=[f"Layer {k + 1}" for k in ks])
    for c, k in enumerate(ks, start=1):
        act = g.actnum[k].astype(bool)
        v = a[k][act]
        fig.add_trace(go.Scattergl(x=m["x"][k][act], y=m["y"][k][act], mode="markers",
                                   marker=dict(size=4, color=np.log10(np.maximum(v, 1e-3)) if log else v,
                                               colorscale="Viridis", showscale=c == len(ks)),
                                   showlegend=False), 1, c)
        fig.update_yaxes(scaleanchor=f"x{c if c > 1 else ''}", row=1, col=c)
    fig.update_layout(title=f"{kw}{' (log10)' if log else ''} by layer", **{**LAYOUT, "height": 420})
    return fig


def fig_top_depth(data: dict):
    """Depth of the top of the grid's first active cell in each column, with the wells."""
    m, g = cell_geometry(data), data["grid"]
    act = g.actnum.astype(bool)
    first = np.where(act.any(axis=0), act.argmax(axis=0), -1)
    j, i = np.nonzero(first >= 0)
    k = first[j, i]
    fig = go.Figure(go.Scattergl(x=m["x"][k, j, i], y=m["y"][k, j, i], mode="markers", name="top of the grid",
                                 marker=dict(size=4, color=m["top"][k, j, i], colorscale="Viridis_r", showscale=True,
                                             colorbar=dict(title=f"depth ({unit(data)})"))))
    wp = data["well_paths"]
    for name, pts in wp.groupby("well_name"):
        fig.add_trace(go.Scatter(x=pts["x"], y=pts["y"], mode="lines", name=str(name), line=dict(width=2)))
    fig.update_yaxes(scaleanchor="x")
    fig.update_layout(title="Top of the grid and the well paths (map view)", **{**LAYOUT, "height": 520})
    return fig


def fig_distributions(data: dict):
    arr, g = data["arrays"], data["grid"]
    act = g.actnum.astype(bool)
    kws = [k for k in ("PORO", "PERMX", "NTG") if k in arr]
    fig = make_subplots(rows=1, cols=len(kws), subplot_titles=[k + (" (log10 mD)" if k == "PERMX" else "")
                                                                for k in kws])
    for c, k in enumerate(kws, start=1):
        v = arr[k][act]
        v = np.log10(np.maximum(v, 1e-3)) if k == "PERMX" else v
        if not v.size:
            continue
        # binned here, not by the browser: a grid of millions of cells would put every value in the report
        counts, edges = np.histogram(v, bins=60)
        fig.add_trace(go.Bar(x=(edges[:-1] + edges[1:]) / 2, y=counts, width=np.diff(edges), showlegend=False,
                             hovertemplate="%{x:.3g}: %{y:,} cells<extra></extra>"), 1, c)
    fig.update_layout(title="Distributions (active cells)", **LAYOUT)
    return fig
