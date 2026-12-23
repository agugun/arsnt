"""Property distributions and statistics of a geo version's cells (#500; G04/G05 and rule Geo.DIST of
agugun/arsnt-studio#98).

Which cells: active cells (ACTNUM > 0, or every cell where the version has no ACTNUM) with a finite value. Inactive
cells and active cells with no value (NaN) are counted, never folded into the statistics. On a log axis a value <= 0
can't be drawn: it stays in the statistics and is counted as left off the axis.

Weights (D2): "cells" (each cell counts once) or "pore_volume", the cell pore volume Core's geo QC already computes for
its volume check (`geo_qc_lib.cell_pore_volume`: thickness x dx x dy x PORO x NTG). Only stated, positive, finite
weights are used: a cell whose weight isn't is counted and left out. A version without cell geometry in the review
data (an imported or deck-only grid) has no "pore_volume" weight.

Percentiles (D1, as the owner settled it on #500): P10, P50 and P90, where Pn is the value below which n % of the
weight lies (P10 is the low end). By cell: numpy.percentile's default, linear interpolation between sorted values.
Pore-volume weighted: numpy.percentile's "inverted_cdf", the only method numpy supports with weights (no
interpolation: a percentile is a cell's value; the same as repeating each value by its weight, and independent of
the volume unit). The output names the method. std is the weighted population standard deviation (ddof 0).

Outliers (D3): no new rule. A property that an existing QC check limits (PORO, PERMX, NTG) reports the active cells
outside that check's limits, from the constants the check itself uses; any other property reports none.
"""
from __future__ import annotations

import numpy as np

from ..notebooks import geo_import_qc_lib as iq
from ..notebooks import geo_qc_lib as gq

WEIGHTS = ("cells", "pore_volume")
LOG_KEYWORDS = ("PERMX", "PERMY", "PERMZ")
PERCENTILES = (10, 50, 90)
CROSSPLOT_CAP = 4000                        # points drawn in the crossplot: a drawing limit, as before #500
REGION_KEYWORDS = ("SATNUM", "PVTNUM", "EQLNUM", "FIPNUM", "ROCKNUM", "MULTNUM", "FACIES")


def active(data: dict) -> np.ndarray:
    arr = data["arrays"]
    shape = (data["nz"], data["ny"], data["nx"])
    return np.asarray(arr["ACTNUM"]) > 0 if "ACTNUM" in arr else np.ones(shape, dtype=bool)


def weights_available(data: dict) -> list[str]:
    """The weights this version can give: pore volume needs layer depths and an areal grid."""
    ok = data.get("layer_depths") is not None and data.get("areal") and "PORO" in data["arrays"]
    return list(WEIGHTS) if ok else ["cells"]


def color_by_available(data: dict) -> list[str]:
    return [k for k in REGION_KEYWORDS if k in data["keywords"]]


def qc_limits(kw: str) -> list[dict]:
    """The limits an existing QC check puts on this property (D3), as (label, test on the values)."""
    if kw == "PORO":
        return [{"limit": f"above {iq.PORO_HIGH:g} (check 'Porosity within 0-{iq.PORO_HIGH:g}')",
                 "test": lambda v: v > iq.PORO_HIGH},
                {"limit": "at or below 0 (check 'Active cells have porosity')", "test": lambda v: v <= 0}]
    if kw == "PERMX":
        return [{"limit": f"above {iq.PERM_HIGH:,.0f} mD (check 'Permeability up to {iq.PERM_HIGH:,.0f} mD')",
                 "test": lambda v: v > iq.PERM_HIGH}]
    if kw == "NTG":
        return [{"limit": "outside 0-1 (check 'Net to gross within 0-1')", "test": lambda v: (v < 0) | (v > 1)}]
    return []


PERCENTILE_METHOD = {"cells": "linear", "pore_volume": "inverted_cdf"}


def percentiles(x: np.ndarray, w: np.ndarray | None, qs=PERCENTILES) -> dict:
    """Pn for each n in qs: numpy's linear interpolation without weights, its inverted_cdf with them (D1)."""
    v = (np.percentile(x, qs) if w is None else np.percentile(x, qs, weights=w, method="inverted_cdf"))
    return {f"P{q}": float(p) for q, p in zip(qs, v)}


def stats(values: np.ndarray, data: dict, weight: str = "cells", log: bool = False, kw: str | None = None) -> dict:
    """Counts and statistics of a [k, j, i] property over the active cells with a value, by the stated weight."""
    v = np.asarray(values, dtype=float)
    act = active(data)
    finite = np.isfinite(v)
    use = act & finite
    out = {"weight": weight, "cells": int(v.size), "inactive": int((~act).sum()), "missing": int((act & ~finite).sum())}
    if weight == "pore_volume":
        pv = gq.cell_pore_volume(data)
        good = np.isfinite(pv) & (pv > 0)
        out["no_weight"] = int((use & ~good).sum())          # active cells with a value but no positive pore volume
        use = use & good
        w = pv[use]
    elif weight == "cells":
        w = np.ones(int(use.sum()))
    else:
        raise ValueError(f"weight must be one of {WEIGHTS}")
    x = v[use]
    out["count"] = int(x.size)
    if log:
        out["off_log_axis"] = int((x <= 0).sum())             # kept in the statistics, not drawable on a log axis
    if x.size:
        mean = float((w * x).sum() / w.sum())
        out.update({"min": float(x.min()), "max": float(x.max()), "mean": mean,
                    "std": float(np.sqrt((w * (x - mean) ** 2).sum() / w.sum())),
                    **percentiles(x, None if weight == "cells" else w)})
        out["median"] = out["P50"]
    if weight == "pore_volume":
        out["total_weight"] = float(w.sum())
    if kw is not None:
        lims = qc_limits(kw)
        out["outside_qc_limits"] = [{"limit": L["limit"], "count": int((act & finite & L["test"](
            np.where(finite, v, 0.0))).sum())} for L in lims]
    out["percentiles"] = (f"Pn: n % of the {'cells' if weight == 'cells' else 'pore volume'} below (P10 low); "
                          f"numpy.percentile method '{PERCENTILE_METHOD[weight]}'")
    return out


def crossplot_cells(data: dict) -> dict:
    """The active cells with finite PORO and PERMX, which of them a log PERMX axis can draw, and the ones drawn: all up
    to CROSSPLOT_CAP, else that many chosen at random with a fixed seed (stated)."""
    arr, act = data["arrays"], active(data)
    p, k = np.asarray(arr["PORO"], dtype=float), np.asarray(arr["PERMX"], dtype=float)
    paired = act & np.isfinite(p) & np.isfinite(k)
    drawable = paired & (k > 0)
    idx = np.flatnonzero(drawable.ravel())
    sampled = len(idx) > CROSSPLOT_CAP
    if sampled:
        idx = np.sort(np.random.default_rng(0).choice(idx, CROSSPLOT_CAP, replace=False))
    return {"inactive": int((~act).sum()), "missing": int((act & ~(np.isfinite(p) & np.isfinite(k))).sum()),
            "paired": int(paired.sum()), "off_log_axis": int((paired & (k <= 0)).sum()), "drawn": int(len(idx)),
            "sampled": bool(sampled), "cap": CROSSPLOT_CAP, "index": idx,
            "selection": (f"{len(idx):,} of {int(drawable.sum()):,} drawable cells, chosen at random (seed 0)"
                          if sampled else "every drawable cell")}


SAMPLE_COLUMNS = {"PORO": "phi", "PERMX": "perm"}   # the log samples a property is compared with, as before #500


def histogram(data: dict, kw: str, weight: str = "cells", log: bool = False, samples=None) -> dict:
    """Core's bins for the histogram: the model cells (by the stated weight) and, for PORO and PERMX, the log samples
    (each sample once) on the same edges, each as the fraction of its own total. On a log axis only values > 0 are
    binned, in log10. Edges: numpy's "sturges" rule over both sets of values."""
    v = np.asarray(data["arrays"][kw], dtype=float)
    use = active(data) & np.isfinite(v)
    w = np.ones_like(v)
    if weight == "pore_volume":
        pv = gq.cell_pore_volume(data)
        use = use & np.isfinite(pv) & (pv > 0)
        w = pv
    x, w = v[use], w[use]
    col = SAMPLE_COLUMNS.get(kw)
    s = (np.asarray(samples[col], dtype=float) if samples is not None and col in samples and len(samples)
         else np.array([]))
    s = s[np.isfinite(s)]
    if log:
        keep = x > 0
        x, w, s = np.log10(x[keep]), w[keep], np.log10(s[s > 0])
    both = np.concatenate([x, s])
    if not both.size:
        return {"axis": f"log10 {kw}" if log else kw, "edges": [], "model": [], "samples": None, "sample_count": 0}
    edges = np.histogram_bin_edges(both, bins="sturges")
    h = np.histogram(x, edges, weights=w)[0]
    out = {"axis": f"log10 {kw}" if log else kw, "edges": [float(e) for e in edges],
           "model": [float(f) for f in (h / h.sum() if h.sum() > 0 else h)], "samples": None, "sample_count": int(s.size)}
    if s.size:
        hs = np.histogram(s, edges)[0]
        out["samples"] = [float(f) for f in hs / hs.sum()]
    return out
