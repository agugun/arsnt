"""Landmark EDM XML exports (Compass, WellPlan), as Equinor gives Volve's `Volve F.edm.xml` (#192).

An EDM export is a database dump: one element per row, the columns as attributes, read here as a stream (Volve's is
289 MB). What the data manager takes from it:

  CD_PROJECT     the CRS (geo_system_id, geo_zone_id, geo_datum_id)
  CD_WELL        a well (slot): its wellhead, geo_offset_east / geo_offset_north
  CD_DATUM       the well's depth datum (the rig floor), datum_elevation above sea level; the default one
  CD_WELLBORE    a wellbore of a well: wellbore_name (15/9-F-12), well_legal_name (NO 15/9-F-12)
  CD_DEFINITIVE_SURVEY_HEADER / _STATION   each wellbore's survey: md, tvd (below the datum), inclination, azimuth,
                 offset_east / offset_north (from the wellhead); the ACTUAL, definitive one

EDM keeps lengths in feet whatever the project shows: they are converted to metres. A wellbore's wells-table row is
its wellhead x, y and the datum's elevation as KB; its survey stations are x, y, TVDSS (= TVD - KB) with MD,
inclination and azimuth. Casings, hole sections and assemblies are counted, not used.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

FT = 0.3048
TAGS = {"CD_PROJECT", "CD_WELL", "CD_DATUM", "CD_WELLBORE", "CD_DEFINITIVE_SURVEY_HEADER",
        "CD_DEFINITIVE_SURVEY_STATION"}
COUNTED = {"CD_ASSEMBLY": "casing and string assemblies", "CD_HOLE_SECT": "hole sections",
           "CD_WELLBORE_FORMATION": "formations along wellbores"}


def is_edm(path: Path) -> bool:
    with open(path, "rb") as f:
        head = f.read(2000).decode("latin-1", "replace")
    return "<?DataServices" in head and "EDM" in head


def _f(a: dict, k: str) -> float | None:
    try:
        return float(a[k])
    except (KeyError, ValueError):
        return None


def read_edm(path: Path) -> dict:
    """{'wells': DataFrame well_name, x, y, kb; 'surveys': well_name, md, x, y, tvd, inc, azi; 'crs': str;
    'notes': [str]; 'counts': {what: n}}, all in metres."""
    rows = {t: [] for t in TAGS}
    counts = {k: 0 for k in COUNTED}
    for _, el in ET.iterparse(str(path), events=("end",)):
        if el.tag in TAGS:
            rows[el.tag].append(dict(el.attrib))
        elif el.tag in counts:
            counts[el.tag] += 1
        el.clear()
    proj = rows["CD_PROJECT"][0] if rows["CD_PROJECT"] else {}
    crs = " ".join(x for x in (proj.get("geo_datum_id"), proj.get("geo_system_id"), proj.get("geo_zone_id")) if x)
    wells = {w["well_id"]: w for w in rows["CD_WELL"]}
    datum = {}
    for d in rows["CD_DATUM"]:          # the well's default datum, else its first
        if d.get("is_default") == "Y" or d["well_id"] not in datum:
            datum[d["well_id"]] = _f(d, "datum_elevation")
    # each wellbore's survey: the ACTUAL definitive one, else the latest ACTUAL
    headers = {}
    for h in rows["CD_DEFINITIVE_SURVEY_HEADER"]:
        if h.get("phase") != "ACTUAL":
            continue
        key = (h.get("is_definitive") == "Y", h.get("effective_date", ""))
        if h["wellbore_id"] not in headers or key > headers[h["wellbore_id"]][0]:
            headers[h["wellbore_id"]] = (key, h["def_survey_header_id"])
    chosen = {hid: wb for wb, (_, hid) in headers.items()}
    stations = {}
    for s in rows["CD_DEFINITIVE_SURVEY_STATION"]:
        wb = chosen.get(s["def_survey_header_id"])
        if wb:
            stations.setdefault(wb, []).append(s)
    notes, wl, sv = [], [], []
    for b in rows["CD_WELLBORE"]:
        # the legal name is the full one (NO 15/9-F-12 for wellbore F-12); without one, a wellbore name such as
        # 15/9-F-11 A; planned relief wells and the like have neither
        legal = re.sub(r"^NO[\s_]+", "", (b.get("well_legal_name") or "").strip())
        name = legal or (b.get("wellbore_name") or "").strip()
        if not re.match(r"^\d+/\d+-", name):
            notes.append(f"wellbore {name or b['wellbore_id']}: no legal name (NN/N-...), left out")
            continue
        w = wells.get(b["well_id"], {})
        x, y, kb = _f(w, "geo_offset_east"), _f(w, "geo_offset_north"), datum.get(b["well_id"])
        if x is None or y is None:
            notes.append(f"{name}: its well has no wellhead position, left out")
            continue
        x, y, kb = x * FT, y * FT, (kb * FT if kb is not None else None)
        wl.append({"well_name": name, "x": round(x, 2), "y": round(y, 2), "kb": round(kb, 2) if kb else None})
        st = stations.get(b["wellbore_id"])
        if not st:
            notes.append(f"{name}: no actual survey")
            continue
        for s in sorted(st, key=lambda s: _f(s, "md") or 0.0):
            md, tvd = _f(s, "md"), _f(s, "tvd")
            if md is None or tvd is None:
                continue
            sv.append({"well_name": name, "md": round(md * FT, 3),
                       "x": round(x + (_f(s, "offset_east") or 0.0) * FT, 3),
                       "y": round(y + (_f(s, "offset_north") or 0.0) * FT, 3),
                       "tvd": round(tvd * FT - (kb or 0.0), 3),
                       "inc": _f(s, "inclination"), "azi": _f(s, "azimuth")})
    return {"wells": pd.DataFrame(wl), "surveys": pd.DataFrame(sv), "crs": crs, "notes": notes,
            "counts": {COUNTED[k]: n for k, n in counts.items() if n}}
