"""OpenWorks well exports, as Equinor gives Volve's (#189, #190): fixed-width text the data manager reads as tables.

Well picks (`Well_picks_Volve_v1.dat`): a block per well,

    Well NO 15/9-F-12
      Well name                Surface name                             Obs#  Qlf MD       TVD      TVDSS    ...
      ------------------------ ---------------------------------------- ----- --- -------- -------- -------- ...
      NO 15/9-F-12             Hugin Fm. VOLVE Top                      1         3126.00  2873.29  -2818.39 ...

with the column spans given by the dashes. TVDSS is negative below sea level (an elevation), so tvd = -TVDSS. A pick
the interpreter qualified as eroded (ER), faulted out (FO), not logged (NL) or not reached (NR) is not a top of the
well, and is reported; a faulted pick (FP) is a top. A surface the well crosses more than once (Obs# 2, 3: a fault or
a horizontal well) keeps its first crossing, and the others are reported.

Perforations (`Well_perforations_Volve.dat`): one table, its columns where the header's labels start (`Top MD`,
`Base MD`, `Perf date`, `Current status`, ...).
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

QUALIFIERS = {"ER": "eroded", "FO": "faulted out", "NL": "not logged", "NR": "not reached"}


def _lines(path: Path, n: int | None = None) -> list[str]:
    with open(path, encoding="latin-1", errors="replace") as f:
        return [next(f, "") for _ in range(n)] if n else f.read().splitlines()


def is_picks(path: Path) -> bool:
    head = "".join(_lines(path, 40))
    return "Surface name" in head and "Well name" in head and "TVDSS" in head and "\nWell " in head


def is_perforations(path: Path) -> bool:
    head = _lines(path, 1)[0]
    return all(k in head for k in ("Well name", "Top MD", "Base MD", "Perf date"))


def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def read_picks(path: Path) -> pd.DataFrame:
    """Tops: well_name, surface, x, y, tvd (TVDSS, positive down), md. df.attrs['notes'] lists what was left out."""
    lines = _lines(path)
    spans, names, rows = None, None, []
    for i, line in enumerate(lines):
        if line.strip().startswith("---"):
            spans = [(m.start(), m.end()) for m in re.finditer(r"-+", line)]
            names = [lines[i - 1][a:b + 1].strip() for a, b in spans]
            continue
        if spans and line.startswith("  ") and line.strip() and not line.strip().startswith("Well name"):
            rows.append({n: line[a:b + 1].strip() for n, (a, b) in zip(names, spans)})
    raw = pd.DataFrame(rows)
    notes, keep = [], []
    for _, r in raw.iterrows():
        q, obs = r.get("Qlf", ""), r.get("Obs#", "1") or "1"
        where = f"{r['Well name']} {r['Surface name']}"
        if q in QUALIFIERS:
            notes.append(f"{where}: {QUALIFIERS[q]} ({q}), not a top of the well")
        elif _num(r.get("TVDSS", "")) is None:
            notes.append(f"{where}: no TVDSS")
        elif obs != "1":
            notes.append(f"{where}: crossed again (Obs# {obs}), the first crossing is the top")
        else:
            keep.append(r)
    k = pd.DataFrame(keep)
    out = pd.DataFrame({"well_name": k["Well name"], "surface": k["Surface name"],
                        "x": k["Easting"].map(_num), "y": k["Northing"].map(_num),
                        "tvd": -k["TVDSS"].map(_num), "md": k["MD"].map(_num)}).reset_index(drop=True)
    out.attrs["notes"] = notes
    out.attrs["units"] = {"tvd": "m (TVDSS, from the export's negative TVDSS)", "md": "m"}
    return out


def read_perforations(path: Path) -> pd.DataFrame:
    """Perforations: well_name, date (empty where the export has none), top_md, bottom_md, state."""
    lines = [x for x in _lines(path) if x.strip()]
    h = lines[0]
    starts = [m.start() for m in re.finditer(r"(?:(?<=\s\s)|^)\S", h)]
    cuts = list(zip(starts, starts[1:] + [None]))
    names = [h[a:b].strip() for a, b in cuts]
    raw = pd.DataFrame([[x[a:b].strip() for a, b in cuts] for x in lines[1:]], columns=names)
    status = raw.get("Current status", pd.Series([""] * len(raw))).str.upper()
    out = pd.DataFrame({"well_name": raw["Well name"],
                        "date": pd.to_datetime(raw["Perf date"].replace("", None), format="%Y-%m-%d", errors="coerce"),
                        "top_md": raw["Top MD"].map(_num), "bottom_md": raw["Base MD"].map(_num),
                        "state": status.where(status.isin(["", "OPEN"]), "SHUT").replace("", "OPEN")})
    # a closed, squeezed or plugged interval is shut from its perforation on: the export has no history of states
    notes = [f"{w} {t}-{b} m MD: status {s}, read as SHUT" for w, t, b, s in
             zip(raw["Well name"], raw["Top MD"], raw["Base MD"], status) if s not in ("", "OPEN", "SHUT")]
    gap = out["top_md"].isna() | out["bottom_md"].isna()
    notes += [f"{w}: no top or base MD ({t or '-'} to {b or '-'}), left out" for w, t, b in
              zip(raw["Well name"][gap], raw["Top MD"][gap], raw["Base MD"][gap])]
    out = out[~gap].reset_index(drop=True)
    out.attrs["notes"] = notes
    return out
