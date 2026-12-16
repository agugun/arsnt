"""A cartesian geo model's layer depths, wherever the model holds them (#369): the surfaces (nz+1, ny, nx) that place
a well's perforations, given in measured depth, in its layers. Shared by the deck renderer, the well QC notebook and
the well workbench.

In order:
1. the header's tops and dz: equal layers from one depth (a box);
2. the geo modeler's layer depths file (spec_json's layer_depths_file), its surfaces at the cell centres;
3. the TOPS and DZ arrays, as a deck read into the model has them (SPE1's: DZ by layer): TOPS, or the header's tops,
   for the top of layer 1, and each layer's DZ below it. A TOPS array for every cell gives each layer's top; the
   surfaces here hold one depth between two layers, the lower layer's top.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np

from ..validators._util import read_array


def _values(props: list[dict], kw: str, n_any: tuple[int, ...], path_of: Callable[[dict], str | None]):
    """The keyword's values: a constant, or its file's (one of the sizes n_any); None if the model hasn't it."""
    p = next((p for p in props if p["keyword"] == kw), None)
    if p is None:
        return None
    if p.get("const_value") is not None:
        return float(p["const_value"])
    path = path_of(p)
    if not path or not Path(path).is_file():
        return None
    v = np.asarray(read_array(path), dtype=float)
    return v if len(v) in n_any else None


def layer_depths(h: dict, props: list[dict], path_of: Callable[[dict], str | None]) -> np.ndarray | None:
    """The surfaces between the layers, shape (nz+1, ny, nx), depth increasing; None where the model gives none.
    h: the geo version's header (its spec_json a dict or JSON text); props: its geo_properties rows; path_of(row):
    the file a row names."""
    import json
    nx, ny, nz = h["nx"], h["ny"], h["nz"]
    if h["grid_type"] == "cartesian" and h.get("dz") and h.get("tops") is not None:
        z = h["tops"] + h["dz"] * np.arange(nz + 1)
        return np.broadcast_to(z[:, None, None], (nz + 1, ny, nx)).copy()
    spec = h.get("spec_json") or {}
    spec = json.loads(spec) if isinstance(spec, str) else spec
    if spec.get("layer_depths_file") and Path(spec["layer_depths_file"]).is_file():
        return np.load(spec["layer_depths_file"])
    if h["grid_type"] != "cartesian":
        return None
    n2, n3 = nx * ny, nx * ny * nz
    dz = _values(props, "DZ", (n3,), path_of)
    if dz is None and h.get("dz"):
        dz = float(h["dz"])
    tops = _values(props, "TOPS", (n2, n3), path_of)
    if tops is None and h.get("tops") is not None:
        tops = float(h["tops"])
    if dz is None or tops is None:
        return None
    dz = np.broadcast_to(dz, (n3,)).reshape(nz, ny, nx)               # OPM's order: i fastest, then j, then k
    z = np.empty((nz + 1, ny, nx))
    t = np.broadcast_to(tops, (n2,)) if np.ndim(tops) == 0 or len(tops) == n2 else np.asarray(tops)
    if len(t) == n3:                                                 # each layer's own top
        z[:nz] = t.reshape(nz, ny, nx)
        z[nz] = z[nz - 1] + dz[nz - 1]
    else:
        z[0] = np.asarray(t).reshape(ny, nx)
        for k in range(nz):
            z[k + 1] = z[k] + dz[k]
    return z
