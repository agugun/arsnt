"""The forecast comparison notebook's functions (forecast_compare.ipynb, #149): read the payload arsnt.forecast
writes (payload.json, series.csv) and plot the scenarios side by side. Read only."""
from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

UNITS = {"FOPR": "sm3/d", "FWPR": "sm3/d", "FGPR": "sm3/d", "FWIR": "sm3/d", "FGIR": "sm3/d", "FOPT": "sm3",
         "FWPT": "sm3", "FGPT": "sm3", "FWIT": "sm3", "FGIT": "sm3", "FPR": "bar"}
NAMES = {"FOPR": "Field oil rate", "FWPR": "Field water rate", "FGPR": "Field gas rate",
         "FWIR": "Field water injection rate", "FGIR": "Field gas injection rate", "FOPT": "Field oil produced",
         "FWPT": "Field water produced", "FGPT": "Field gas produced", "FWIT": "Field water injected",
         "FGIT": "Field gas injected", "FPR": "Field average pressure", "FWCT": "Field water cut",
         "WOPR": "Oil rate per well", "WWIR": "Water injection rate per well"}


def load(payload_path: str | Path) -> dict:
    p = Path(payload_path)
    data = json.loads(p.read_text())
    s = pd.read_csv(p.parent / "series.csv")
    start = {c["name"]: pd.Timestamp(c["start_date"]) for c in data["cases"]}
    s["date"] = [start[c] + pd.Timedelta(days=float(t)) for c, t in zip(s["case"], s["time_days"])]
    data["series"] = s
    return data


def header(data: dict):
    from IPython.display import HTML
    rows = "".join(
        f"<tr><td><b>{html.escape(c['name'])}</b></td><td>{html.escape(c['deck'])}</td><td>run {c['run_id']}</td>"
        f"<td>{html.escape(str(c['end_date']))}</td><td>{html.escape(c['versions']['fluid'])}</td>"
        f"<td>{html.escape(c['versions']['geo'])}</td><td>{html.escape(c['versions']['res'])}</td>"
        f"<td>{html.escape(c['versions']['well'])}</td><td>{html.escape(c.get('description') or '')}</td></tr>"
        for c in data["cases"])
    return HTML(f"<h1>Forecast scenarios: study {html.escape(data['study'])}</h1>"
                f"<p>Base deck {html.escape(data['base_deck'])} &middot; made {data['created_at']}</p>"
                "<table><tr><th>case</th><th>deck</th><th>run</th><th>end</th><th>fluid</th><th>geo</th><th>res</th>"
                f"<th>well</th><th>description</th></tr>{rows}</table>")


def _fig(title: str, unit: str | None):
    fig = go.Figure()
    fig.update_layout(title=title, template="plotly_white", height=380, margin=dict(l=60, r=20, t=50, b=40),
                      yaxis_title=unit or "", legend=dict(orientation="h", y=-0.15))
    return fig


def field(data: dict, vector: str):
    """One field vector, a line per case; None if no case has it."""
    s = data["series"][data["series"]["vector"] == vector]
    if s.empty:
        return None
    fig = _fig(NAMES.get(vector, vector), UNITS.get(vector))
    for c in data["cases"]:
        x = s[s["case"] == c["name"]]
        if not x.empty:
            fig.add_trace(go.Scatter(x=x["date"], y=x["value"], name=c["name"], mode="lines",
                                     line=dict(dash="dot" if c["name"] == "base run" else "solid")))
    return fig


def recovery(data: dict):
    """Recovery factor over time: oil produced over the initial oil in place."""
    s = data["series"][data["series"]["vector"] == "FOPT"]
    fig = _fig("Recovery factor (oil produced / initial oil in place)", "fraction")
    for c in data["cases"]:
        x = s[s["case"] == c["name"]]
        if c.get("oil_in_place") and not x.empty:
            fig.add_trace(go.Scatter(x=x["date"], y=x["value"] / c["oil_in_place"], name=c["name"], mode="lines"))
    return fig if fig.data else None


def wells(data: dict, vector: str):
    """A well vector (WOPR, WWIR), one figure per case, a line per well."""
    s = data["series"][data["series"]["vector"].str.startswith(vector + ":")]
    figs = []
    for c in data["cases"]:
        x = s[s["case"] == c["name"]]
        if x.empty or not x["value"].any():
            continue
        fig = _fig(f"{NAMES.get(vector, vector)}: {c['name']}", "sm3/d")
        for v, g in x.groupby("vector"):
            if g["value"].any():
                fig.add_trace(go.Scatter(x=g["date"], y=g["value"], name=v.split(":", 1)[1], mode="lines"))
        figs.append(fig)
    return figs


def end_table(data: dict) -> pd.DataFrame:
    """Each case at its end date: cumulatives, recovery factor and the last rates."""
    rows = []
    for c in data["cases"]:
        last = c["last"]
        rows.append({"case": c["name"], "end": c["end_date"], "oil produced (sm3)": last.get("FOPT"),
                     "water produced (sm3)": last.get("FWPT"), "gas produced (sm3)": last.get("FGPT"),
                     "water injected (sm3)": last.get("FWIT"), "oil rate (sm3/d)": last.get("FOPR"),
                     "pressure (bar)": last.get("FPR"), "oil in place (sm3)": c.get("oil_in_place"),
                     "recovery factor": c.get("recovery_factor")})
    return pd.DataFrame(rows).set_index("case")
