"""Saturation functions, both families (#169). A res version holds SWOF/SGOF or SWFN/SGFN/SOF3; the model and the
deck keep the family the source had. For plots and checks written against SWOF/SGOF, `swof_sgof` gives the second
family in that shape: krow and krog come from SOF3 at the oil saturation of the two-phase case (So = 1 - Sw with no
gas; So = 1 - Sg - Swco with water at its lowest SWFN saturation), as Eclipse reads them for the end points."""
from __future__ import annotations

FAMILY_2 = ("swfn", "sgfn", "sof3")


def family(tables: dict) -> str:
    """'SWOF' or 'SWFN', by what the tables hold (SWOF when neither)."""
    return "SWFN" if not tables.get("swof") and any(tables.get(t) for t in FAMILY_2) else "SWOF"


def _interp(x: float, xs: list[float], ys: list[float]) -> float:
    if not xs:
        return 0.0
    if x <= xs[0]:
        return ys[0]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            f = (x - xs[i - 1]) / (xs[i] - xs[i - 1]) if xs[i] > xs[i - 1] else 0.0
            return ys[i - 1] + f * (ys[i] - ys[i - 1])
    return ys[-1]


def _by_sat(rows: list[dict], key: str) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for r in sorted(rows or [], key=lambda r: (r["satnum"], r[key])):
        out.setdefault(int(r["satnum"]), []).append(r)
    return out


def swof_sgof(tables: dict) -> tuple[list[dict], list[dict]]:
    """SWOF- and SGOF-shaped rows for the version's saturation functions: its own SWOF/SGOF, or the SWFN/SGFN/SOF3
    family put in that shape (for plotting and checks only; never written to a model or a deck)."""
    if family(tables) == "SWOF":
        return list(tables.get("swof") or []), list(tables.get("sgof") or [])
    swfn, sgfn, sof3 = (_by_sat(tables.get(t), k) for t, k in (("swfn", "sw"), ("sgfn", "sg"), ("sof3", "so")))
    swof, sgof = [], []
    for s in sorted(set(swfn) | set(sgfn)):
        o = sof3.get(s, [])
        so, krow, krog = [r["so"] for r in o], [r["krow"] for r in o], [r["krog"] for r in o]
        w = swfn.get(s, [])
        swco = w[0]["sw"] if w else 0.0
        swof += [{"satnum": s, "sw": r["sw"], "krw": r["krw"], "krow": _interp(1 - r["sw"], so, krow),
                  "pcow": r["pcow"]} for r in w]
        sgof += [{"satnum": s, "sg": r["sg"], "krg": r["krg"], "krog": _interp(1 - r["sg"] - swco, so, krog),
                  "pcog": r["pcog"]} for r in sgfn.get(s, [])]
    return swof, sgof
