"""Corey relative permeability tables: SWOF and SGOF rows from end points and exponents, and the res spec's rock types
(shared by the res build, history matching and the rock QA/QC dataset, #489)."""
from __future__ import annotations

COREY_DEFAULTS = {"swc": 0.2, "sorw": 0.2, "sorg": 0.1, "sgc": 0.05, "nw": 2.0, "now": 2.0, "ng": 2.0, "nog": 2.0,
                  "krw_max": 0.4, "krg_max": 0.8}


def rock_types(scal) -> list[tuple[int, dict]]:
    """(SATNUM, rock type) in the spec's order: one rock type as a dict is SATNUM 1; a list numbers from 1 unless a
    type gives its satnum. Raises on a SATNUM that isn't a number."""
    types = scal if isinstance(scal, list) else [dict(scal or {}, satnum=1)]
    return [(int(t.get("satnum", n)) if isinstance(t, dict) else n, t) for n, t in enumerate(types, start=1)]


def is_tabulated(t: dict) -> bool:
    """Measured tables, not Corey: the type gives SWOF or SGOF rows."""
    return bool(t.get("swof") or t.get("sgof"))


def corey_swof(swc=0.2, sorw=0.2, nw=2.0, no=2.0, krw_max=0.4, n=8):
    rows = []
    for i in range(n):
        sw = swc + (1 - swc - sorw) * i / (n - 1)
        s = min(1.0, max(0.0, (sw - swc) / (1 - swc - sorw)))   # rounding can pass 1: (1 - s) ** 1.5 complex
        rows.append(dict(sw=round(sw, 6), krw=round(krw_max * s ** nw, 6), krow=round((1 - s) ** no, 6), pcow=0.0))
    if rows[-1]["sw"] < 1.0:          # Sorw 0: the curve already ends at Sw 1, with krw_max (#101)
        rows.append(dict(sw=1.0, krw=1.0, krow=0.0, pcow=0.0))
    return rows


def corey_sgof(swc=0.2, sgc=0.05, sorg=0.1, ng=2.0, no=2.0, krg_max=0.8, n=8):
    """Gas-oil Corey rows. A fixed row (Sg 0; Sg 1 - Swc) is added only where the curve has no point already, so
    Sgc 0 or Sorg 0 give no duplicate saturation (#101); at a shared end point the Corey values stay."""
    sgmax = 1 - swc - sorg
    rows = []
    for i in range(n):
        sg = sgc + (sgmax - sgc) * i / (n - 1)
        s = min(1.0, max(0.0, (sg - sgc) / (sgmax - sgc)))
        rows.append(dict(sg=round(sg, 6), krg=round(krg_max * s ** ng, 6), krog=round((1 - s) ** no, 6), pcog=0.0))
    if rows[0]["sg"] > 0:
        rows.insert(0, dict(sg=0.0, krg=0.0, krog=1.0, pcog=0.0))
    if rows[-1]["sg"] < round(1 - swc, 6):
        rows.append(dict(sg=round(1 - swc, 6), krg=1.0, krog=0.0, pcog=0.0))
    return rows
