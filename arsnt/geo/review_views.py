"""Geo review: view specs, anchors and what they point at (docs/design/geo-review.md, sections 1 and 2).

A **view spec** names a figure from a fixed registry and its arguments, e.g.
  {"fig": "layer_map", "version_id": 42, "kw": "PORO", "layer": 5}
The workbench draws it with the geo QC library (the same pictures as the QC notebook). A comment stores the
spec of the view it was made on, so the agent sees what the engineer saw. A spec is data, never code: only
registered figures with checked arguments can be named.

An **anchor** is what a comment is about, from a click on a view:
  {"well": "W2"}                      a well
  {"cell": [i, j, k], "kw": "PORO"}  a cell (1-based, as in the deck), with "well" if it is a well's column
  {"layer": 5} / {"zone": "Lower"}   a layer or a zone
  {"surface": "TopRes"}              a surface; with "well" for that well's top, "column": [i, j] for a place
  {"finding": "<area>: <check>"}     a QC finding
  {}                                 the model in general
It is stored in review_feedback.item as JSON {"anchor": ..., "view": ...}. An older free-text item reads as
{"text": item}.

Everything here reads the version as stored (geo_qc_lib.load): it never changes a model.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ..core import models
from ..core.review import label, make_item, parse_item  # noqa: F401  (re-exported)
from ..core.errors import INVALID_INPUT, NOT_FOUND, ToolError
from ..notebooks import geo_qc_lib as gq
from . import distributions as D
from . import volumes as VOL
from . import grid_quality as GQ
from . import profiles as PR
from . import tables as TB
from . import revisions as RV
from . import array_cache as AC
from . import sections as SEC
from ..notebooks import runner

FIGS = ("surfaces", "layer_map", "section", "well", "at_wells", "distributions", "poroperm", "diff_map", "volumes",
        "grid_quality", "profile", "grid_summary", "cells", "revision_compare", "property_stats")
TABLE_VIEWS = ("grid_summary", "cells", "revision_compare", "property_stats")   # #516, #524, #526: tables, in stats
ANCHOR_KEYS = {"well", "cell", "kw", "layer", "zone", "surface", "column", "finding", "text"}


# ---------------------------------------------------------------- loading
def qc_folder(cfg, con, version_id: int) -> Path:
    h = models.header(con, "geo", version_id)
    return runner.qc_dir(cfg.file_store, h["model_name"], h["version"], kind="geo", version_id=h["id"])


def load_version(cfg, con, version_id: int) -> dict:
    """A geo version as the QC notebook reads it, plus its QC findings. A version without a QC payload (from a deck,
    or an imported one) is read from the database alone: its arrays on cell-index axes, without tops, logs or depths."""
    folder = qc_folder(cfg, con, version_id)
    payload = folder / "payload.json"
    h = models.header(con, "geo", version_id)
    if (h.get("spec_json") or {}).get("grid_import"):
        # an imported grid (#151): no tops, logs or zones, so the views are on cell indices; its own QC findings
        data = load_db_only(con, version_id, AC.folder(cfg.file_store))
        _load_regions(con, data, h["spec_json"]["grid_import"].get("regions") or {})
        s = folder / "qc_summary.json"
        data["findings"] = json.loads(s.read_text()).get("findings", []) if s.is_file() else []
    elif not payload.is_file():
        data = load_db_only(con, version_id, AC.folder(cfg.file_store))
    else:
        data = gq.load(payload, cfg.database, version_id)
        s = folder / "qc_summary.json"
        data["findings"] = json.loads(s.read_text()).get("findings", []) if s.is_file() else []
        data["keywords"] = sorted(k for k, a in data["arrays"].items() if np.ndim(a) == 3)
    data["sources"] = TB.sources(con, version_id, data)          # #516: where each keyword comes from
    return data


def _load_regions(con, data: dict, file_ids: dict) -> None:
    """An imported grid's region arrays (#504), kept for the res model in their own registered files: read where the
    file is unchanged (sha256), as the import QC reads them; a changed or unreadable file is left out."""
    from ..core.files import sha256_of
    from ..validators._util import read_array
    n = data["nx"] * data["ny"] * data["nz"]
    for kw, fid in sorted(file_ids.items()):
        r = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (fid,)).fetchone()
        if not r or not Path(r["path"]).is_file() or sha256_of(r["path"]) != r["sha256"]:
            continue
        try:
            v = np.asarray(read_array(r["path"]), dtype=float)
        except (ValueError, OSError):
            continue
        if v.size == n:
            data["arrays"][kw] = v.reshape((data["nz"], data["ny"], data["nx"]))
    data["keywords"] = sorted(k for k in data["arrays"] if k != "ACTNUM")


def load_db_only(con, version_id: int, cache=None) -> dict:
    """A geo version from the database only (no QC payload): header and cell arrays. No tops, logs, layer depths or
    areal grid, so the views are on cell indices (i, j, layer) and the well, surface and log views don't apply."""
    from pathlib import Path as _P

    import pandas as pd

    from ..core.files import sha256_of
    from . import array_cache
    h = models.header(con, "geo", version_id)
    nx, ny, nz = h["nx"], h["ny"], h["nz"]
    if not (nx and ny and nz):
        raise ToolError(NOT_FOUND, f"geo version {version_id} has no grid dimensions")
    arrays, files = {}, []
    for p in con.execute("SELECT g.keyword, g.const_value, f.path, f.sha256 FROM geo_properties g LEFT JOIN files f "
                         "ON f.id = g.file_id WHERE g.version_id = ? ORDER BY g.keyword", (version_id,)):
        if p["path"] is None:
            if p["const_value"] is not None:
                arrays[p["keyword"]] = np.full((nz, ny, nx), float(p["const_value"]))
            continue
        same = _P(p["path"]).is_file() and sha256_of(p["path"]) == p["sha256"]
        files.append({"keyword": p["keyword"], "path": p["path"], "same": same})
        if same:
            try:                                                  # #544: a derived binary copy, memory-mapped
                v = array_cache.cells(p["path"], p["sha256"], cache)
            except (ValueError, OSError):
                continue
            if v.size == nx * ny * nz:
                arrays[p["keyword"]] = v.reshape((nz, ny, nx))
    grid_path = None
    if h.get("grid_file_id"):                                     # the registered grid file, if unchanged
        g = con.execute("SELECT path, sha256 FROM files WHERE id = ?", (h["grid_file_id"],)).fetchone()
        if g and _P(g["path"]).is_file() and sha256_of(g["path"]) == g["sha256"]:
            grid_path = g["path"]
    if "ACTNUM" not in arrays and grid_path:                      # a corner-point grid's ACTNUM is in its grid file
        a = None
        if cache is not None:                                     # #544: from the grid's derived copy
            try:
                a = array_cache.grid(grid_path, g["sha256"], cache)._source_actnum
            except (ValueError, KeyError, IndexError, OSError):
                a = None                                          # not a grid Core reads: its ACTNUM as before
        if a is None:
            from .cells import expand, read_keywords
            kw = read_keywords(grid_path, {"ACTNUM"})
            a = expand(kw["ACTNUM"], int) if "ACTNUM" in kw else None
        if a is not None and a.size == nx * ny * nz:
            arrays["ACTNUM"] = a.reshape((nz, ny, nx)).astype(float)
    data = {"model_name": h["model_name"], "version": h["version"], "version_id": version_id, "header": h,
            "nx": nx, "ny": ny, "nz": nz, "arrays": arrays, "areal": None, "layer_depths": None,
            "spec": {"surfaces": [], "layers": []}, "contacts": [], "zones": [], "files": files, "findings": [],
            "tops": pd.DataFrame(columns=["well_name", "surface", "x", "y", "tvd"]),
            "logs": pd.DataFrame(columns=["well_name", "tvd", "phi", "perm", "vsh"]),
            "upscaled": pd.DataFrame(columns=["well_name", "layer", "phi", "perm", "ntg"]),
            "db_only": True, "keywords": sorted(k for k in arrays if k != "ACTNUM"),
            **({"_grid_path": grid_path, "_grid_sha256": g["sha256"]} if grid_path else {}),   # cell geometry for
            "_array_cache": cache}                                # volumes (#504), read when asked; its copy (#544)
    SEC.load_faults(con, data)                                    # #535: FAULTS and MULTFLT, as stored
    return data


def figs(data: dict) -> tuple[str, ...]:
    """The views this model can show: a model read from the database alone has no wells, tops or logs."""
    vol = ("volumes",) if volume_groups(data) else ()                             # #504: where Core has cell geometry
    grid = ("grid_quality", "profile") if geometry_keywords(data) else ()         # #506, #509: the same
    if not data.get("db_only"):
        return tuple(f for f in FIGS if f not in ("volumes", "grid_quality", "profile", *TABLE_VIEWS)) + vol + grid \
            + TABLE_VIEWS
    pp = ("poroperm",) if {"PORO", "PERMX"} <= set(data["keywords"]) else ()     # #500: on every grid with both
    return ("layer_map", "section", "distributions", *pp, "diff_map", *vol, *grid, *TABLE_VIEWS)


def layer_map_axes(data: dict) -> list[str]:
    """What a layer map can be drawn on (#540): "index" (as before: cell indices, or a built model's x, y) and, for a
    grid with a corner-point geometry, "map" (map x, y)."""
    return ["index", "map"] if SEC.map_available(data) else ["index"]


def geometry_keywords(data: dict) -> list[str]:
    """The geometry quantities a layer map can show (#506): none without a cell geometry. Kept apart from the
    property keywords, which comments, diffs and distributions use."""
    has = VOL.has_corner_grid(data) or GQ.geometry(data) is not None          # #544: as above
    return list(GQ.GEOMETRY_KEYWORDS) if has else []


def layer_values(data: dict, kw: str) -> np.ndarray:
    """A layer map's values: a property keyword's array, or a geometry quantity (#506)."""
    return data["arrays"][kw] if kw in data["arrays"] else GQ.layer_values(data, kw)


def region_keywords(data: dict) -> list[str]:
    """The version's region keywords (#504): drawn with one colour per region ID."""
    return D.color_by_available(data)


def volume_groups(data: dict) -> list[str]:
    """How the volumes view can group this version's cells (#504): none without a cell geometry."""
    if "_volume_groups" not in data:
        has = VOL.has_corner_grid(data) or VOL.cell_bulk(data) is not None     # #544: no geometry computed to list
        data["_volume_groups"] = [] if not has else \
            ["layer", *(["zone"] if zones(data) else []), *region_keywords(data)]
    return data["_volume_groups"]


def name(data: dict) -> str:
    return data.get("label") or f"v{data['version']}"


def centres(data: dict):
    """Cell centres in metres on a regular areal grid, else the cell indices 1..nx, 1..ny."""
    if data.get("areal"):
        return gq.cell_centres(data)
    return np.arange(1, data["nx"] + 1, dtype=float), np.arange(1, data["ny"] + 1, dtype=float)


def masked(data: dict, a: np.ndarray, k=None) -> np.ndarray:
    """Inactive cells (ACTNUM 0) blank in a picture."""
    act = data["arrays"].get("ACTNUM")
    if act is None:
        return a
    m = act if k is None else act[k]
    return np.where(m > 0, a, np.nan)


def zones(data: dict) -> list[dict]:
    """Zone name (its top surface), and its layers, 1-based inclusive."""
    out, k = [], 1
    for s, n in zip(data["spec"]["surfaces"][:-1], data["spec"]["layers"]):
        out.append({"zone": s, "first": k, "last": k + n - 1})
        k += n
    return out


def zone_of(data: dict, layer: int) -> str | None:
    return next((z["zone"] for z in zones(data) if z["first"] <= layer <= z["last"]), None)


# ---------------------------------------------------------------- the cell filter (#514)
PICTURE_VIEWS = ("layer_map", "section", "profile")        # #520: left-out cells drawn in a state of their own
FILTER_VIEWS = ("distributions", "poroperm", "volumes", "grid_quality", "cells", "property_stats",
                *PICTURE_VIEWS)                                       # #514, #516, #520, #526
LEFT_OUT_COLOUR = "rgba(150,150,150,0.55)"                  # #520 D2: neutral grey, never a value's colour
LEFT_OUT_HOVER = "left out by the cell filter"


def filter_views(data: dict) -> list[str]:
    return [f for f in figs(data) if f in FILTER_VIEWS]


def _id(v: float):
    return int(v) if float(v).is_integer() else float(v)


def region_ids(data: dict) -> dict:
    """Each region keyword's IDs over the version's active cells: what a filter can choose."""
    act = VOL.active({**data, VOL.FILTER_MASK: None})
    out = {}
    for kw in region_keywords(data):
        r = np.asarray(data["arrays"][kw], dtype=float)[act]
        out[kw] = [_id(v) for v in np.unique(r[np.isfinite(r)])]
    return out


def check_filter(f, data: dict, what: str = "view") -> dict:
    """A cell filter checked against a version, normalized: layers [first, last], zone, region {kw, ids}; {} for
    none. Anything the version doesn't have is refused."""
    if f is None:
        return {}
    if not isinstance(f, dict):
        raise ToolError(INVALID_INPUT, f"{what}: filter must be an object with layers, zone and/or region")
    extra = set(f) - {"layers", "zone", "region"}
    if extra:
        raise ToolError(INVALID_INPUT, f"{what}: filter has unknown field(s) {sorted(extra)}")
    out = {}
    if f.get("layers") is not None:
        ly = f["layers"]
        if not isinstance(ly, (list, tuple)) or len(ly) != 2:
            raise ToolError(INVALID_INPUT, f"{what}: filter layers must be [first, last] (1-based, inclusive)")
        a, b = _int(ly[0], "filter first layer", 1, data["nz"]), _int(ly[1], "filter last layer", 1, data["nz"])
        if a > b:
            raise ToolError(INVALID_INPUT, f"{what}: filter layers [{a}, {b}]: the first is below the last")
        out["layers"] = [a, b]
    if f.get("zone") is not None:
        names = [z["zone"] for z in zones(data)]
        if str(f["zone"]) not in names:
            raise ToolError(INVALID_INPUT, f"{what}: filter zone {f['zone']!r} is not in this version ({names})")
        out["zone"] = str(f["zone"])
    if f.get("region") is not None:
        r = f["region"]
        if not isinstance(r, dict) or set(r) != {"kw", "ids"}:
            raise ToolError(INVALID_INPUT, f"{what}: filter region must be {{'kw': <region keyword>, 'ids': [...]}}")
        have = region_ids(data)
        if r["kw"] not in have:
            raise ToolError(INVALID_INPUT, f"{what}: filter region keyword {r['kw']!r} is not in this version "
                                           f"({sorted(have)})")
        ids = r["ids"] if isinstance(r["ids"], (list, tuple)) else None
        try:
            vals = sorted({_id(float(v)) for v in ids}) if ids else None
        except (TypeError, ValueError):
            vals = None
        if not vals:
            raise ToolError(INVALID_INPUT, f"{what}: filter region ids must be a non-empty list of numbers")
        missing = [v for v in vals if v not in have[r["kw"]]]
        if missing:
            raise ToolError(INVALID_INPUT, f"{what}: {r['kw']} has no active cell with ID(s) {missing} in this "
                                           f"version ({have[r['kw']]})")
        out["region"] = {"kw": r["kw"], "ids": vals}
    return out


def filter_mask(f: dict, data: dict) -> np.ndarray:
    """The cells a checked filter keeps (fields combine with AND), active or not."""
    shape = (data["nz"], data["ny"], data["nx"])
    m = np.ones(shape, dtype=bool)
    k = np.broadcast_to(np.arange(1, data["nz"] + 1)[:, None, None], shape)
    if "layers" in f:
        m &= (k >= f["layers"][0]) & (k <= f["layers"][1])
    if "zone" in f:
        z = next(z for z in zones(data) if z["zone"] == f["zone"])
        m &= (k >= z["first"]) & (k <= z["last"])
    if "region" in f:
        m &= np.isin(np.asarray(data["arrays"][f["region"]["kw"]], dtype=float), f["region"]["ids"])
    return m


def filtered(spec: dict, data: dict | None) -> dict | None:
    """The version as a view with this spec's filter sees it: a shallow copy whose cells are the filter's (VOL.active
    and the statistics read the mask). Mask-free caches (cell volumes, geometry) are shared; data itself unchanged."""
    f = spec.get("filter")
    if not f or data is None:
        return data
    return {**data, VOL.FILTER_MASK: filter_mask(f, data)}


def filter_text(f: dict) -> str:
    parts = []
    if "layers" in f:
        a, b = f["layers"]
        parts.append(f"layer {a}" if a == b else f"layers {a}–{b}")
    if "zone" in f:
        parts.append(f"zone {f['zone']}")
    if "region" in f:
        parts.append(f"{f['region']['kw']} {', '.join(f'{v:g}' for v in f['region']['ids'])}")
    return ", ".join(parts)


def picture_cells(spec: dict, data: dict) -> np.ndarray | None:
    """The cells a picture view draws (#520): its layer, its section's row or column, its profile's column; None for
    a view over the whole version."""
    m = np.zeros((data["nz"], data["ny"], data["nx"]), dtype=bool)
    if spec["fig"] == "layer_map":
        m[spec["layer"] - 1] = True
    elif spec["fig"] == "section":
        i, j = _section_ij(data, spec)
        if spec["along"] == "x":
            m[:, j, :] = True
        else:
            m[:, :, i] = True
    elif spec["fig"] == "profile":
        i, j = spec["column"]
        m[:, j - 1, i - 1] = True
    else:
        return None
    return m


SCOPES = {"layer_map": "this layer", "section": "this section", "profile": "this column"}


def filter_summary(spec: dict, data: dict) -> dict:
    """What a filter left: active cells passing it out of the version's (a picture's: out of its own cells, #520),
    and what it doesn't apply to. data is the filtered version (filtered())."""
    f = spec["filter"]
    pic = picture_cells(spec, data)
    within = (lambda a: a) if pic is None else (lambda a: a & pic)
    kept = VOL.cells_kept(data) if pic is None else VOL.cells_kept(data)[pic]
    passing = int(within(VOL.active(data)).sum())
    total = int(within(VOL.active({**data, VOL.FILTER_MASK: None})).sum())
    scope = f" in {SCOPES[spec['fig']]}" if pic is not None else ""
    text = (f"{passing:,} of {total:,} active cells{scope} pass the filter ({filter_text(f)})" if passing
            else f"no active cell{scope} passes the filter ({filter_text(f)})")
    out = {"filter": f, "text": text, "active_cells": total, "active_cells_passing": passing,
           "cells_kept": int(kept.sum()), "cells_left_out": int((~kept).sum()), "empty": passing == 0}
    logs = not data.get("db_only") and (
        (spec["fig"] == "distributions" and spec["kw"] in D.SAMPLE_COLUMNS) or spec["fig"] == "poroperm")
    if logs:
        out["not_filtered"] = "the log samples (and upscaled values) drawn alongside: all of the version's"
    if spec["fig"] == "layer_map" and spec["kw"] == "ACTIVE":        # #520 D1: the activity itself
        out["not_filtered"] = "the active-cell map: every cell is drawn, active or not"
    elif spec["fig"] == "profile" and spec.get("well") and not data.get("db_only"):
        out["not_filtered"] = "the well's log samples (and upscaled values) drawn alongside: all of them"
    return out


def active_in(spec: dict, data: dict, base: dict | None, anchor: dict) -> dict | None:
    """On a diff map, which of the two versions has the clicked cell active (#524 D4); None elsewhere."""
    if spec["fig"] != "diff_map" or base is None or not isinstance(anchor, dict) or len(anchor.get("cell") or []) != 3:
        return None
    i, j, k = (int(c) - 1 for c in anchor["cell"])
    act, bact = RV.activity(data, base)
    return {"this": bool(act[k, j, i]), "base": bool(bact[k, j, i])}


def passes_filter(spec: dict, data: dict, anchor: dict) -> bool | None:
    """Whether an anchor's cell is one the view's cell filter keeps (#520 D3); None without a filter or a cell."""
    if not spec.get("filter") or not isinstance(anchor, dict) or len(anchor.get("cell") or []) != 3:
        return None
    i, j, k = (int(c) - 1 for c in anchor["cell"])
    return bool(filter_mask(spec["filter"], data)[k, j, i])


def _left_out(data: dict, sl) -> np.ndarray:
    """The active cells of a picture's slice that the filter leaves out (#520)."""
    act = VOL.active({**data, VOL.FILTER_MASK: None})
    return (act & ~VOL.cells_kept(data))[sl]


def _left_out_trace(x, y, out: np.ndarray, role_hover: str):
    import plotly.graph_objects as go
    return go.Heatmap(x=x, y=y, z=np.where(out, 1.0, np.nan), colorscale=[[0, LEFT_OUT_COLOUR], [1, LEFT_OUT_COLOUR]],
                      showscale=False, zmin=0, zmax=1, name="left out by the filter", meta={"role": "filtered_out"},
                      hovertemplate=f"{role_hover}<br>{LEFT_OUT_HOVER}<extra></extra>")


def _keep_range(tr, full) -> None:
    """The colour range over every active cell of the picture, not only those the filter keeps (#520 D2)."""
    f = np.asarray(full, dtype=float)
    f = f[np.isfinite(f)]
    if f.size:
        tr.update(zmin=float(f.min()), zmax=float(f.max()), zauto=False)


def meta(data: dict) -> dict:
    """What the workbench needs to offer choices: wells, surfaces, keywords, layers, zones, findings."""
    wc = gq.well_cells(data)
    return {"model_name": data["model_name"], "version": data["version"], "version_id": data["version_id"],
            "preview_id": data.get("preview_id"), "label": name(data), "db_only": bool(data.get("db_only")),
            "views": list(figs(data)), "status": data["header"]["status"], "grid": [data["nx"], data["ny"], data["nz"]], "areal": data["areal"],
            "wells": [str(w) for w in wc["well_name"]], "surfaces": list(data["spec"]["surfaces"]),
            "keywords": data["keywords"], "zones": zones(data), "findings": data["findings"],
            "distributions": {"weights": D.weights_available(data), "color_by": D.color_by_available(data),
                              "log_keywords": [k for k in D.LOG_KEYWORDS if k in data["keywords"]]},
            "regions": region_keywords(data),
            "volumes": {"by": volume_groups(data), "units": VOL.units(data), "convention": VOL.CONVENTION},
            "geometry_keywords": geometry_keywords(data),
            "layer_map_axes": layer_map_axes(data),
            "grid_quality": {"metrics": list(GQ.METRICS) if geometry_keywords(data) else [],
                             "units": GQ.units(data) if geometry_keywords(data) else None,
                             "labels": GQ.LABELS},
            "filter": {"views": filter_views(data), "layers": data["nz"],
                       "zones": [z["zone"] for z in zones(data)], "region_ids": region_ids(data)},
            "assumptions": data.get("assumptions", [])}


# ---------------------------------------------------------------- view specs
def _int(v, name, lo, hi):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ToolError(INVALID_INPUT, f"view: {name} must be an integer") from None
    if not lo <= n <= hi:
        raise ToolError(INVALID_INPUT, f"view: {name} {n} is outside {lo}..{hi}")
    return n


def _same_units(data: dict, base: dict, fig: str) -> None:
    """Two versions compared value for value must share a unit system (#524), as the volumes view requires."""
    us = [str((d.get("header") or {}).get("unit_system") or "").upper() for d in (data, base)]
    if us[0] != us[1]:
        raise ToolError(INVALID_INPUT, f"view {fig}: the versions' unit systems differ ({us[0] or 'not recorded'} "
                                       f"and {us[1] or 'not recorded'})")


def check_spec(spec: dict, data: dict, base: dict | None = None) -> dict:
    """The spec with its arguments checked against the model and the defaults filled in. diff_map (this version
    minus base_version_id, by layer or by zone mean) needs base: that version's data."""
    if not isinstance(spec, dict) or spec.get("fig") not in figs(data):
        raise ToolError(INVALID_INPUT, f"view: 'fig' must be one of {figs(data)} for this model")
    pid = data.get("preview_id")
    fig, out = spec["fig"], {"fig": spec["fig"], **({"preview_id": pid} if pid else {"version_id": data["version_id"]})}
    if pid and spec.get("preview_id") is not None and int(spec["preview_id"]) != pid:
        raise ToolError(INVALID_INPUT, f"view is of preview {spec['preview_id']}, not {pid}")
    if not pid and "version_id" in spec and int(spec["version_id"]) != data["version_id"]:
        raise ToolError(INVALID_INPUT, f"view is of version {spec['version_id']}, not {data['version_id']}")
    known = {"fig", "version_id", "preview_id"} | {"surfaces": set(), "layer_map": {"kw", "layer", "log", "axes"},
                                     "section": {"kw", "along", "well", "cell", "log"}, "well": {"well"},
                                     "at_wells": set(), "distributions": {"kw", "weight", "log"},
                                     "poroperm": {"color_by"},
                                     "diff_map": {"kw", "layer", "zone", "base_version_id"},
                                     "volumes": {"by", "base_version_id"},
                                     "grid_quality": {"metric"},
                                     "profile": {"kw", "column", "well", "log"},
                                     "grid_summary": set(), "cells": {"offset", "limit", "cell"},
                                     "revision_compare": {"base_version_id"},
                                     "property_stats": {"by", "weight"}}[fig]
    if fig in FILTER_VIEWS:
        known = known | {"filter"}                  # #514: the statistics views take a cell filter
    extra = set(spec) - known
    if extra:
        raise ToolError(INVALID_INPUT, f"view {fig}: unknown argument(s) {sorted(extra)}")
    wells = set(meta(data)["wells"])
    if fig in ("layer_map", "section", "diff_map"):
        kw = spec.get("kw", "PORO")
        geometry = fig == "layer_map" and kw in geometry_keywords(data)   # #506: a geometry quantity, on a layer map
        if kw not in data["keywords"] and not geometry:
            raise ToolError(INVALID_INPUT, f"view: keyword {kw!r} is not in this model ({data['keywords']})")
        out["kw"] = kw
        out["log"] = bool(spec.get("log", kw.startswith("PERM")))
        if kw in region_keywords(data) or kw == "ACTIVE":   # #504, #506: categories, never on a log scale
            out["log"] = False
    if fig == "layer_map":
        out["layer"] = _int(spec.get("layer", 1), "layer", 1, data["nz"])
        axes = spec.get("axes", "index")                # #540: cell indices (as before) or map coordinates
        if axes not in layer_map_axes(data):
            raise ToolError(INVALID_INPUT, f"view layer_map: axes {axes!r} is not available for this model "
                                           f"({layer_map_axes(data)}): map coordinates need the corner-point geometry "
                                           "of an imported grid")
        if axes == "map":                               # echoed only when asked: index maps' specs as before
            out["axes"] = "map"
    if fig == "section":
        out["along"] = spec.get("along", "x")
        if out["along"] not in ("x", "y"):
            raise ToolError(INVALID_INPUT, "view: along must be 'x' or 'y'")
        if spec.get("cell") is not None:
            c = spec["cell"]
            if not isinstance(c, (list, tuple)) or len(c) < 2:
                raise ToolError(INVALID_INPUT, "view: cell must be [i, j] (1-based)")
            out["cell"] = [_int(c[0], "cell i", 1, data["nx"]), _int(c[1], "cell j", 1, data["ny"])]
        else:
            w = spec.get("well") or (sorted(wells)[0] if wells else None)
            if w is not None and str(w) not in wells:
                raise ToolError(INVALID_INPUT, f"view: no well {w!r} in this model")
            out["well"] = None if w is None else str(w)
    if fig == "well":
        w = spec.get("well") or (sorted(wells)[0] if wells else None)
        if w is None or str(w) not in wells:
            raise ToolError(INVALID_INPUT, f"view: no well {w!r} in this model")
        out["well"] = str(w)
    if fig == "distributions":                   # #500: one property, by a stated weight
        kw = spec.get("kw") or ("PORO" if "PORO" in data["keywords"] else data["keywords"][0])
        if kw not in data["keywords"]:
            raise ToolError(INVALID_INPUT, f"view: keyword {kw!r} is not in this model ({data['keywords']})")
        weight = spec.get("weight", "cells")
        if weight not in D.weights_available(data):
            raise ToolError(INVALID_INPUT, f"view distributions: weight {weight!r} is not available for this model "
                                           f"({D.weights_available(data)})")
        out.update(kw=kw, weight=weight, log=bool(spec.get("log", kw in D.LOG_KEYWORDS)))
    if fig == "poroperm":
        if not {"PORO", "PERMX"} <= set(data["keywords"]):
            raise ToolError(INVALID_INPUT, "view poroperm: the model needs PORO and PERMX")
        if spec.get("color_by") is not None:
            if spec["color_by"] not in D.color_by_available(data):
                raise ToolError(INVALID_INPUT, f"view poroperm: color_by {spec['color_by']!r} is not a region keyword "
                                               f"of this model ({D.color_by_available(data)})")
            out["color_by"] = spec["color_by"]
    if fig == "profile":                         # #509: a property down a column, or a well's column
        kw = spec.get("kw") or ("PORO" if "PORO" in data["keywords"] else data["keywords"][0])
        if kw not in data["keywords"]:
            raise ToolError(INVALID_INPUT, f"view: keyword {kw!r} is not in this model ({data['keywords']})")
        out["kw"] = kw
        out["log"] = False if kw in region_keywords(data) else bool(spec.get("log", kw.startswith("PERM")))
        col = None
        if spec.get("column") is not None:
            c = spec["column"]
            if not isinstance(c, (list, tuple)) or len(c) != 2:
                raise ToolError(INVALID_INPUT, "view profile: column must be [i, j] (1-based)")
            col = [_int(c[0], "column i", 1, data["nx"]), _int(c[1], "column j", 1, data["ny"])]
        w = spec.get("well") or (sorted(wells)[0] if wells and col is None else None)
        if w is not None and str(w) not in wells:
            raise ToolError(INVALID_INPUT, f"view: no well {w!r} in this model")
        if w is not None:
            r = gq.well_cells(data).set_index("well_name").loc[str(w)]
            wcol = [int(r["i"]) + 1, int(r["j"]) + 1]
            if col is not None and col != wcol:        # Core's own echo carries both; they must agree
                raise ToolError(INVALID_INPUT, f"view profile: well {w} is in column {wcol}, not {col}")
            out.update(well=str(w), column=wcol)
        else:
            out["column"] = col or [1, 1]
    if fig == "grid_quality":                    # #506: one geometry metric
        metric = spec.get("metric", "bulk_volume")
        if metric not in GQ.METRICS:
            raise ToolError(INVALID_INPUT, f"view grid_quality: metric {metric!r} is not one of {GQ.METRICS}")
        out["metric"] = metric
    if fig == "volumes":                         # #504: by layer, zone or region keyword; against another version
        by = spec.get("by", "layer")
        if by not in volume_groups(data):
            raise ToolError(INVALID_INPUT, f"view volumes: by {by!r} is not available for this model "
                                           f"({volume_groups(data)})")
        out["by"] = by
        if spec.get("base_version_id") is not None:
            if base is None or int(spec["base_version_id"]) != base["version_id"]:
                raise ToolError(INVALID_INPUT, "view volumes: base_version_id is the version to compare with")
            if base["model_name"] != data["model_name"]:
                raise ToolError(INVALID_INPUT, "view volumes: both versions must be of the same model")
            if by not in volume_groups(base):
                raise ToolError(INVALID_INPUT, f"view volumes: the base version can't be grouped by {by!r} "
                                               f"({volume_groups(base)})")
            if VOL.units(base) != VOL.units(data):
                raise ToolError(INVALID_INPUT, "view volumes: the versions' unit systems differ")
            out["base_version_id"] = base["version_id"]
            if spec.get("filter"):                  # D2: the same filter on both versions, valid for both
                check_filter(spec["filter"], base, "view volumes, the base version")
    if fig == "property_stats":                  # #526: every property, the version or by region ID
        if spec.get("by") is not None:
            if spec["by"] not in region_keywords(data):
                raise ToolError(INVALID_INPUT, f"view property_stats: by {spec['by']!r} is not a region keyword of "
                                               f"this model ({region_keywords(data)})")
            out["by"] = spec["by"]
        weight = spec.get("weight", "cells")
        if weight not in D.weights_available(data):
            raise ToolError(INVALID_INPUT, f"view property_stats: weight {weight!r} is not available for this model "
                                           f"({D.weights_available(data)})")
        out["weight"] = weight
    if fig == "revision_compare":                # #524: this version against another, cell for cell (D3)
        from .review_diff import comparable
        if base is None or int(spec.get("base_version_id") or 0) != base["version_id"]:
            raise ToolError(INVALID_INPUT, "view revision_compare: base_version_id is the version to compare with")
        if base["model_name"] != data["model_name"]:
            raise ToolError(INVALID_INPUT, "view revision_compare: both versions must be of the same model")
        _same_units(data, base, fig)
        if comparable(data, base) != "layer":
            raise ToolError(INVALID_INPUT, "view revision_compare: the versions' grids differ (areal grid, NZ or "
                                           "layering), so their cells can't be compared one for one; compare zone "
                                           "means on the diff map")
        out["base_version_id"] = base["version_id"]
    if fig == "diff_map":
        from .review_diff import comparable
        if base is None or int(spec.get("base_version_id") or 0) != base["version_id"]:
            raise ToolError(INVALID_INPUT, "view diff_map: base_version_id is the version to subtract")
        if base["model_name"] != data["model_name"]:
            raise ToolError(INVALID_INPUT, "view diff_map: both versions must be of the same model")
        _same_units(data, base, fig)
        if out["kw"] not in base["keywords"]:
            raise ToolError(INVALID_INPUT, f"view diff_map: {out['kw']} is not in the base version")
        mode = comparable(data, base)
        out["base_version_id"] = base["version_id"]
        out.pop("log", None)
        if mode is None:
            raise ToolError(INVALID_INPUT, "view diff_map: the versions have different areal grids; compare their "
                                           "maps side by side")
        if mode == "layer" and spec.get("zone") is None:
            out["layer"] = _int(spec.get("layer", 1), "layer", 1, data["nz"])
        else:
            names = [z["zone"] for z in zones(data)]
            out["zone"] = spec.get("zone") or names[0]
            if out["zone"] not in names:
                raise ToolError(INVALID_INPUT, f"view diff_map: no zone {out['zone']!r} ({names})")
    if fig in FILTER_VIEWS:
        f = check_filter(spec.get("filter"), data, f"view {fig}")
        if f:
            out["filter"] = f
    if fig == "cells":                           # #516: a page of the cell table (D2), or the page holding a cell
        out["limit"] = _int(spec.get("limit", TB.DEFAULT_LIMIT), "limit", 1, TB.MAX_LIMIT)
        kept = filter_mask(out["filter"], data) if out.get("filter") else np.ones((data["nz"], data["ny"], data["nx"]),
                                                                                   dtype=bool)
        total = int(kept.sum())
        if spec.get("cell") is not None:
            c = spec["cell"]
            if not isinstance(c, (list, tuple)) or len(c) != 3:
                raise ToolError(INVALID_INPUT, "view cells: cell must be [i, j, k] (1-based)")
            cell = [_int(c[0], "cell i", 1, data["nx"]), _int(c[1], "cell j", 1, data["ny"]),
                    _int(c[2], "cell k", 1, data["nz"])]
            off = TB.page_of(data, kept, cell, out["limit"])
            if off is None:
                raise ToolError(INVALID_INPUT, f"view cells: cell {cell} is not kept by the filter")
            out.update(cell=cell, offset=off)
        else:
            out["offset"] = _int(spec.get("offset", 0), "offset", 0, max(total - 1, 0))
    return out


def check_anchor(anchor: dict | None) -> dict:
    a = dict(anchor or {})
    extra = set(a) - ANCHOR_KEYS
    if extra:
        raise ToolError(INVALID_INPUT, f"anchor: unknown key(s) {sorted(extra)}")
    if "cell" in a:
        c = a["cell"]
        if not isinstance(c, (list, tuple)) or len(c) != 3 or not all(isinstance(x, int) and x >= 1 for x in c):
            raise ToolError(INVALID_INPUT, "anchor: cell must be [i, j, k], 1-based integers")
    return a


# ---------------------------------------------------------------- figures
def _xy_to_ij(data, x, y):
    a = data["areal"]
    if not a:                                  # cell-index axes
        return (int(np.clip(round(float(x)) - 1, 0, data["nx"] - 1)), int(np.clip(round(float(y)) - 1, 0, data["ny"] - 1)))
    i = int(np.clip((float(x) - a["x0"]) // a["dx"], 0, data["nx"] - 1))
    j = int(np.clip((float(y) - a["y0"]) // a["dy"], 0, data["ny"] - 1))
    return i, j


def _well_at(data, i, j):
    wc = gq.well_cells(data)
    m = wc[(wc["i"] == i) & (wc["j"] == j)]
    return str(m["well_name"].iloc[0]) if len(m) else None


def _pins_layer_map(data, spec, pins):
    xs, ys = centres(data)
    wc = gq.well_cells(data).set_index("well_name")
    out = []
    for p in pins:
        a = p["anchor"]
        if "cell" in a and a["cell"][2] == spec["layer"]:
            out.append((xs[a["cell"][0] - 1], ys[a["cell"][1] - 1], p))
        elif "column" in a:
            out.append((xs[a["column"][0] - 1], ys[a["column"][1] - 1], p))
        elif "well" in a and "cell" not in a and str(a["well"]) in wc.index and a.get("layer") in (None, spec["layer"]):
            out.append((float(wc.loc[str(a["well"]), "x"]), float(wc.loc[str(a["well"]), "y"]), p))
    return out


def _pins_section(data, spec, i, j, pins):
    xs, ys = centres(data)
    ld = data["layer_depths"]
    out = []
    if SEC.by_depth(data):                     # #535: at the cell's position and mid depth
        c = SEC.columns(data, spec["along"], i, j)
        for p in pins:
            a = p["anchor"].get("cell")
            if a and ((spec["along"] == "x" and a[1] - 1 == j) or (spec["along"] == "y" and a[0] - 1 == i)):
                col, k = (a[0] - 1 if spec["along"] == "x" else a[1] - 1), a[2] - 1
                z = 0.5 * (c["top"][k, col] + c["bottom"][k, col])
                if np.isfinite(z):
                    out.append((float(c["pos"][col]), float(z), p))
        return out
    for p in pins:
        c = p["anchor"].get("cell")
        if not c:
            continue
        ci, cj, ck = c[0] - 1, c[1] - 1, c[2] - 1
        if (spec["along"] == "x" and cj == j) or (spec["along"] == "y" and ci == i):
            z = ck + 1 if ld is None else 0.5 * (ld[ck, cj, ci] + ld[ck + 1, cj, ci])
            out.append((xs[ci] if spec["along"] == "x" else ys[cj], float(z), p))
    return out


def _pin_trace(points):
    import plotly.graph_objects as go
    return go.Scatter(x=[p[0] for p in points], y=[p[1] for p in points], mode="markers+text",
                      text=[f"#{p[2]['id']}" for p in points], textposition="top right",
                      textfont=dict(color="#d62728", shadow="1px 1px 2px white"), marker=dict(symbol="x-thin", size=14, color="#d62728",
                                                                     line=dict(width=3, color="#d62728")),
                      customdata=[p[2]["comment"][:80] for p in points], showlegend=False, meta={"role": "pins"},
                      hovertemplate="%{text}: %{customdata}<extra></extra>")


def _section_ij(data, spec):
    if "cell" in spec:
        return spec["cell"][0] - 1, spec["cell"][1] - 1
    wc = gq.well_cells(data).set_index("well_name")
    if spec.get("well") is None:
        return data["nx"] // 2, data["ny"] // 2
    return int(wc.loc[spec["well"], "i"]), int(wc.loc[spec["well"], "j"])


def diff_values(spec: dict, data: dict, base: dict) -> np.ndarray:
    """This version minus the base: one layer, or the zone means (layering changed)."""
    from .review_diff import zone_mean
    kw = spec["kw"]
    if "layer" in spec:
        return data["arrays"][kw][spec["layer"] - 1] - base["arrays"][kw][spec["layer"] - 1]
    return zone_mean(data, kw, spec["zone"]) - zone_mean(base, kw, spec["zone"])


ACTIVITY_COLOUR = "rgba(150,150,150,0.55)"                 # #524 D4: as #520's left-out cells, never a value's colour
ACTIVITY_HOVER = "active in one version only: not compared"


def diff_cells(spec: dict, data: dict, base: dict) -> tuple[np.ndarray, np.ndarray]:
    """The diff map's places (#524 D4), on its (ny, nx) picture: those compared (a cell active in both versions; for
    zone means, a column with an active cell in the zone in both) and those active in one version only."""
    act, bact = RV.activity(data, base)
    if "layer" in spec:
        a, b = act[spec["layer"] - 1], bact[spec["layer"] - 1]
    else:
        za = next(z for z in zones(data) if z["zone"] == spec["zone"])
        zb = next(z for z in zones(base) if z["zone"] == spec["zone"])
        a, b = act[za["first"] - 1:za["last"]].any(axis=0), bact[zb["first"] - 1:zb["last"]].any(axis=0)
    return a & b, a ^ b


def diff_stats(spec: dict, data: dict, base: dict) -> dict:
    """The diff map's numbers (#524 D4): the range over the places compared, how many changed by D2's rule (RV.RULE)
    and how many are active in one version only."""
    d = diff_values(spec, data, base)
    both, one = diff_cells(spec, data, base)
    if "layer" in spec:
        a, b = data["arrays"][spec["kw"]][spec["layer"] - 1], base["arrays"][spec["kw"]][spec["layer"] - 1]
    else:
        from .review_diff import zone_mean
        a, b = zone_mean(data, spec["kw"], spec["zone"]), zone_mean(base, spec["kw"], spec["zone"])
    v = d[both]
    v = v[np.isfinite(v)]
    unit = "cells" if "layer" in spec else "columns"
    return {"kw": spec["kw"], "range": {"min": _r(v.min()), "mean": _r(v.mean()), "max": _r(v.max())} if v.size
            else None,
            "changed": {"count": int(RV.changed(a, b)[both].sum()), "compared": int(both.sum()), "of": unit},
            "activity_changed": {"count": int(one.sum()), "of": unit},
            "basis": {"changed": RV.RULE,
                      "compared_over": ("the cells of the layer active in both versions" if "layer" in spec else
                                        "the columns with an active cell in the zone in both versions"),
                      "difference": "this version minus the base"}}


def figure(spec: dict, data: dict, pins: list[dict] = (), base: dict | None = None):
    """The plotly figure for a checked spec. Each trace has meta.role, which locate() turns a click into an anchor
    with. pins: comments on this version (with 'anchor'), drawn where their anchor is on this view."""
    import plotly.graph_objects as go
    fig_name = spec["fig"]
    if fig_name in TABLE_VIEWS:                                        # #516: a table, in stats
        return None
    data, base = filtered(spec, data), filtered(spec, base)          # #514: a statistics view's cell filter
    if fig_name == "surfaces":
        fig = gq.fig_surfaces(data)
        fig.update_annotations(font_size=11)
        fig.update_layout(height=420, title_font_size=14)
        for n, t in enumerate(fig.data):
            s = data["spec"]["surfaces"][n // 2]
            t.meta = {"role": "surface" if n % 2 == 0 else "tops", "surface": s}
    elif fig_name == "layer_map" and spec.get("axes") == "map":     # #540: in map coordinates
        fig, full = _fig_map_layer(spec, data, pins)
    elif fig_name == "layer_map":
        a, k = layer_values({**data, VOL.FILTER_MASK: None}, spec["kw"]), spec["layer"] - 1   # #520: the values as
        # they are (activity, geometry); the filter only decides which cells are drawn as left out
        xs, ys = centres(data)
        z = np.log10(np.clip(a[k], 1e-6, None)) if spec["log"] else a[k]
        z = z if spec["kw"] == "ACTIVE" else masked(data, z, k)      # #506: the active mask shows inactive cells
        full = z
        out = _left_out(data, k) if spec.get("filter") and spec["kw"] != "ACTIVE" else None
        if out is not None:                                           # #520: the kept cells only, in full colours
            z = np.where(out, np.nan, z)
        ax = ("x", "y") if data.get("areal") else ("i", "j")
        fig = go.Figure(go.Heatmap(x=xs, y=ys, z=z, colorscale="Viridis", meta={"role": "layer"},
                                   colorbar=dict(title=("log10 " if spec["log"] else "") + spec["kw"]),
                                   hovertemplate=f"{ax[0]} %{{x:.0f}}<br>{ax[1]} %{{y:.0f}}<br>%{{z:.4g}}<extra></extra>"))
        if out is not None:
            _keep_range(fig.data[0], full)
            if out.any():
                fig.add_trace(_left_out_trace(xs, ys, out, f"{ax[0]} %{{x:.0f}}<br>{ax[1]} %{{y:.0f}}"))
        wc = gq.well_cells(data)
        fig.add_trace(go.Scatter(x=wc["x"], y=wc["y"], mode="markers+text", text=wc["well_name"].astype(str),
                                 textposition="top center", meta={"role": "wells"}, showlegend=False,
                                 textfont=dict(color="white", size=13, shadow="1px 1px 2px black"),
                                 marker=dict(color="white", size=9, line=dict(color="black", width=1)),
                                 hovertemplate="%{text}<extra></extra>"))
        z_name = zone_of(data, spec["layer"])
        fig.update_layout(**{**gq.LAYOUT, "height": 520},
                          title=f"{spec['kw']} layer {spec['layer']} of {data['nz']}" + (f" (zone {z_name})" if z_name else ""))
        fig.update_yaxes(scaleanchor="x", scaleratio=1)
        ft, _ = SEC.map_trace(data, spec["layer"]) if not data.get("areal") else (None, {})   # #535 D3
        if ft is not None:
            fig.add_trace(ft)
        pts = _pins_layer_map(data, spec, pins)
        if pts:
            fig.add_trace(_pin_trace(pts))
    elif fig_name == "section" and SEC.by_depth(data):              # #535 D1: an imported grid's cells by depth
        i, j = _section_ij(data, spec)
        c = SEC.columns(data, spec["along"], i, j)
        a = data["arrays"][spec["kw"]][c["slice"]]
        depth, img = SEC.raster(np.log10(np.clip(a, 1e-6, None)) if spec["log"] else a, c)
        full = img
        unit = c["unit"] or "unit not recorded"
        out = None
        if spec.get("filter"):                                        # #520: left-out cells in their own state
            _, om = SEC.raster(np.where(_left_out(data, c["slice"]), 1.0, np.nan), c)
            out = np.isfinite(om)
        hover = f"%{{x:.4g}} {unit}<br>depth %{{y:.4g}}"
        fig = go.Figure(go.Heatmap(x=c["pos"], y=depth, z=full if out is None else np.where(out, np.nan, full),
                                   colorscale="Viridis", meta={"role": "section"},
                                   colorbar=dict(title=("log10 " if spec["log"] else "") + spec["kw"]),
                                   hovertemplate=hover + "<br>%{z:.4g}<extra></extra>"))
        if out is not None:
            _keep_range(fig.data[0], full)
            if out.any():
                fig.add_trace(_left_out_trace(c["pos"], depth, out, hover))
        for t in SEC.layer_lines(c):                                  # D2: each layer's top
            fig.add_trace(t)
        ft, _ = SEC.section_trace(data, c, spec["along"], i, j)      # D4: the faults crossing it
        if ft is not None:
            fig.add_trace(ft)
        fig.update_yaxes(autorange="reversed", title=f"depth ({unit})")
        fig.update_xaxes(title=f"distance along {'row j' if spec['along'] == 'x' else 'column i'} ({unit})")
        fig.update_layout(**{**gq.LAYOUT, "height": 420}, title=f"{spec['kw']} section along {spec['along']} "
                          f"({'row j' if spec['along'] == 'x' else 'column i'} {(j if spec['along'] == 'x' else i) + 1}), "
                          "by depth from the cell geometry")
        pts = _pins_section(data, spec, i, j, pins)
        if pts:
            fig.add_trace(_pin_trace(pts))
    elif fig_name == "section" and data["layer_depths"] is None:      # no depths: layers by index
        i, j = _section_ij(data, spec)
        a = data["arrays"][spec["kw"]]
        img = a[:, j, :] if spec["along"] == "x" else a[:, :, i]
        act = data["arrays"].get("ACTNUM")
        if act is not None:
            img = np.where((act[:, j, :] if spec["along"] == "x" else act[:, :, i]) > 0, img, np.nan)
        pos = np.arange(1, img.shape[1] + 1)
        full = np.log10(np.clip(img, 1e-6, None)) if spec["log"] else img
        sl = (slice(None), j, slice(None)) if spec["along"] == "x" else (slice(None), slice(None), i)
        out = _left_out(data, sl) if spec.get("filter") else None
        fig = go.Figure(go.Heatmap(x=pos, y=np.arange(1, data["nz"] + 1), z=full if out is None else
                                   np.where(out, np.nan, full), colorscale="Viridis", meta={"role": "section"},
                                   colorbar=dict(title=("log10 " if spec["log"] else "") + spec["kw"]),
                                   hovertemplate="%{x}<br>layer %{y}<br>%{z:.4g}<extra></extra>"))
        if out is not None:                                           # #520: left-out cells in their own state
            _keep_range(fig.data[0], full)
            if out.any():
                fig.add_trace(_left_out_trace(pos, np.arange(1, data["nz"] + 1), out, "%{x}<br>layer %{y}"))
        fig.update_yaxes(autorange="reversed", title="layer")
        fig.update_xaxes(title="i" if spec["along"] == "x" else "j")
        fig.update_layout(**{**gq.LAYOUT, "height": 420}, title=f"{spec['kw']} section along {spec['along']} "
                          f"({'row j' if spec['along'] == 'x' else 'column i'} {(j if spec['along'] == 'x' else i) + 1}), "
                          "by layer (no depths in this model)")
        pts = _pins_section(data, spec, i, j, pins)
        if pts:
            fig.add_trace(_pin_trace(pts))
    elif fig_name == "section":
        i, j = _section_ij(data, spec)
        fig = gq.fig_section(data, spec["kw"], spec.get("well"), spec["along"], spec["log"], cell=(i, j))
        if spec.get("well"):
            fig.update_layout(title=fig.layout.title.text.replace(f"cell {i + 1}, {j + 1}", spec["well"]))
        for n, t in enumerate(fig.data):
            t.meta = {"role": "section"} if n == 0 else {"role": "skip"}
        full = np.asarray(fig.data[0].z, dtype=float)
        if spec.get("filter"):                                        # #520: left-out cells in their own state
            sl = (slice(None), j, slice(None)) if spec["along"] == "x" else (slice(None), slice(None), i)
            out3 = np.zeros((data["nz"], data["ny"], data["nx"]), dtype=bool)
            out3[sl] = _left_out(data, sl)
            ind = {**data, "arrays": {**data["arrays"], spec["kw"]: np.where(out3, 1.0, np.nan)}}
            mask = np.asarray(gq.fig_section(ind, spec["kw"], spec.get("well"), spec["along"], False,
                                             cell=(i, j)).data[0].z, dtype=float)
            out = np.isfinite(mask)
            main = fig.data[0]
            main.update(z=np.where(out, np.nan, full))
            _keep_range(main, full)
            if out.any():
                fig.add_trace(_left_out_trace(main.x, main.y, out, f"{spec['along']} %{{x:.0f}}<br>%{{y:.2f}}"))
        pts = _pins_section(data, spec, i, j, pins)
        if pts:
            fig.add_trace(_pin_trace(pts))
    elif fig_name == "well":
        fig = gq.fig_well(data, spec["well"])
        cols = {"x": "PORO", "x2": "PERMX", "x3": "NTG"}
        for t in fig.data:
            t.meta = {"role": "well_track", "kw": cols.get(t.xaxis or "x", "PORO")}
    elif fig_name == "at_wells":
        fig = gq.fig_at_wells(data)
        for t in fig.data:
            t.meta = {"role": "at_wells" if t.mode == "markers" else "skip"}
    elif fig_name == "distributions":
        fig = _fig_distribution(spec, data)
    elif fig_name == "diff_map":
        d = diff_values(spec, data, base)
        both, one = diff_cells(spec, data, base)                     # #524 D4: compared places only
        xs, ys = centres(data)
        z = np.where(both, d, np.nan)
        lim = float(np.nanmax(np.abs(z))) if np.isfinite(z).any() else 0.0
        lim = lim or 1e-9
        where = f"layer {spec['layer']}" if "layer" in spec else f"zone {spec['zone']} (zone mean)"
        fig = go.Figure(go.Heatmap(x=xs, y=ys, z=z, colorscale="RdBu", zmid=0, zmin=-lim, zmax=lim,
                                   meta={"role": "layer"}, colorbar=dict(title=f"Δ {spec['kw']}"),
                                   hovertemplate="x %{x:.0f}<br>y %{y:.0f}<br>Δ %{z:.4g}<extra></extra>"))
        if one.any():
            fig.add_trace(go.Heatmap(x=xs, y=ys, z=np.where(one, 1.0, np.nan), showscale=False, zmin=0, zmax=1,
                                     colorscale=[[0, ACTIVITY_COLOUR], [1, ACTIVITY_COLOUR]],
                                     name="active in one version only", meta={"role": "activity_changed"},
                                     hovertemplate=f"x %{{x:.0f}}<br>y %{{y:.0f}}<br>{ACTIVITY_HOVER}<extra></extra>"))
        wc = gq.well_cells(data)
        fig.add_trace(go.Scatter(x=wc["x"], y=wc["y"], mode="markers+text", text=wc["well_name"].astype(str),
                                 textposition="top center", meta={"role": "wells"}, showlegend=False,
                                 textfont=dict(color="black", size=13, shadow="1px 1px 2px white"),
                                 marker=dict(color="white", size=9, line=dict(color="black", width=1)),
                                 hovertemplate="%{text}<extra></extra>"))
        fig.update_layout(**{**gq.LAYOUT, "height": 520},
                          title=f"{spec['kw']} {name(data)} minus {name(base)}, {where}")
        fig.update_yaxes(scaleanchor="x", scaleratio=1)
    elif fig_name == "volumes":
        fig = _fig_volumes(spec, data, base)
    elif fig_name == "grid_quality":
        fig = _fig_grid_quality(spec, data)
    elif fig_name == "profile":
        fig = _fig_profile(spec, data)
    else:
        fig = _fig_poroperm(spec, data)
    if fig_name in ("layer_map", "section") and spec["kw"] in region_keywords(data):
        _discrete_regions(fig.data[0], spec["kw"], values=full)
    if fig_name == "layer_map" and spec["kw"] == "ACTIVE":
        _discrete_regions(fig.data[0], "ACTIVE", {0.0: "inactive", 1.0: "active"})
    if spec.get("filter"):
        fig.update_layout(title_text=f"{fig.layout.title.text}<br><sup>{filter_summary(spec, data)['text']}</sup>")
    return fig


def _map_draw(data: dict, spec: dict) -> np.ndarray:
    """The cells of a map-coordinate layer map (#540 D3): the active ones (every cell for the ACTIVE map), with a
    value."""
    k = spec["layer"] - 1
    vals = layer_values({**data, VOL.FILTER_MASK: None}, spec["kw"])[k]
    act = VOL.active({**data, VOL.FILTER_MASK: None})[k]
    return (np.ones_like(act, dtype=bool) if spec["kw"] == "ACTIVE" else act) & np.isfinite(vals)


def _fig_map_layer(spec: dict, data: dict, pins):
    """#540: an imported grid's layer map in map x, y, as a flat mesh3d of the cells' top faces (D1), seen from
    above, with the cell filter's left-out cells (D3), the faults (D4) and pins."""
    import plotly.graph_objects as go
    k = spec["layer"] - 1
    vals = layer_values({**data, VOL.FILTER_MASK: None}, spec["kw"])[k]
    z = np.log10(np.clip(vals, 1e-6, None)) if spec["log"] else vals
    draw = _map_draw(data, spec)
    out = _left_out(data, k) & draw if spec.get("filter") and spec["kw"] != "ACTIVE" else np.zeros_like(draw)
    full = np.where(draw, z, np.nan)
    unit = GQ.length_unit(data) or "unit not recorded"
    keep = draw & ~out
    x, y, i, j, kk, ji = SEC.map_cells(data, spec["layer"], keep)
    title = ("log10 " if spec["log"] else "") + spec["kw"]
    main = SEC.mesh(x, y, i, j, kk, intensity=np.repeat(z[ji[:, 0], ji[:, 1]], 2), colorscale="Viridis",
                    colorbar=dict(title=title), meta={"role": "layer"}, name=spec["kw"],
                    hovertemplate=f"x %{{x:.6g}}<br>y %{{y:.6g}}<br>%{{intensity:.4g}}<extra></extra>")
    f = full[np.isfinite(full)]
    if f.size:                                       # #520 D2: the colour range over every cell drawn
        main.update(cmin=float(f.min()), cmax=float(f.max()), cauto=False)
    fig = go.Figure(main)
    if out.any():
        ox, oy, oi, oj, ok, _ = SEC.map_cells(data, spec["layer"], out)
        fig.add_trace(SEC.mesh(ox, oy, oi, oj, ok, color=LEFT_OUT_COLOUR, name="left out by the filter",
                               meta={"role": "filtered_out"},
                               hovertemplate=f"x %{{x:.6g}}<br>y %{{y:.6g}}<br>{LEFT_OUT_HOVER}<extra></extra>"))
    ft, _ = SEC.map_fault_trace(data, spec["layer"])
    if ft is not None:
        fig.add_trace(ft)
    pts = []
    for p in pins:
        c = p["anchor"].get("cell") or (p["anchor"].get("column") and [*p["anchor"]["column"], spec["layer"]])
        if c and c[2] == spec["layer"]:
            pts.append((*SEC.cell_centre_xy(data, spec["layer"], c[0] - 1, c[1] - 1), p))
    if pts:
        fig.add_trace(go.Scatter3d(x=[p[0] for p in pts], y=[p[1] for p in pts], z=[0.0] * len(pts),
                                   mode="markers+text", text=[f"#{p[2]['id']}" for p in pts],
                                   customdata=[p[2]["comment"][:80] for p in pts], marker=dict(color="#d62728", size=5),
                                   showlegend=False, meta={"role": "pins"},
                                   hovertemplate="%{text}: %{customdata}<extra></extra>"))
    fig.update_layout(**{**gq.LAYOUT, "height": 520},
                      title=f"{spec['kw']} layer {spec['layer']} of {data['nz']}, in map coordinates",
                      scene=dict(xaxis=dict(title=f"x ({unit})"), yaxis=dict(title=f"y ({unit})"),
                                 zaxis=dict(visible=False), aspectmode="data", dragmode="pan",
                                 camera=dict(eye=dict(x=0, y=0, z=2), up=dict(x=0, y=1, z=0),
                                             projection=dict(type="orthographic"))))
    return fig, full


REGION_COLOURS = ("#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#7f7f7f",
                  "#bcbd22", "#17becf")


def _discrete_regions(tr, kw: str, names: dict | None = None, values=None) -> None:
    """A region keyword's heatmap (#504): one colour per region ID (cycling past ten), a legend of the IDs and the
    ID as an integer in the hover. The values are drawn as they are: no interpolation between IDs. values: the whole
    picture's, so a cell filter (#520) leaves the colours and the legend as they are."""
    mesh = tr.type == "mesh3d"                                # #540: a map-coordinate layer map
    z = np.asarray(values if values is not None else (tr.intensity if mesh else tr.z), dtype=float)
    ids = np.unique(z[np.isfinite(z)])
    if not ids.size:
        return
    lo, hi = float(ids[0]) - 0.5, float(ids[-1]) + 0.5
    steps = np.arange(np.floor(ids[0]), np.ceil(ids[-1]) + 1)
    scale = []
    for v in steps:
        c = REGION_COLOURS[int(v) % len(REGION_COLOURS)]
        a, b = (v - 0.5 - lo) / (hi - lo), (v + 0.5 - lo) / (hi - lo)
        scale += [[max(0.0, a), c], [min(1.0, b), c]]
    bar = dict(title=kw, tickvals=[float(v) for v in ids], ticktext=[(names or {}).get(float(v), f"{v:g}") for v in ids])
    if mesh:
        tr.update(colorscale=scale, cmin=lo, cmax=hi, cauto=False, colorbar=bar,
                  hovertemplate=(tr.hovertemplate or "").replace("%{intensity:.4g}", f"{kw} %{{intensity:.0f}}"))
        return
    tr.update(colorscale=scale, zmin=lo, zmax=hi, zauto=False,
              colorbar=bar,
              hovertemplate=(tr.hovertemplate.replace("%{z:.4g}", f"{kw} %{{z:.0f}}") if tr.hovertemplate
                             and "%{z:.4g}" in tr.hovertemplate else f"{kw} %{{z:.0f}}<extra></extra>"))


def _fig_profile(spec: dict, data: dict):
    """A property down a column (#509): a built model's zone tops, and at a well its log samples and upscaled values."""
    built = not data.get("db_only") and data.get("layer_depths") is not None
    logs = ups = None
    if spec.get("well"):
        w = spec["well"]
        logs = data["logs"][data["logs"]["well_name"].astype(str) == w]
        ups = data["upscaled"][data["upscaled"]["well_name"].astype(str) == w]
    return PR.figure(spec, data, zone_tops=gq.zone_index(data) if built else None, logs=logs, upscaled=ups)


def _fig_grid_quality(spec: dict, data: dict):
    """A geometry metric's histogram over the active cells, from Core's bins, with the geometry flags (#506)."""
    import plotly.graph_objects as go
    t = GQ.stats(data, spec["metric"])
    e, c = np.asarray(t["bins"]["edges"]), np.asarray(t["bins"]["counts"], dtype=float)
    mid, width = (0.5 * (e[1:] + e[:-1]), e[1:] - e[:-1]) if e.size else (np.array([]), np.array([]))
    axis = t["label"] + (f" ({t['unit']})" if t["unit"] else "")
    fig = go.Figure(go.Bar(x=mid, y=c / c.sum() if c.sum() else c, width=width, name="active cells",
                           marker_color="#7f7f7f", meta={"role": "skip"},
                           hovertemplate="%{x:.4g}<br>%{y:.3f}<extra></extra>"))
    st = t["stats"]
    flagged = "; ".join(f"{f['count']:,} {f['label'].split(':')[0].split(' (')[0]}" for f in t["flags"] if f["count"])
    note = (f"{st['count']:,} active cells; {st['inactive']:,} inactive"
            + (f", {st['undefined']:,} undefined" if st.get("undefined") else "")
            + (f"<br>{flagged}" if flagged else "<br>no geometry flag"))
    fig.update_layout(**gq.LAYOUT, title=f"Grid quality: {t['label']}<br><sup>{note}</sup>", xaxis_title=axis,
                      yaxis_title="fraction of active cells")
    return fig


def _fig_volumes(spec: dict, data: dict, base: dict | None):
    """Bulk, net rock and pore volume by group (#504), as bars at numeric positions 1..n (labels as ticks); with a
    base version, this version minus the base, group by group."""
    import plotly.graph_objects as go
    t = view_stats(spec, data, base)
    u = t["units"] or {}
    names = (("bulk", "bulk volume", "#7f7f7f"), ("net", "net rock volume", "#2ca02c"), ("pore", "pore volume", "#1f77b4"))
    rows = t["compare"] if "compare" in t else t["rows"]
    groups = [r["group"] for r in rows]
    pos = np.arange(1, len(groups) + 1, dtype=float)
    fig = go.Figure()
    for n, (key, label_, colour) in enumerate(names):
        if "compare" in t:
            y = [r[key]["difference"] for r in rows]
        else:
            y = [r[key] for r in rows]
        if all(v is None for v in y):
            continue
        fig.add_trace(go.Bar(x=pos + (n - 1) * 0.27, y=[np.nan if v is None else v for v in y], width=0.25,
                             name=f"{label_} ({u.get(key, 'unit not recorded')})", marker_color=colour,
                             text=groups, textposition="none", meta={"role": "volumes", "by": spec["by"]},
                             hovertemplate=f"{spec['by']} %{{text}}<br>{label_} %{{y:.6g}}<extra></extra>"))
    by = spec["by"]
    c = t["cells"]
    note = (f"{t['totals']['active_cells']:,} active cells with a geometry; {c['inactive']:,} inactive, "
            f"{c['no_geometry']:,} active without a geometry")
    title = (f"Volumes by {by}, {name(data)} minus {name(base)}" if "compare" in t else f"Volumes by {by}")
    fig.update_layout(**gq.LAYOUT, barmode="overlay", title=f"{title}<br><sup>{note}</sup>",
                      xaxis=dict(tickvals=list(pos), ticktext=groups, title=by),
                      yaxis_title="difference" if "compare" in t else "volume")
    return fig


def _fig_distribution(spec: dict, data: dict):
    """One property's histogram, from Core's bins (#500): model cells by the stated weight, log samples by count."""
    import plotly.graph_objects as go
    kw, weight, log = spec["kw"], spec["weight"], spec["log"]
    st, b = D.stats(data["arrays"][kw], data, weight, log, kw), D.histogram(data, kw, weight, log, gq.reservoir_logs(data))
    e = np.asarray(b["edges"])
    mid, width = (0.5 * (e[1:] + e[:-1]), e[1:] - e[:-1]) if e.size else (np.array([]), np.array([]))
    by = "pore-volume weighted" if weight == "pore_volume" else "by cell"
    fig = go.Figure(go.Bar(x=mid, y=b["model"], width=width, name=f"model cells ({by})", opacity=0.6,
                           marker_color="#1f77b4", meta={"role": "distribution", "kw": kw},
                           hovertemplate="%{x:.4g}<br>%{y:.3f}<extra></extra>"))
    if b["samples"] is not None:
        fig.add_trace(go.Bar(x=mid, y=b["samples"], width=width, name="log samples (each once)", opacity=0.6,
                             marker_color="#d62728", meta={"role": "skip"}))
    counts = (f"{st['count']:,} active cells with a value; {st['inactive']:,} inactive, {st['missing']:,} missing"
              + (f", {st['off_log_axis']:,} at or below 0 not drawn" if log else "")
              + (f", {st['no_weight']:,} without a pore volume" if st.get("no_weight") else ""))
    fig.update_layout(**gq.LAYOUT, barmode="overlay", title=f"{kw} distribution, {by}<br><sup>{counts}</sup>",
                      xaxis_title=b["axis"], yaxis_title="fraction of " + ("pore volume" if weight == "pore_volume" else "cells"))
    return fig


def _fig_poroperm(spec: dict, data: dict):
    """PERMX (log) against PORO over the active paired cells (#500), optionally coloured by a region keyword."""
    import plotly.graph_objects as go
    c = D.crossplot_cells(data)
    p, k = (np.asarray(data["arrays"][kw], dtype=float).ravel()[c["index"]] for kw in ("PORO", "PERMX"))
    ijk = np.column_stack(np.unravel_index(c["index"], (data["nz"], data["ny"], data["nx"])))[:, ::-1] + 1
    text = [f"{i},{j},{kk}" for i, j, kk in ijk]
    fig = go.Figure()
    if spec.get("color_by"):
        r = np.asarray(data["arrays"][spec["color_by"]], dtype=float).ravel()[c["index"]]
        for val in np.unique(r[np.isfinite(r)]):
            m = r == val
            fig.add_trace(go.Scatter(x=p[m], y=k[m], mode="markers", name=f"{spec['color_by']} {val:g}",
                                     text=[t for t, keep in zip(text, m) if keep], marker=dict(size=4),
                                     meta={"role": "cells"}, hovertemplate="cell %{text}<br>PORO %{x:.3f}<br>PERMX %{y:.4g}<extra></extra>"))
        m = ~np.isfinite(r)
        if m.any():
            fig.add_trace(go.Scatter(x=p[m], y=k[m], mode="markers", name=f"{spec['color_by']} missing",
                                     text=[t for t, keep in zip(text, m) if keep], marker=dict(size=4, color="#999"),
                                     meta={"role": "cells"}))
    else:
        fig.add_trace(go.Scatter(x=p, y=k, mode="markers", text=text, name="model cells",
                                 marker=dict(size=3, color="#1f77b4", opacity=0.5), meta={"role": "cells"},
                                 hovertemplate="cell %{text}<br>PORO %{x:.3f}<br>PERMX %{y:.4g}<extra></extra>"))
    lg = gq.reservoir_logs(data)
    if len(lg) and lg["perm"].notna().any():
        fig.add_trace(go.Scatter(x=lg["phi"], y=lg["perm"], mode="markers", marker=dict(size=4, color="#d62728"),
                                 name="log samples", meta={"role": "skip"}))
    u = data["upscaled"]
    if len(u):
        fig.add_trace(go.Scatter(x=u["phi"], y=u["perm"], mode="markers", name="upscaled", meta={"role": "skip"},
                                 marker=dict(size=8, symbol="diamond", color="#2ca02c", line=dict(width=1, color="black"))))
    note = (f"{c['drawn']:,} cells drawn ({c['selection']}); {c['inactive']:,} inactive, {c['missing']:,} missing, "
            f"{c['off_log_axis']:,} with PERMX at or below 0 not drawn")
    fig.update_layout(**gq.LAYOUT, title=f"Porosity vs permeability<br><sup>{note}</sup>", xaxis_title="PORO",
                      yaxis_title="PERMX (mD)", yaxis_type="log")
    return fig


def picture_facts(spec: dict, data: dict) -> dict:
    """#535: what an imported (or deck) grid's section is drawn by, and the FAULTS a layer map or section draws."""
    out = {}
    if spec["fig"] == "layer_map" and spec.get("axes") == "map":            # #540 D6
        out.update(axes="map", length_unit=GQ.length_unit(data))
        if data.get("faults"):
            out["faults"] = SEC.fault_stats(SEC.map_fault_trace(data, spec["layer"])[1])
    elif spec["fig"] == "layer_map" and data.get("faults") and not data.get("areal"):
        out["faults"] = SEC.fault_stats(SEC.map_trace(data, spec["layer"])[1])
    elif spec["fig"] == "section" and data.get("layer_depths") is None:
        i, j = _section_ij(data, spec)
        if SEC.by_depth(data):
            c = SEC.columns(data, spec["along"], i, j)
            out.update(basis="by depth from the cell geometry", length_unit=c["unit"])
            if data.get("faults"):
                out["faults"] = SEC.fault_stats(SEC.section_trace(data, c, spec["along"], i, j)[1])
        else:
            out["basis"] = "by layer index (no cell geometry)"
    return out


def view_stats(spec: dict, data: dict, base: dict | None = None) -> dict | None:
    """Core's statistics for a distributions or poroperm view (#500) and the table of a volumes view (#504), served
    with the figure; None for other views. With a cell filter (#514), over the cells it keeps."""
    data, base = filtered(spec, data), filtered(spec, base)
    out = _view_stats(spec, data, base)
    if out is None and spec.get("filter") and spec["fig"] in PICTURE_VIEWS:    # #520: a map's or section's
        out = {}
    facts = picture_facts(spec, data) if spec["fig"] in ("layer_map", "section") else {}
    if facts:                                                                    # #535
        out = {**(out or {}), **facts}
    if out is not None and spec.get("filter"):
        out["filter"] = filter_summary(spec, data)
    return out


def _view_stats(spec: dict, data: dict, base: dict | None) -> dict | None:
    arr = data["arrays"]
    if spec["fig"] == "grid_summary":
        return TB.summary(data, zones(data))
    if spec["fig"] == "property_stats":
        return TB.property_stats(data, region_keywords(data), spec.get("by"), spec["weight"])
    if spec["fig"] == "revision_compare":
        return RV.compare(data, base, sorted(set(region_keywords(data)) | set(region_keywords(base))))
    if spec["fig"] == "diff_map" and base is not None:
        return diff_stats(spec, data, base)
    if spec["fig"] == "cells":
        return {**TB.cells(data, spec["offset"], spec["limit"]), **({"cell": spec["cell"]} if "cell" in spec else {})}
    if spec["fig"] == "grid_quality":
        return GQ.stats(data, spec["metric"])
    if spec["fig"] == "profile":
        return {**PR.column(data, spec["kw"], *spec["column"]), "well": spec.get("well")}
    if spec["fig"] == "volumes":
        t = VOL.table(data, spec["by"], zones(data))
        if spec.get("base_version_id") is not None and base is not None:
            t["base"] = VOL.table(base, spec["by"], zones(base))
            t["compare"] = VOL.compare(t, t["base"])
        return t
    if spec["fig"] == "distributions":
        kw = spec["kw"]
        return {"kw": kw, "weight": spec["weight"], "log": spec["log"],
                "stats": D.stats(arr[kw], data, spec["weight"], spec["log"], kw),
                "bins": D.histogram(data, kw, spec["weight"], spec["log"], gq.reservoir_logs(data))}
    if spec["fig"] == "poroperm":
        c = {k: v for k, v in D.crossplot_cells(data).items() if k != "index"}
        return {"cells": c, "stats": {"PORO": D.stats(arr["PORO"], data, "cells", False, "PORO"),
                                      "PERMX": D.stats(arr["PERMX"], data, "cells", True, "PERMX")}}
    return None


def locate(spec: dict, data: dict, role: str | None, point: dict) -> dict:
    """The anchor for a click: role is the clicked trace's meta.role, point has x, y and text (plotly's)."""
    x, y, text = point.get("x"), point.get("y"), point.get("text")
    fig = spec["fig"]
    if role == "filtered_out":                  # #520 D3: a left-out cell is still a cell of the picture
        role = {"layer_map": "layer", "section": "section"}.get(fig)
    if role == "activity_changed":              # #524 D4: a cell (or zone column) active in one version only
        role = "layer" if fig == "diff_map" else None
    if role == "pins" and text:
        return {"comment": int(str(text).lstrip("#"))}
    if role in ("wells", "tops") and text:
        return {"well": str(text), **({"surface": point["surface"]} if role == "tops" and point.get("surface") else {})}
    if role == "surface" and x is not None:
        i, j = _xy_to_ij(data, x, y)
        return {"surface": point.get("surface"), "column": [i + 1, j + 1]}
    if role == "layer" and x is not None and spec.get("axes") == "map":     # #540 D5: the cell under the point
        hit = SEC.cell_at_map(data, spec["layer"], _map_draw(data, spec), x, y)
        if hit is None:
            return {}
        return {"cell": [hit[0] + 1, hit[1] + 1, spec["layer"]], "kw": spec["kw"]}
    if role == "layer" and x is not None:
        i, j = _xy_to_ij(data, x, y)
        if "layer" not in spec:      # a zone-mean difference map: the column in that zone
            return {"column": [i + 1, j + 1], "zone": spec["zone"], "kw": spec["kw"]}
        a = {"cell": [i + 1, j + 1, spec["layer"]], "kw": spec["kw"]}
        w = _well_at(data, i, j)
        return {**a, "well": w} if w else a
    if role == "section" and x is not None and SEC.by_depth(data):     # #535: the column and the cell at that depth
        si, sj = _section_ij(data, spec)
        c = SEC.columns(data, spec["along"], si, sj)
        col = SEC.column_at(c, x)
        i, j = (col, sj) if spec["along"] == "x" else (si, col)
        k = SEC.layer_at(c, col, float(y))
        if k is None:
            return {"column": [i + 1, j + 1]}
        return {"cell": [i + 1, j + 1, k + 1], "kw": spec["kw"]}
    if role == "section" and x is not None:
        si, sj = _section_ij(data, spec)
        xs, ys = centres(data)
        if spec["along"] == "x":
            i, j = _xy_to_ij(data, x, ys[sj])
        else:
            i, j = _xy_to_ij(data, xs[si], x)
        if data["layer_depths"] is None:             # by layer index
            k = int(round(float(y))) - 1
        else:
            k = int(np.searchsorted(data["layer_depths"][:, j, i], float(y), side="right")) - 1
        if not 0 <= k < data["nz"]:
            return {"column": [i + 1, j + 1]}
        a = {"cell": [i + 1, j + 1, k + 1], "kw": spec["kw"]}
        w = _well_at(data, i, j)
        return {**a, "well": w} if w else a
    if role == "well_track" and y is not None:
        wc = gq.well_cells(data).set_index("well_name")
        i, j = int(wc.loc[spec["well"], "i"]), int(wc.loc[spec["well"], "j"])
        k = int(np.searchsorted(data["layer_depths"][:, j, i], float(y), side="right")) - 1
        a = {"well": spec["well"], "kw": point.get("kw", "PORO")}
        return {**a, "layer": k + 1} if 0 <= k < data["nz"] else a
    if role == "profile" and y is not None:      # #509: the layer of the column at the clicked depth
        i, j = spec["column"]
        k = PR.layer_at(data, i, j, float(y))
        a = {"cell": [i, j, k], "kw": spec["kw"]} if k else {"column": [i, j]}
        w = _well_at(data, i - 1, j - 1)
        return {**a, "well": w} if w else a
    if role == "at_wells" and text:
        w, _, lay = str(text).rpartition(" L")
        return {"well": w, "layer": int(lay)} if lay.isdigit() else {"well": str(text)}
    if role == "volumes" and text is not None:     # a volume bar (#504): its layer or zone; a region has no anchor
        if spec["by"] == "layer" and str(text).isdigit() and 1 <= int(text) <= data["nz"]:
            return {"layer": int(text)}
        if spec["by"] == "zone" and str(text) in [z["zone"] for z in zones(data)]:
            return {"zone": str(text)}
        return {}
    if role == "cells" and fig == "poroperm":      # a crossplot point (#502): Core's own "i,j,k", checked
        return _crossplot_cell(data, text, x, y)
    if fig == "well":
        return {"well": spec["well"]}
    return {}


def _crossplot_cell(data: dict, text, x, y) -> dict:
    """The cell of a crossplot point: its text is the "i,j,k" Core drew, and the click's x, y must be that cell's
    PORO and PERMX on this revision, so a stale or edited point never pins another cell."""
    parts = str(text or "").split(",")
    if len(parts) != 3 or not all(p.strip().isdigit() for p in parts):
        raise ToolError(INVALID_INPUT, f"locate: a crossplot point's text is its cell i,j,k, not {text!r}")
    i, j, k = (int(p) for p in parts)
    if not (1 <= i <= data["nx"] and 1 <= j <= data["ny"] and 1 <= k <= data["nz"]):
        raise ToolError(INVALID_INPUT, f"locate: cell {i},{j},{k} is outside the grid {data['nx']}x{data['ny']}x{data['nz']}")
    arr = data["arrays"]
    try:
        same = float(x) == float(arr["PORO"][k - 1, j - 1, i - 1]) and float(y) == float(arr["PERMX"][k - 1, j - 1, i - 1])
    except (TypeError, ValueError):
        same = False
    if not same:
        raise ToolError(INVALID_INPUT, f"locate: the point does not match this revision (cell {i},{j},{k} has PORO "
                                       f"{arr['PORO'][k - 1, j - 1, i - 1]:.6g}, PERMX {arr['PERMX'][k - 1, j - 1, i - 1]:.6g})")
    return {"cell": [i, j, k], "kw": "PERMX"}


# ---------------------------------------------------------------- what an anchor or a view points at (for the agent)
def _r(v, n=4):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return v
    return None if not np.isfinite(v) else float(f"{v:.{n}g}")


def describe(anchor: dict, data: dict) -> dict:
    """The model's values at an anchor, so the agent can reason about the place the engineer pointed at."""
    a, out = anchor or {}, {"label": label(anchor)}
    arr, ld = data["arrays"], data["layer_depths"]
    wc = gq.well_cells(data).set_index("well_name")
    if "cell" in a:
        i, j, k = (c - 1 for c in a["cell"])
        if not (i < data["nx"] and j < data["ny"] and k < data["nz"]):
            raise ToolError(INVALID_INPUT, f"anchor cell {a['cell']} is outside the grid {data['nx']}x{data['ny']}x{data['nz']}")
        xs, ys = centres(data)
        d = np.hypot(wc["x"] - xs[i], wc["y"] - ys[j]) if len(wc) else None
        out["cell"] = {"ijk": a["cell"], "x": _r(xs[i], 7), "y": _r(ys[j], 7), "zone": zone_of(data, k + 1),
                       "top_tvd": _r(ld[k, j, i], 6) if ld is not None else None,
                       "base_tvd": _r(ld[k + 1, j, i], 6) if ld is not None else None,
                       "values": {kw: _r(arr[kw][k, j, i]) for kw in data["keywords"]},
                       **({"active": bool(arr["ACTNUM"][k, j, i] > 0)} if "ACTNUM" in arr else {})}
        if d is not None:
            out["cell"]["nearest_well"] = {"well": str(d.idxmin()), "distance_m": _r(d.min())}
        lay = data["arrays"][a.get("kw", "PORO")][k] if a.get("kw", "PORO") in arr else None
        if lay is not None:
            out["cell"]["layer_range"] = {"kw": a.get("kw", "PORO"), "min": _r(lay.min()), "mean": _r(lay.mean()),
                                          "max": _r(lay.max())}
    if "well" in a and str(a["well"]) in wc.index:
        w = str(a["well"])
        aw = gq.at_wells(data)
        aw = aw[aw["well_name"].astype(str) == w] if len(aw) else aw
        if "layer" in a and len(aw):
            aw = aw[aw["layer"] == int(a["layer"])]
        cols = ["layer", "phi_log", "phi_model", "perm_log", "perm_model", "ntg_log", "ntg_model"]
        out["well"] = {"well": w, "column": [int(wc.loc[w, "i"]) + 1, int(wc.loc[w, "j"]) + 1],
                       "at_layers": [{c: _r(r[c]) if c != "layer" else int(r[c]) for c in cols} for _, r in aw.iterrows()]}
        mf = gq.tops_misfit(data)
        mf = mf[mf["well_name"].astype(str) == w]
        if "surface" in a:
            mf = mf[mf["surface"] == a["surface"]]
        out["well"]["tops_misfit_m"] = {r["surface"]: _r(r["misfit"]) for _, r in mf.iterrows()}
    if "layer" in a and "cell" not in a:
        k = int(a["layer"]) - 1
        out["layer"] = {"layer": k + 1, "zone": zone_of(data, k + 1),
                        "stats": {kw: {"min": _r(arr[kw][k].min()), "mean": _r(arr[kw][k].mean()),
                                       "max": _r(arr[kw][k].max())} for kw in data["keywords"]}}
    if "zone" in a:
        z = next((z for z in zones(data) if z["zone"] == a["zone"]), None)
        if z:
            ks = slice(z["first"] - 1, z["last"])
            out["zone"] = {**z, "mean": {kw: _r(arr[kw][ks].mean()) for kw in data["keywords"]}}
    if "surface" in a:
        mf = gq.tops_misfit(data)
        mf = mf[mf["surface"] == a["surface"]]
        out["surface"] = {"surface": a["surface"], "misfit_m": {str(r["well_name"]): _r(r["misfit"]) for _, r in mf.iterrows()}}
        if "column" in a:
            ci, cj = a["column"][0] - 1, a["column"][1] - 1
            out["surface"]["tvd_at_column"] = _r(ld[gq.zone_index(data)[a["surface"]], cj, ci], 6)
    if "finding" in a:
        out["finding"] = next((f for f in data["findings"] if f"{f['area']}: {f['check']}" == a["finding"]), None)
    return out


def summarize(spec: dict, data: dict, base: dict | None = None) -> dict:
    """In words and numbers, what a view shows (the agent can't see the picture)."""
    f, arr = spec["fig"], data["arrays"]
    out = {"view": spec}
    if spec.get("filter"):                         # #514: said once, whatever the view
        out["filter"] = filter_summary(spec, filtered(spec, data))
    if f == "layer_map":
        lay = layer_values(data, spec["kw"])[spec["layer"] - 1]
        out["shows"] = f"{spec['kw']} map of layer {spec['layer']} (zone {zone_of(data, spec['layer'])})"
        if spec.get("axes") == "map":
            out["shows"] += ", in map coordinates (each cell's top face)"
        out["range"] = {"min": _r(lay.min()), "mean": _r(lay.mean()), "max": _r(lay.max())}
        wc = gq.well_cells(data)
        out["at_wells"] = {str(r.well_name): _r(lay[r.j, r.i]) for r in wc.itertuples()}
        if spec["kw"] in region_keywords(data):     # #504: active cells per region ID on the layer
            act = D.active(data)[spec["layer"] - 1]
            ids, n = np.unique(lay[act & np.isfinite(lay)], return_counts=True)
            out["regions"] = {f"{v:g}": int(c) for v, c in zip(ids, n)}
        out.update(picture_facts(spec, data))
    elif f == "section":
        i, j = _section_ij(data, spec)
        sl = arr[spec["kw"]][:, j, :] if spec["along"] == "x" else arr[spec["kw"]][:, :, i]
        out["basis"] = "by depth from the model's layer depths" if data["layer_depths"] is not None else None
        out.update(picture_facts(spec, data))
        out["shows"] = (f"{spec['kw']} section along {spec['along']} through "
                        f"{spec.get('well') or f'cell {i + 1},{j + 1}'} ({'row j' if spec['along'] == 'x' else 'column i'} "
                        f"{(j if spec['along'] == 'x' else i) + 1})")
        out["range"] = {"min": _r(sl.min()), "mean": _r(sl.mean()), "max": _r(sl.max())}
        out["by_layer_mean"] = [_r(v) for v in sl.mean(axis=1)]
    elif f == "well":
        out["shows"] = f"well {spec['well']}: logs, upscaled values per layer and the model column"
        out.update(describe({"well": spec["well"]}, data))
    elif f == "surfaces":
        mf = gq.tops_misfit(data)
        out["shows"] = "surface depth maps with the well tops"
        out["misfit_m"] = {s: {str(r["well_name"]): _r(r["misfit"]) for _, r in mf[mf["surface"] == s].iterrows()}
                           for s in data["spec"]["surfaces"]}
    elif f == "at_wells":
        aw = gq.at_wells(data)
        out["shows"] = "model porosity against the upscaled logs at each well and layer, and leave-one-well-out"
        out["rms_d_phi"] = _r(np.sqrt((aw["d_phi"] ** 2).mean())) if len(aw) else None
        out["worst"] = [{"well": str(r.well_name), "layer": int(r.layer), "d_phi": _r(r.d_phi)}
                        for r in aw.reindex(aw["d_phi"].abs().sort_values(ascending=False).index).head(5).itertuples()] if len(aw) else []
    elif f == "distributions":
        st = view_stats(spec, data)["stats"]
        out["shows"] = (f"{spec['kw']} histogram of the active cells with a value, "
                        f"{'pore-volume weighted' if spec['weight'] == 'pore_volume' else 'by cell'}"
                        + (" (log10)" if spec["log"] else "") + ("; log samples alongside" if spec["kw"] in D.SAMPLE_COLUMNS else ""))
        out["stats"] = st
        if spec["kw"] == "PORO":                   # kept for older callers, now over the active cells with a value
            out["model_mean_phi"] = _r(st.get("mean")) if st.get("count") else None
    elif f == "diff_map":
        out["shows"] = (f"{spec['kw']} difference, this version minus version id {spec['base_version_id']}, "
                        + (f"layer {spec['layer']}" if "layer" in spec else f"zone {spec['zone']} mean"))
        if base is not None:
            d = diff_values(spec, data, base)
            st = diff_stats(spec, data, base)                         # #524 D4: over the places compared
            out.update(range=st["range"], changed=st["changed"], activity_changed=st["activity_changed"],
                       basis=st["basis"])
            wc = gq.well_cells(data)
            out["at_wells"] = {str(r.well_name): _r(d[r.j, r.i]) for r in wc.itertuples()}
    elif f == "profile":
        t = view_stats(spec, data)
        out["shows"] = (f"{spec['kw']} down column ({spec['column'][0]}, {spec['column'][1]})"
                        + (f" at well {spec['well']}" if spec.get("well") else "") + ", depth increasing downward")
        out.update(counts=t["counts"], unit=t["unit"], rows=t["rows"], transitions=t["transitions"],
                   outside_qc_limits=t["outside_qc_limits"])
    elif f == "property_stats":
        t = view_stats(spec, data)
        out["shows"] = (f"statistics of every property over the active cells with a value"
                        + (f", by {spec['by']} ID" if spec.get("by") else "")
                        + f", {'pore-volume weighted' if spec['weight'] == 'pore_volume' else 'by cell'}")
        out.update(t)
    elif f == "revision_compare":
        t = view_stats(spec, data, base)
        out["shows"] = (f"each property of this version against version id {spec['base_version_id']}, cell for cell "
                        "over the cells active in both: changed cells and the change's range")
        out.update(t)
    elif f == "grid_summary":
        out["shows"] = "the grid summary: revision, dimensions, active cells, units, coordinates and property sources"
        out["rows"] = view_stats(spec, data)["rows"]
    elif f == "cells":
        t = view_stats(spec, data)
        out["shows"] = (f"cells {t['offset'] + 1}-{t['offset'] + len(t['rows'])} of {t['total']:,} in global-index "
                        "order, with their indices, depth, volumes and property values")
        out.update(t)
    elif f == "grid_quality":
        out["shows"] = f"histogram of the active cells' {GQ.LABELS[spec['metric']]}, with the geometry flags"
        out.update(view_stats(spec, data))
    elif f == "volumes":
        t = view_stats(spec, data, base)
        out["shows"] = (f"bulk, net rock and pore volume of the active cells by {spec['by']}"
                        + (f", this version minus version id {spec['base_version_id']}" if "compare" in t else ""))
        out.update(t)
    else:
        vs = view_stats(spec, data)
        out["shows"] = ("porosity against permeability (log) over the active cells with both values"
                        + (f", coloured by {spec['color_by']}" if spec.get("color_by") else "")
                        + ": model cells, log samples and upscaled values")
        out.update(vs)
    return out


# ---------------------------------------------------------------- the version diff (arsnt/reviews.py interface)
ANCHOR_KEYS_DOC = ANCHOR_KEYS


def metrics(data: dict) -> dict:
    from .review_diff import metrics as m
    return m(data)


def comparable(new: dict, old: dict):
    from .review_diff import comparable as c
    return c(new, old)


def diff_extra(new: dict, old: dict) -> dict:
    return {"keywords": sorted(set(new["keywords"]) & set(old["keywords"])), "zones": [z["zone"] for z in zones(new)],
            "nz": new["nz"]}


def view_args(data: dict) -> dict:
    """Geo's controls are the page's own (geo was first); the generic controls are for res and well."""
    return {}
