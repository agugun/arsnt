"""Vertical property profiles down a cell column of a geo version (#509; G06 and rule Geo.PROP of
agugun/arsnt-studio#98).

A profile is one property keyword down the cells (i, j, k = 1..nz) of one column, against depth increasing
downward (D2 on #509: along the column's k index, no well-trajectory interpolation). Each cell's top and base are
the mean depths of its top and bottom faces from the geometry Core already uses (arsnt.geo.grid_quality, #506).

Cells are told apart, never drawn as values they aren't:
  value     an active cell with a finite value: a step over its depth range
  inactive  ACTNUM 0: a grey band over its depth range, no value drawn
  missing   an active cell without a finite value: a marked band, counted
  pinched   a cell thinner than the import QC's THIN_M: a line at its depth, listed
Layer transitions (D3): the change in value across each boundary between two cells with values is listed, never
flagged; only the property's existing QC limits (arsnt.geo.distributions.qc_limits) count cells.
"""
from __future__ import annotations

import numpy as np

from ..notebooks import geo_import_qc_lib as iq
from . import distributions as D
from . import grid_quality as GQ
from . import volumes as VOL

SAMPLE_COLUMNS = {"PORO": "phi", "PERMX": "perm"}           # log samples a property is compared with (#500)
UPSCALED_COLUMNS = {"PORO": "phi", "PERMX": "perm", "NTG": "ntg"}
INACTIVE_FILL, MISSING_FILL = "rgba(128,128,128,0.25)", "rgba(214,39,40,0.18)"
LEFT_OUT_FILL = "rgba(150,150,150,0.12)"       # #520 D2: an active cell the cell filter leaves out, outlined dotted
DEPTH_BASIS = "mean depth of each cell's top and bottom face, down column (i, j) by k; the column's drift is not drawn"


def cell_state(active: bool, value: float) -> str:
    if not active:
        return "inactive"
    if not np.isfinite(value):
        return "missing"
    return "value"


def column(data: dict, kw: str, i: int, j: int) -> dict:
    """The profile's numbers for column (i, j), 1-based: one row per layer, the transitions and the counts."""
    g = GQ.geometry(data)
    a = np.asarray(data["arrays"][kw], dtype=float)[:, j - 1, i - 1]
    act = GQ.active({**data, VOL.FILTER_MASK: None})[:, j - 1, i - 1]    # activity itself, whatever the filter
    filt = data.get(VOL.FILTER_MASK) is not None
    kept = VOL.cells_kept(data)[:, j - 1, i - 1]
    top, base = g["top"][:, j - 1, i - 1], g["base"][:, j - 1, i - 1]
    dz = g["dz"][:, j - 1, i - 1]
    rows = []
    for k in range(data["nz"]):
        v = float(a[k])
        st = cell_state(bool(act[k]), v)
        if st != "inactive" and not kept[k]:       # #520: an active cell the cell filter leaves out
            st = "left_out"
        rows.append({"layer": k + 1, "top": float(top[k]), "base": float(base[k]), "thickness": float(dz[k]),
                     "active": bool(act[k]), "state": st, "pinched": bool(abs(dz[k]) < iq.THIN_M),
                     "value": v if np.isfinite(v) else None, **({"passes_filter": bool(kept[k])} if filt else {})})
    transitions = []
    for up, down in zip(rows[:-1], rows[1:]):
        both = up["state"] == "value" and down["state"] == "value"
        transitions.append({"between": [up["layer"], down["layer"]], "depth": down["top"],
                            "change": (down["value"] - up["value"]) if both else None,
                            **({} if both else {"why": "a cell left out by the cell filter on either side"
                                                if "left_out" in (up["state"], down["state"]) else
                                                "a cell without a value on either side"})})
    lims = D.qc_limits(kw)
    vals = np.array([r["value"] if r["value"] is not None else np.nan for r in rows])
    finite = np.isfinite(vals)
    outside = [{"limit": L["limit"], "layers": [r["layer"] for r, hit in zip(
        rows, act & kept & finite & L["test"](np.where(finite, vals, 0.0))) if hit]} for L in lims]
    count = {s: sum(r["state"] == s for r in rows) for s in ("value", "inactive", "missing", "left_out")}
    return {"kw": kw, "column": [i, j], "unit": GQ.length_unit(data), "depth_basis": DEPTH_BASIS, "rows": rows,
            "transitions": transitions,
            "counts": {"active_with_value": count["value"], "inactive": count["inactive"], "missing": count["missing"],
                       "pinched": sum(r["pinched"] for r in rows), **({"left_out": count["left_out"]} if filt else {})},
            "outside_qc_limits": outside}


def figure(spec: dict, data: dict, zone_tops: dict | None = None, logs=None, upscaled=None):
    """The profile figure: steps for cells with values (role "profile"), bands for inactive and missing cells, lines
    for layer boundaries, pinched cells and zone tops; at a well, its log samples and upscaled values."""
    import plotly.graph_objects as go

    from ..notebooks import geo_qc_lib as gq
    kw, (i, j) = spec["kw"], spec["column"]
    t = column(data, kw, i, j)
    log = spec.get("log", False)
    region = kw in D.REGION_KEYWORDS
    xs, ys, cd = [], [], []
    for r in t["rows"]:
        if r["state"] == "value" and not (log and r["value"] <= 0):
            xs += [r["value"], r["value"], None]
            ys += [r["top"], r["base"], None]
            cd += [r["layer"], r["layer"], None]
    unit = t["unit"]
    depth = f"TVD ({unit})" if unit else "TVD (unit not recorded)"
    fig = go.Figure(go.Scatter(x=xs, y=ys, customdata=cd, mode="lines", name=f"{kw} model cells",
                               line=dict(color="#1f77b4", width=2, shape="linear"), meta={"role": "profile", "kw": kw},
                               hovertemplate=f"{kw} %{{x:.4g}}<br>layer %{{customdata}}<br>%{{y:.2f}}"
                                             f"{' ' + unit if unit else ''}<extra></extra>"))
    shapes = []
    for r in t["rows"]:
        lo, hi = sorted((r["top"], r["base"]))
        if r["state"] in ("inactive", "missing") and hi > lo:
            shapes.append(dict(type="rect", xref="paper", x0=0, x1=1, y0=lo, y1=hi, line=dict(width=0),
                               fillcolor=INACTIVE_FILL if r["state"] == "inactive" else MISSING_FILL,
                               name=f"layer {r['layer']} {r['state']}"))
        if r["state"] == "left_out" and hi > lo:          # #520 D2: the cell filter's, unlike inactive or missing
            shapes.append(dict(type="rect", xref="paper", x0=0, x1=1, y0=lo, y1=hi, fillcolor=LEFT_OUT_FILL,
                               line=dict(color="rgba(90,90,90,0.6)", width=0.8, dash="dot"),
                               name=f"layer {r['layer']} left out by the cell filter"))
        if r["pinched"]:
            shapes.append(dict(type="line", xref="paper", x0=0, x1=1, y0=r["top"], y1=r["top"],
                               line=dict(color="#9467bd", width=1, dash="dot"), name=f"layer {r['layer']} pinched"))
    for r in t["rows"][1:]:
        shapes.append(dict(type="line", xref="paper", x0=0, x1=1, y0=r["top"], y1=r["top"],
                           line=dict(color="rgba(0,0,0,0.25)", width=0.6), name=f"top of layer {r['layer']}"))
    fig.update_layout(shapes=shapes)
    for name_, k in (zone_tops or {}).items():
        if 0 <= k < len(t["rows"]):
            y = t["rows"][k]["top"]
        elif k == len(t["rows"]) and t["rows"]:
            y = t["rows"][-1]["base"]
        else:
            continue
        fig.add_hline(y=y, line=dict(color="black", width=0.8, dash="dot"), annotation_text=name_,
                      annotation_position="right")
    col = SAMPLE_COLUMNS.get(kw)
    if logs is not None and col in logs and logs[col].notna().any():
        lg = logs.sort_values("tvd")
        fig.add_trace(go.Scatter(x=lg[col], y=lg["tvd"], mode="lines", line=dict(color="#bbb", width=1),
                                 name="log samples", meta={"role": "skip"}))
    ucol = UPSCALED_COLUMNS.get(kw)
    if upscaled is not None and ucol in upscaled and len(upscaled):
        mid = {r["layer"]: 0.5 * (r["top"] + r["base"]) for r in t["rows"]}
        fig.add_trace(go.Scatter(x=upscaled[ucol], y=[mid.get(int(k)) for k in upscaled["layer"]], mode="markers",
                                 marker=dict(color="#d62728", size=7, symbol="diamond"), name="upscaled",
                                 meta={"role": "skip"}))
    c = t["counts"]
    note = (f"{c['active_with_value']} cells with a value, {c['inactive']} inactive, {c['missing']} missing, "
            f"{c['pinched']} pinched" + (f", {c['left_out']} left out by the filter" if "left_out" in c else ""))
    where = f"well {spec['well']}, " if spec.get("well") else ""
    fig.update_layout(**{**gq.LAYOUT, "height": 520},
                      title=f"{kw} profile, {where}column ({i}, {j})<br><sup>{note}</sup>")
    fig.update_yaxes(autorange="reversed", title=depth)
    fig.update_xaxes(title=("log10 axis, " if log else "") + kw, type="log" if log and not region else None)
    return fig


def layer_at(data: dict, i: int, j: int, depth: float) -> int | None:
    """The 1-based layer of column (i, j) whose depth range holds depth, or None. Where cells overlap (an inverted
    cell), the first one down the column."""
    g = GQ.geometry(data)
    top, base = g["top"][:, j - 1, i - 1], g["base"][:, j - 1, i - 1]
    for k in range(data["nz"]):
        lo, hi = sorted((float(top[k]), float(base[k])))
        if lo <= depth <= hi and hi > lo:
            return k + 1
    return None
