"""Well modeler inputs: wells, deviation surveys, perforations, production/injection history, controls.

Each input is a CSV or an Excel sheet with the columns below (case-insensitive). A Volve adapter maps the
public Volve daily production workbook to the history format.

wells:        well_name, type (PRODUCER/INJECTOR), phase (OIL/WATER/GAS), group, x, y, ref_depth
surveys:      well_name, md, and either (x, y, tvd) or (inc, azi) [+ optional x0, y0 for the wellhead]
perforations: well_name, date, top_md, bottom_md, state (OPEN/SHUT), skin, diameter
history:      well_name, date, oil, water, gas, water_inj, gas_inj, bhp, thp, hours   (daily or monthly volumes)
controls:     well_name, date, control (ORAT/LRAT/BHP/RATE/...), rate, bhp           (prediction)
groups:       group, parent
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

VOLVE_COLUMNS = {  # Volve 'Volve production data.xlsx', daily sheet
    "DATEPRD": "date", "NPD_WELL_BORE_NAME": "well_name", "ON_STREAM_HRS": "hours",
    "AVG_DOWNHOLE_PRESSURE": "bhp", "AVG_WHP_P": "thp", "BORE_OIL_VOL": "oil", "BORE_GAS_VOL": "gas",
    "BORE_WAT_VOL": "water", "BORE_WI_VOL": "water_inj",
}


def read_table(path, sheet: str | None = None) -> pd.DataFrame:
    """A CSV or Excel sheet, or a DataFrame as it is (the study data store hands over DataFrames)."""
    if isinstance(path, pd.DataFrame):
        df = path.copy()
        df.columns = [str(c).strip() for c in df.columns]
        return df
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(p, sheet_name=sheet or 0)
    else:
        df = pd.read_csv(p)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _lower(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.lower() for c in df.columns]
    return df


def volve_history(path: str | Path, sheet: str | None = None) -> pd.DataFrame:
    """Map the Volve daily production workbook to the history format."""
    df = read_table(path, sheet)
    missing = [c for c in ("DATEPRD", "NPD_WELL_BORE_NAME") if c not in df.columns]
    if missing:
        raise ValueError(f"not a Volve daily production sheet (missing {missing})")
    df = df.rename(columns={k: v for k, v in VOLVE_COLUMNS.items() if k in df.columns})
    return df[[c for c in VOLVE_COLUMNS.values() if c in df.columns]]


VOLVE_TYPES = {"OP": ("PRODUCER", "OIL"), "WI": ("INJECTOR", "WATER")}   # WELL_TYPE -> type, phase (#203)


def volve_well_types(path: str | Path, sheet: str | None = None) -> pd.DataFrame:
    """Each well's type and phase from the Volve workbook's WELL_TYPE (OP or WI), its last; changes lists the dates
    it changed, with the type from each (#203)."""
    df = read_table(path, sheet)
    if "WELL_TYPE" not in df.columns:
        return pd.DataFrame(columns=["well_name", "type", "phase", "changes"])
    t = df[["DATEPRD", "NPD_WELL_BORE_NAME", "WELL_TYPE"]].dropna()
    t = t[t["WELL_TYPE"].astype(str).str.strip().str.upper().isin(VOLVE_TYPES)]
    t = t.assign(WELL_TYPE=t["WELL_TYPE"].astype(str).str.strip().str.upper(),
                 DATEPRD=pd.to_datetime(t["DATEPRD"])).sort_values("DATEPRD", kind="stable")
    rows = []
    for well, g in t.groupby("NPD_WELL_BORE_NAME", sort=False):
        ch = g[g["WELL_TYPE"] != g["WELL_TYPE"].shift()]
        last = g["WELL_TYPE"].iloc[-1]
        rows.append({"well_name": well, "type": VOLVE_TYPES[last][0], "phase": VOLVE_TYPES[last][1],
                     "changes": [(d.strftime("%Y-%m-%d"), k) for d, k in zip(ch["DATEPRD"], ch["WELL_TYPE"])][1:]})
    return pd.DataFrame(rows, columns=["well_name", "type", "phase", "changes"])


def min_curvature(md, inc_deg, azi_deg, x0=0.0, y0=0.0, z0=0.0):
    """Minimum curvature: survey stations -> x (east), y (north), tvd."""
    md, inc, azi = (np.asarray(v, dtype=float) for v in (md, inc_deg, azi_deg))
    inc, azi = np.radians(inc), np.radians(azi)
    x, y, z = [x0], [y0], [z0]
    for i in range(1, len(md)):
        dmd = md[i] - md[i - 1]
        cos_dl = math.cos(inc[i] - inc[i - 1]) - math.sin(inc[i - 1]) * math.sin(inc[i]) * (1 - math.cos(azi[i] - azi[i - 1]))
        dl = math.acos(max(-1.0, min(1.0, cos_dl)))
        rf = 1.0 if dl < 1e-9 else 2 / dl * math.tan(dl / 2)
        x.append(x[-1] + dmd / 2 * (math.sin(inc[i - 1]) * math.sin(azi[i - 1]) + math.sin(inc[i]) * math.sin(azi[i])) * rf)
        y.append(y[-1] + dmd / 2 * (math.sin(inc[i - 1]) * math.cos(azi[i - 1]) + math.sin(inc[i]) * math.cos(azi[i])) * rf)
        z.append(z[-1] + dmd / 2 * (math.cos(inc[i - 1]) + math.cos(inc[i])) * rf)
    return np.array(x), np.array(y), np.array(z)


def surveys(df: pd.DataFrame, heads: dict[str, tuple], gaps: list | None = None) -> list[dict]:
    """Survey stations -> x, y, TVDSS per station. heads: well -> (x, y) or (x, y, kb). An inc/azi survey starts at
    its x0, y0 (else the wellhead) with TVD = MD at the first station (vertical above it), measured from the MD datum;
    a KB (the rig floor above sea level) brings it to TVDSS. With gaps, a missing start point or KB is reported
    (#119)."""
    df = _lower(df)
    out = []
    for w, g in df.groupby("well_name"):
        g = g.sort_values("md")
        has = lambda cols: set(cols) <= set(g.columns) and g[list(cols)].notna().all().all()  # noqa: E731
        if has(("x", "y", "tvd")):
            xs, ys, zs = g["x"].values, g["y"].values, g["tvd"].values
        elif has(("inc", "azi")):
            h = tuple(heads.get(w) or ()) + (None, None, None)
            x0 = float(g["x0"].iloc[0]) if "x0" in g and pd.notna(g["x0"].iloc[0]) else h[0]
            y0 = float(g["y0"].iloc[0]) if "y0" in g and pd.notna(g["y0"].iloc[0]) else h[1]
            kb = h[2]
            if gaps is not None and (x0 is None or y0 is None):
                gaps.append({"severity": "required", "item": str(w), "message": f"{w}: an inclination/azimuth survey "
                             "needs its start point: the wellhead's x, y in the wells table (or x0, y0 in the survey)"})
            if gaps is not None and kb is None:
                gaps.append({"severity": "warning", "item": str(w), "message": f"{w}: no KB in the wells table: the "
                             "inclination/azimuth survey's TVD is measured from the MD datum, taken as sea level"})
            xs, ys, zs = min_curvature(g["md"].values, g["inc"].values, g["azi"].values, x0 or 0.0, y0 or 0.0,
                                       float(g["md"].iloc[0]))
            zs = zs - (kb or 0.0)          # below the rig floor -> TVDSS
        else:
            raise ValueError(f"survey for {w} needs (x, y, tvd) or (inc, azi)")
        for md, x, y, z in zip(g["md"].values, xs, ys, zs):
            out.append({"well_name": str(w), "md": float(md), "x": float(x), "y": float(y), "tvd": float(z)})
    return out


def monthly_history(df: pd.DataFrame, wells: dict[str, dict]) -> list[dict]:
    """Aggregate daily or monthly volumes to monthly average rates (volume / producing days).

    Producers -> HISTORY rows with oil/water/gas rates (control ORAT if oil > 0 else LRAT/GRAT).
    Injectors -> HISTORY rows with inj_rate. A month with no production -> status SHUT.
    """
    df = _lower(df)
    df["date"] = pd.to_datetime(df["date"])
    df["month"] = df["date"].dt.to_period("M")
    for c in ("oil", "water", "gas", "water_inj", "gas_inj", "hours", "bhp", "thp"):
        if c not in df:
            df[c] = np.nan
    daily = df["date"].dt.day.nunique() > 1   # several dates per month -> daily volumes
    events, last_phase = [], {}
    for (w, m), g in df.groupby(["well_name", "month"]):
        w = str(w)
        if w not in wells:
            continue
        days = (g["hours"].fillna(24).clip(0, 24).sum() / 24.0) if daily else float(m.days_in_month)
        start = m.start_time.date().isoformat()
        inj = wells[w]["well_type"] == "INJECTOR"
        vol = {k: float(g[k].fillna(0).sum()) for k in ("oil", "water", "gas", "water_inj", "gas_inj")}
        bhp = float(g["bhp"].replace(0, np.nan).mean()) if g["bhp"].notna().any() else None
        thp = float(g["thp"].replace(0, np.nan).mean()) if g["thp"].notna().any() else None
        bhp = bhp if bhp and not math.isnan(bhp) else None
        thp = thp if thp and not math.isnan(thp) else None
        if inj:
            # each phase the month injected keeps its volume (#124): a WAG month that took both is two events, the
            # phase that carries on from the month before first, the other from mid-month, each at volume / its days
            phases = [ph for ph in ("WATER", "GAS") if vol["water_inj" if ph == "WATER" else "gas_inj"] > 0]
            if days <= 0 or not phases:
                events.append({"well_name": w, "event_date": start, "mode": "HISTORY", "status": "SHUT"})
                last_phase[w] = None
                continue
            if len(phases) == 2 and last_phase.get(w) == "GAS":
                phases.reverse()
            half = m.days_in_month // 2         # the second phase from the 16th (15th in February): its share of days
            split = [(start, days)] if len(phases) == 1 else [
                (start, days * half / m.days_in_month),
                ((m.start_time + pd.Timedelta(days=half)).date().isoformat(), days * (1 - half / m.days_in_month))]
            for ph, (date, d) in zip(phases, split):
                v = vol["water_inj" if ph == "WATER" else "gas_inj"]
                events.append({"well_name": w, "event_date": date, "mode": "HISTORY", "status": "OPEN", "control": "RATE",
                               "inj_rate": v / d, "inj_phase": ph, "bhp": bhp, "thp": thp})
            last_phase[w] = phases[-1]
        else:
            if days <= 0 or (vol["oil"] + vol["water"] + vol["gas"]) <= 0:
                events.append({"well_name": w, "event_date": start, "mode": "HISTORY", "status": "SHUT"})
            else:
                ctl = "ORAT" if vol["oil"] > 0 else ("LRAT" if vol["water"] > 0 else "GRAT")
                events.append({"well_name": w, "event_date": start, "mode": "HISTORY", "status": "OPEN", "control": ctl,
                               "oil_rate": vol["oil"] / days, "water_rate": vol["water"] / days,
                               "gas_rate": vol["gas"] / days, "bhp": bhp, "thp": thp})
    return events


def _given(v) -> bool:
    """An input was supplied: a non-empty path or a non-empty DataFrame."""
    if isinstance(v, pd.DataFrame):
        return not v.empty
    return bool(v)


WELL_TYPES = ("PRODUCER", "INJECTOR")
PHASES = ("OIL", "WATER", "GAS", "LIQ")


def _perforated_interval(r) -> dict:
    """A perforation by measured depth (top_md, bottom_md), or by grid cells (i, j, k1, k2: a well with no survey)."""
    if "top_md" in r and pd.notna(r["top_md"]):
        return {"top_md": float(r["top_md"]), "bottom_md": float(r["bottom_md"])}
    if all(k in r and pd.notna(r[k]) for k in ("i", "j", "k1", "k2")):
        return {k: int(r[k]) for k in ("i", "j", "k1", "k2")}
    raise ValueError(f"perforation of {r['well_name']} needs top_md and bottom_md, or the cells i, j, k1, k2")


def control_events(table, wells: dict) -> list[dict]:
    """Prediction controls (well_name, date, control, rate, bhp) as well events; wells: name -> its well_type."""
    events = []
    for _, r in _lower(read_table(table)).iterrows():
        w_ = str(r["well_name"])
        inj = wells.get(w_, {}).get("well_type") == "INJECTOR"
        ev = {"well_name": w_, "event_date": pd.to_datetime(r["date"]).date().isoformat(), "mode": "PREDICTION",
              "status": str(r["status"]).strip().upper() if "status" in r and pd.notna(r["status"]) else "OPEN",
              "control": str(r["control"]).upper(), "bhp": float(r["bhp"]) if "bhp" in r and pd.notna(r["bhp"]) else None}
        rate = float(r["rate"]) if "rate" in r and pd.notna(r["rate"]) else None
        key = "inj_rate" if inj else {"ORAT": "oil_rate", "WRAT": "water_rate", "GRAT": "gas_rate", "LRAT": "liquid_rate"}.get(ev["control"])
        if key:
            ev[key] = rate
        events.append(ev)
    return events


def read_inputs(files: dict) -> dict:
    """files: {'wells': path, 'surveys': path, 'perforations': path, 'history': path, 'controls': path,
    'groups': path, 'history_format': 'standard'|'volve'}. Returns rows for the well model and a gap list."""
    gaps = []
    if not _given(files.get("wells")):
        raise ValueError("a wells table is required")
    w = _lower(read_table(files["wells"]))
    if "well_name" not in w.columns:
        raise ValueError("wells table needs a well_name column")
    text = lambda r, k: str(r[k]).strip().upper() if k in r and pd.notna(r[k]) and str(r[k]).strip() else None  # noqa: E731
    wells, kbs = {}, {}
    for _, r in w.iterrows():
        name = str(r["well_name"]).strip()
        typ, ph = text(r, "type"), text(r, "phase")
        wells[name] = {"well_name": name, "well_type": typ, "preferred_phase": ph,
                       "group_name": str(r.get("group") or "FIELD") if pd.notna(r.get("group")) else "FIELD",
                       "head_x": float(r["x"]) if "x" in r and pd.notna(r["x"]) else None,
                       "head_y": float(r["y"]) if "y" in r and pd.notna(r["y"]) else None,
                       "head_i": int(r["i"]) if "i" in r and pd.notna(r["i"]) else None,
                       "head_j": int(r["j"]) if "j" in r and pd.notna(r["j"]) else None,
                       "ref_depth": float(r["ref_depth"]) if "ref_depth" in r and pd.notna(r["ref_depth"]) else None}
        kbs[name] = float(r["kb"]) if "kb" in r and pd.notna(r["kb"]) else None     # places the surveys only (#119)
    heads = {n: (x["head_x"], x["head_y"], kbs[n]) for n, x in wells.items()}
    traj = surveys(read_table(files["surveys"]), heads, gaps) if _given(files.get("surveys")) else []
    perfs = []
    if _given(files.get("perforations")):
        p = _lower(read_table(files["perforations"]))
        for _, r in p.iterrows():
            perfs.append({"well_name": str(r["well_name"]), "event_date": pd.to_datetime(r["date"]).date().isoformat(),
                          **_perforated_interval(r),
                          "state": str(r.get("state") or "OPEN").upper() if pd.notna(r.get("state")) else "OPEN",
                          "skin": float(r["skin"]) if "skin" in r and pd.notna(r["skin"]) else 0.0,
                          "diameter": float(r["diameter"]) if "diameter" in r and pd.notna(r["diameter"]) else None})
    else:
        gaps.append({"severity": "required", "item": "perforations", "message": "no perforation records"})
    if not traj and (not perfs or any(p.get("top_md") is not None for p in perfs)):   # cells need no survey (#149)
        gaps.append({"severity": "required", "item": "surveys", "message": "no deviation surveys: perforations can't be placed"})
    events, hist = [], None
    if _given(files.get("history")):
        hist = volve_history(files["history"]) if files.get("history_format") == "volve" else read_table(files["history"])
        events += monthly_history(hist, wells)
        unknown = sorted(set(_lower(hist)["well_name"].astype(str)) - set(wells))
        if unknown:
            gaps.append({"severity": "warning", "item": "history", "message": f"history for wells not in the wells table: {unknown[:5]}"})
    if _given(files.get("controls")):
        events += control_events(read_table(files["controls"]), wells)
    if not events:
        gaps.append({"severity": "recommended", "item": "history/controls", "message": "no history or prediction controls"})
    # a well with perforations, controls or history goes in the deck: it needs a type and a phase the deck takes. A well
    # with none of them (an exploration well, a wellhead list) serves its trajectory and logs only (#118).
    completed = {p["well_name"] for p in perfs} | {e["well_name"] for e in events}
    for n in sorted(completed & set(wells)):
        x = wells[n]
        if x["well_type"] not in WELL_TYPES:
            gaps.append({"severity": "required", "item": n, "message": f"{n} is completed but its type is "
                         f"{x['well_type'] or 'not given'}: PRODUCER or INJECTOR"})
        if x["preferred_phase"] not in PHASES:
            gaps.append({"severity": "required", "item": n, "message": f"{n} is completed but its phase is "
                         f"{x['preferred_phase'] or 'not given'}: {', '.join(PHASES)}"})
    idle = sorted(set(wells) - completed)
    if idle and (perfs or events):
        gaps.append({"severity": "warning", "item": "wells", "message": f"{len(idle)} well(s) with no perforations, "
                     f"controls or history: their trajectories serve the logs only, not the deck: {', '.join(idle[:8])}"
                     + (f" and {len(idle) - 8} more" if len(idle) > 8 else "")})
        wells = {n: x for n, x in wells.items() if n in completed}
        traj = [t for t in traj if t["well_name"] in wells]
    groups = []
    if _given(files.get("groups")):
        g = _lower(read_table(files["groups"]))
        groups = [{"group_name": str(r["group"]), "parent_group": str(r.get("parent") or "FIELD")} for _, r in g.iterrows()]
    else:
        names = {w["group_name"] for w in wells.values()} - {"FIELD"}
        groups = [{"group_name": n, "parent_group": "FIELD"} for n in sorted(names)]
    # a deck's well names take 8 characters: a longer one gets a deck name, the study keeps its own (#209)
    from .names import deck_names
    dn = deck_names([*wells, *(p["well_name"] for p in perfs), *(e["well_name"] for e in events)])
    hist_in = _lower(hist) if hist is not None else None
    if dn:
        gaps.append({"severity": "warning", "item": "well names", "message": f"{len(dn)} well name(s) longer than 8 "
                     f"characters, the deck's limit, get deck names: " + ", ".join(f"{a} as {b}" for a, b in
                                                                         list(dn.items())[:8])
                     + (f" and {len(dn) - 8} more" if len(dn) > 8 else "")})
        ren = lambda rows: [dict(r, well_name=dn.get(r["well_name"], r["well_name"])) for r in rows]  # noqa: E731
        wells = {dn.get(n, n): dict(x, well_name=dn.get(n, n)) for n, x in wells.items()}
        traj, perfs, events = ren(traj), ren(perfs), ren(events)
        if hist_in is not None and "well_name" in hist_in:
            hist_in = hist_in.assign(well_name=hist_in["well_name"].astype(str).map(lambda n: dn.get(n, n)))
    return {"wells": list(wells.values()), "well_trajectory": traj, "well_completions": perfs, "well_events": events,
            "well_groups": groups, "gaps": gaps, "history_input": hist_in, "deck_names": dn}
