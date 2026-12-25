"""Two versions of one geo model compared cell for cell (#524; GT06 and G10 of agugun/arsnt-studio#98).

GT06 (`compare`): one row per property keyword in either version, over the cells active in both versions (D1):
  compared                 cells active in both
  changed, unchanged       by D2's rule (RULE), over the compared cells
  missing_in_one           compared cells with a value in one version only (NaN in the other): counted as changed
  delta                    this minus base over the changed cells with a value in both: count, min, mean, max;
                           None for a region keyword (IDs are categories) and where no such cell changed
A keyword in one version only is listed with its presence and no numbers. An activity row counts the cells active in
both, only in this version, only in the base and in neither. Core records no unit for a property (GT02 gives none),
so the table gives none rather than assume one.

D2, what counts as changed: Core's existing rule for the version diff's numbers (review_diff._change): two values are
equal when they agree to 5 significant digits, or within 1e-6 of their size (kriging rebuilds aren't bit-for-bit).
`changed` applies it to arrays and gives the same answer as `_change` on every pair (tested).

D3: cells are compared one for one only between versions with the same areal grid, NZ and layering
(review_diff.comparable gives "layer"); the caller refuses the rest.
"""
from __future__ import annotations

import numpy as np

from . import volumes as VOL

RULE = ("two values are equal when they agree to 5 significant digits, or within 1e-6 of their size (Core's rule "
        "for the version diff, review_diff._change)")
COMPARED_OVER = "the cells active in both versions"
NO_UNIT = "not recorded by Core"


def _r5(v: float) -> float:
    return float(f"{v:.5g}")


def changed(new, old) -> np.ndarray:
    """Cell by cell, whether new differs from old by D2's rule. Both missing (NaN) is unchanged; a value in one only
    is changed. Exactly review_diff._change's test: the 5-digit comparison is made on the few cells near enough for it
    to matter (two numbers that agree to 5 significant digits differ by at most about 1e-4 of the larger; 2e-4 leaves
    margin)."""
    a, b = np.asarray(new, dtype=float), np.asarray(old, dtype=float)
    fa, fb = np.isfinite(a), np.isfinite(b)
    out = fa != fb
    both = fa & fb
    with np.errstate(invalid="ignore"):
        d = np.abs(a - b)
        size = np.maximum(np.maximum(np.abs(a), np.abs(b)), 1e-12)
        near = d <= 1e-6 * size
        maybe = both & ~near & (d < 2e-4 * size)
    diff = both & ~near
    if maybe.any():
        idx = np.flatnonzero(maybe)
        av, bv = a.ravel()[idx], b.ravel()[idx]
        same5 = np.fromiter((_r5(x) == _r5(y) for x, y in zip(av, bv)), dtype=bool, count=idx.size)
        flat = diff.ravel().copy()
        flat[idx[same5]] = False
        diff = flat.reshape(diff.shape)
    return out | diff


def _r(v):
    return None if v is None or not np.isfinite(v) else float(f"{float(v):.6g}")


def _version(data: dict) -> dict:
    return {"version_id": data.get("version_id"), "version": data.get("version"), "label": data.get("label")}


def activity(data: dict, base: dict) -> tuple[np.ndarray, np.ndarray]:
    return VOL.active({**data, VOL.FILTER_MASK: None}), VOL.active({**base, VOL.FILTER_MASK: None})


def compare(data: dict, base: dict, region_keywords: list[str]) -> dict:
    """GT06: this version against the base, cell for cell (the caller has checked D3)."""
    act, bact = activity(data, base)
    both = act & bact
    rows = []
    for kw in sorted(set(data["keywords"]) | set(base["keywords"])):
        kind = "region" if kw in region_keywords else "property"
        if kw not in data["arrays"] or kw not in base["arrays"]:
            rows.append({"keyword": kw, "kind": kind, "presence": "this" if kw in data["arrays"] else "base",
                         "compared": None, "changed": None, "unchanged": None, "missing_in_one": None, "delta": None,
                         "unit": None})
            continue
        a, b = np.asarray(data["arrays"][kw], float)[both], np.asarray(base["arrays"][kw], float)[both]
        ch = changed(a, b)
        one = np.isfinite(a) != np.isfinite(b)
        delta = None
        if kind == "property":
            d = (a - b)[ch & ~one]
            if d.size:
                delta = {"count": int(d.size), "min": _r(d.min()), "mean": _r(d.mean()), "max": _r(d.max())}
        rows.append({"keyword": kw, "kind": kind, "presence": "both", "compared": int(both.sum()),
                     "changed": int(ch.sum()), "unchanged": int((~ch).sum()), "missing_in_one": int(one.sum()),
                     "delta": delta, "unit": None})
    return {"this": _version(data), "base": _version(base), "grid": [data["nx"], data["ny"], data["nz"]],
            "grid_identity": "same areal grid, NZ and layering: cells compared one for one by (i, j, k)",
            "rows": rows,
            "activity": {"active_both": int(both.sum()), "active_only_this": int((act & ~bact).sum()),
                         "active_only_base": int((~act & bact).sum()), "inactive_both": int((~act & ~bact).sum())},
            "basis": {"changed": RULE, "compared_over": COMPARED_OVER, "delta": "this version minus the base, over "
                      "the changed cells with a value in both; none for a region keyword (IDs are categories)",
                      "unit": NO_UNIT}}
