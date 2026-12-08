"""What ARSNT makes from the sample data (#144): Norne's monthly history, from opm-tests' Eclipse run.

Each function writes into the samples folder (`root`) and returns the files it wrote; what is derived, not measured,
says so. `arsnt samples derive` runs them, so anyone can check how each derived value was made. Only data with clear
terms is used (#267): the reports, logs and plans ARSNT once typed or interpreted from well documents with unclear terms are gone.
"""
from __future__ import annotations

from pathlib import Path


def norne_history(root: Path) -> list[Path]:
    """Norne's history as a generic monthly table (#61), from opm-tests' norne/ECL.2014.2: the Eclipse run carries the
    history vectors per well, 1997-11-06 to 2006-12-01: WOPTH, WWPTH, WGPTH (cumulative oil, water and gas produced,
    Sm3) and for injection WWIT and WGIT, the run's cumulative water and gas injected (Norne's schedule gives
    injection as WCONINJE RATE controls with the reported rates; WWIRH, WGIRH are zero in this run).
      Norne monthly production.csv  the volume in each calendar month: the difference of the cumulative history at
                                    the month's ends; Days on = the month's days with any volume (report steps)
      wells.csv                     from the deck's WELSPECS, typed by the history (INJECTOR if it only injected)
      totals.csv                    each well's cumulative totals at the end of the history"""
    import numpy as np
    import pandas as pd
    from opm.io.ecl import ESmry
    norne = root / "opm-tests/norne"
    folder = root / "production/norne"
    vec = {"WOPTH": "Oil (Sm3)", "WWPTH": "Water (Sm3)", "WGPTH": "Gas (Sm3)", "WWIT": "Water injected (Sm3)",
           "WGIT": "Gas injected (Sm3)"}
    s = ESmry(str(norne / "ECL.2014.2/NORNE_ATW2013.SMSPEC"))
    dates = pd.to_datetime(s.dates())
    wells = sorted({k.split(":", 1)[1] for k in s.keys() if k.startswith(("WOPTH:", "WWIT:", "WGIT:"))})

    def series(k, w):
        key = f"{k}:{w}"
        return np.asarray(s[key], dtype=float) if key in s.keys() else np.zeros(len(dates))
    rows, totals = [], []
    months = pd.date_range(dates[0].to_period("M").start_time, dates[-1].to_period("M").start_time, freq="MS")
    for w in wells:
        cum = pd.DataFrame({v: series(k, w) for k, v in vec.items()}, index=dates)
        totals.append({"Wellbore": w, **cum.iloc[-1].round(1).to_dict()})
        edges = [cum[cum.index <= m].iloc[-1] if (cum.index <= m).any() else cum.iloc[0] * 0 for m in months]
        edges.append(cum.iloc[-1])
        flow = cum.diff().fillna(cum.iloc[0]).abs().sum(axis=1) > 0
        for m, a, b in zip(months, edges[:-1], edges[1:]):
            vol = (b - a).clip(lower=0)
            if vol.sum() <= 0:
                continue
            nxt = m + pd.offsets.MonthBegin(1)
            steps = flow[(flow.index > m) & (flow.index <= nxt)]
            days = (min(m.days_in_month, max(1, int(round(steps.mean() * m.days_in_month)))) if len(steps)
                    else m.days_in_month)
            rows.append({"Wellbore": w, "Month": m.date().isoformat(), **vol.round(1).to_dict(), "Days on": days})
    spec = {}
    for f in sorted((norne / "INCLUDE").rglob("*.SCH")) + [norne / "NORNE_ATW2013.DATA"]:
        txt = f.read_text(errors="replace").splitlines()
        for i, line in enumerate(txt):
            if line.strip().upper().startswith("WELSPECS"):
                for r in txt[i + 1:]:
                    r = r.split("--")[0].strip()
                    if not r:
                        continue
                    if r.startswith("/"):
                        break
                    p = r.replace("'", "").split()
                    if len(p) >= 6 and p[0] in wells:
                        spec.setdefault(p[0], {"Group": p[1], "I": int(p[2]), "J": int(p[3]), "Phase": p[5]})
    t = pd.DataFrame(totals).set_index("Wellbore")
    inj = (t["Water injected (Sm3)"] + t["Gas injected (Sm3)"]) > 0
    prod = (t["Oil (Sm3)"] + t["Water (Sm3)"] + t["Gas (Sm3)"]) > 0
    # an injector's phase: WATER if it injected water at all (Norne's WAG injectors took water and gas)
    wt = pd.DataFrame([{"Well": w, **spec.get(w, {}), "Type": "INJECTOR" if inj[w] and not prod[w] else "PRODUCER",
                        "Phase": ("WATER" if t.loc[w, "Water injected (Sm3)"] > 0 else "GAS")
                        if inj[w] and not prod[w] else "OIL"} for w in wells])[["Well", "Type", "Phase", "Group", "I", "J"]]
    folder.mkdir(parents=True, exist_ok=True)
    out = [folder / "Norne monthly production.csv", folder / "wells.csv", folder / "totals.csv"]
    pd.DataFrame(rows).to_csv(out[0], index=False)
    wt.to_csv(out[1], index=False)
    t.reset_index().to_csv(out[2], index=False)
    return out



DERIVE = {"norne-history": norne_history}
