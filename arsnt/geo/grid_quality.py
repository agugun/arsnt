"""Grid quality distributions, geometry flags and geometry layer maps of a geo version (#506; G09 and rule Geo.GRID
of agugun/arsnt-studio#98).

Cell geometry, from the geometry Core already uses:
  imported grid  the registered corner-point grid file (sha256-checked when read), through the import QC's own
                 cell_geometry: DX, DY, DZ (bottom minus top, signed), centre depth, bulk (CornerGrid.volumes)
  built model    its layer depths and regular areal grid: DX and DY constant, DZ = layer thickness, bulk from
                 arsnt.geo.volumes (#504)
A version without a cell geometry in the review data (a deck-only grid without a corner-point file) has none.

Ratios (D1 on #506), by cell, with no limit and no flag:
  aspect_hv       max(DX, DY) / |DZ|; undefined where |DZ| < THIN_M (counted as undefined, never as infinite)
  aspect_lateral  max(DX, DY) / min(DX, DY); undefined where min(DX, DY) <= 0
No skewness (D2): Core has no agreed measure.

Flags reuse limits Core already has, with the cells listed as #497 lists them:
  nonpositive_volume  active cells with bulk <= 0 (CornerGrid's hexahedron volume is unsigned, so on an imported
                      grid this is zero volume; an inverted cell is flagged as inverted)
  inverted            active cells with DZ below 0, as the import QC's "Layers increase with depth (k down)"
  collapsed           active cells with |DZ| < THIN_M, as the import QC's "No collapsed active cells"
  inactive_pinched    inactive cells with |DZ| < THIN_M: pinched out or intentionally inactive, never invalid
  below_pinch         active cells thinner than the version's PINCH threshold, where it records one (D3)
  below_minpv         active cells whose pore volume (#504) is below the version's MINPV, where it records one (D3)
The last two are information (cells Flow will pinch out or deactivate), never a QC finding.
"""
from __future__ import annotations

import numpy as np

from ..notebooks import geo_import_qc_lib as iq
from ..notebooks.qc_lib import cells_affected
from . import volumes as VOL

METRICS = ("bulk_volume", "dx", "dy", "dz", "depth", "aspect_hv", "aspect_lateral")
GEOMETRY_KEYWORDS = ("DZ", "DEPTH", "BULK_VOLUME", "ACTIVE")
LABELS = {"bulk_volume": "bulk volume", "dx": "DX", "dy": "DY", "dz": "DZ (thickness)", "depth": "cell centre depth",
          "aspect_hv": "aspect ratio max(DX, DY) / |DZ|", "aspect_lateral": "lateral aspect ratio max(DX, DY) / min(DX, DY)"}
INVERTED = -1e-6                 # the import QC's own test for an inverted cell (thickness below this)


def active(data: dict) -> np.ndarray:
    """Active cells among those a view works over (VOL.active: every cell, or a review cell filter's, #514)."""
    return VOL.active(data)


def geometry(data: dict) -> dict | None:
    """Per cell [k, j, i]: dx, dy, dz, depth, bulk_volume, aspect_hv, aspect_lateral, and the mean top and base depth
    (#509); None without a geometry. Read once and kept on data."""
    if "_geometry" in data:
        return data["_geometry"]
    shape = (data["nz"], data["ny"], data["nx"])
    g = None
    if data.get("layer_depths") is not None and data.get("areal"):
        ld = np.asarray(data["layer_depths"], dtype=float)
        a = data["areal"]
        g = {"dx": np.full(shape, float(a["dx"])), "dy": np.full(shape, float(a["dy"])), "dz": ld[1:] - ld[:-1],
             "depth": 0.5 * (ld[1:] + ld[:-1]), "bulk_volume": VOL.cell_bulk(data), "top": ld[:-1], "base": ld[1:]}
    else:
        m = VOL.cell_geometry(data)                          # #544: shared with sections and maps
        if m is not None:
            g = {"dx": m["dx"], "dy": m["dy"], "dz": m["thickness"], "depth": m["depth"], "bulk_volume": m["bulk"],
                 "top": m["top"], "base": m["bottom"]}
    if g is not None and any(np.shape(v) != shape for v in g.values()):
        g = None
    if g is not None:
        big, small = np.maximum(g["dx"], g["dy"]), np.minimum(g["dx"], g["dy"])
        thin = np.abs(g["dz"]) < iq.THIN_M
        with np.errstate(divide="ignore", invalid="ignore"):
            g["aspect_hv"] = np.where(thin, np.nan, big / np.abs(g["dz"]))
            g["aspect_lateral"] = np.where(small > 0, big / small, np.nan)
    data["_geometry"] = g
    return g


def length_unit(data: dict) -> str | None:
    """The version's length unit (m or ft); None where its unit system isn't recorded."""
    from ..notebooks.geo_qc_lib import length_unit as unit
    return unit(data)


def units(data: dict) -> dict | None:
    """Units of each metric from the version's unit system (ratios have none); None where it isn't recorded."""
    u = VOL.units(data)
    if u is None:
        return None
    length = length_unit(data)
    return {"bulk_volume": u["bulk"], "dx": length, "dy": length, "dz": length, "depth": length,
            "aspect_hv": None, "aspect_lateral": None}


def _flag(name: str, label: str, mask: np.ndarray, info: bool = False) -> dict:
    return {"flag": name, "label": label, "count": int(mask.sum()), "cells": cells_affected(mask),
            **({"information": True} if info else {})}


def flags(data: dict) -> list[dict]:
    """The geometry flags of the version (module docstring), each with its count and cells."""
    g = geometry(data)
    act = active(data)
    unit = (units(data) or {}).get("dz") or "grid length unit"
    thin = np.abs(g["dz"]) < iq.THIN_M
    out = [_flag("nonpositive_volume", "active cells with bulk volume at or below 0", act & ~(g["bulk_volume"] > 0)),
           _flag("inverted", "active cells with DZ below 0 (check 'Layers increase with depth (k down)')",
                 act & (g["dz"] < INVERTED)),
           _flag("collapsed", f"active cells thinner than {iq.THIN_M} {unit} (check 'No collapsed active cells')",
                 act & thin),
           _flag("inactive_pinched", f"inactive cells thinner than {iq.THIN_M} {unit}: pinched out or intentionally "
                                     "inactive, not invalid", VOL.inactive(data) & thin)]
    h = data.get("header") or {}
    if h.get("pinch_threshold") is not None:
        p = float(h["pinch_threshold"])
        out.append(_flag("below_pinch", f"active cells thinner than the version's PINCH threshold {p:g} {unit}: "
                                        "Flow pinches them out", act & (np.abs(g["dz"]) < p), info=True))
    if h.get("minpv") is not None and "PORO" in data["arrays"]:
        mv = float(h["minpv"])
        pv = VOL.cell_volumes(g["bulk_volume"], data["arrays"]["PORO"], data["arrays"].get("NTG"))["pore"]
        out.append(_flag("below_minpv", f"active cells with pore volume below the version's MINPV {mv:g}: Flow "
                                        "deactivates them", act & np.isfinite(pv) & (pv < mv), info=True))
    return out


def stats(data: dict, metric: str) -> dict:
    """Counts and statistics of a metric over the active cells (#500's by-cell statistics), its bins and the flags."""
    from . import distributions as D
    g = geometry(data)
    v = np.asarray(g[metric], dtype=float)
    st = D.stats(v, data, "cells", False)
    if metric.startswith("aspect"):
        st["undefined"] = st.pop("missing")       # a ratio with no defined value (module docstring), not a gap
    use = active(data) & np.isfinite(v)
    x = v[use]
    edges = np.histogram_bin_edges(x, bins="sturges") if x.size else np.array([])
    counts = np.histogram(x, edges)[0] if x.size else np.array([])
    return {"metric": metric, "label": LABELS[metric], "unit": (units(data) or {}).get(metric),
            "units_recorded": units(data) is not None, "stats": st,
            "bins": {"edges": [float(e) for e in edges], "counts": [int(c) for c in counts]}, "flags": flags(data)}


def layer_values(data: dict, kw: str) -> np.ndarray:
    """A geometry keyword's values [k, j, i] for a layer map: DZ, DEPTH, BULK_VOLUME, or ACTIVE (1 active, 0 not)."""
    if kw == "ACTIVE":
        return active(data).astype(float)
    return np.asarray(geometry(data)[{"DZ": "dz", "DEPTH": "depth", "BULK_VOLUME": "bulk_volume"}[kw]], dtype=float)
