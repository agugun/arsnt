"""A fluid model's tables in another unit system (#368): a deck takes its unit system from its geo model, and a fluid
model keeps the one it was made or imported in (the fluid modeler's are METRIC, a FIELD deck's fluid is FIELD), so
the deck builder converts the fluid's tables when the two differ.

The factors are OPM's unit definitions (opm-common's Units.hpp): a foot is 0.3048 m, a psi 6894.757293168361 Pa, a
stock tank barrel 0.158987294928 m3, a pound 0.45359237 kg. Each column says what it holds; a quantity is the factor
from METRIC to FIELD (a FIELD value is the METRIC one times it).
"""
from __future__ import annotations

FT = 0.3048                                  # m
PSI = 6894.757293168361 / 1e5                # bar
STB = 0.158987294928                         # m3
MSCF = 1000 * FT ** 3                        # m3 (1000 scf)
LB = 0.45359237                              # kg

TO_FIELD = {
    "pressure": 1 / PSI,                     # bar -> psia
    "compressibility": PSI,                  # 1/bar -> 1/psi
    "depth": 1 / FT,                         # m -> ft
    "rs": STB / MSCF,                        # sm3/sm3 -> Mscf/stb
    "rv": MSCF / STB,                        # sm3/sm3 -> stb/Mscf
    "bg": MSCF / STB,                        # rm3/sm3 -> rb/Mscf
    "density": FT ** 3 / LB,                 # kg/m3 -> lb/ft3
    "same": 1.0,                             # Bo, Bw (rm3/sm3 = rb/stb), viscosity (cP), region numbers
}

# what each fluid table column holds; a column not listed (an id, a region, a flag) is kept as it is
COLUMNS = {
    "pvto": {"rs": "rs", "pressure": "pressure"},
    "pvtg": {"pressure": "pressure", "rv": "rv", "bg": "bg"},
    "pvdo": {"pressure": "pressure"},
    "pvdg": {"pressure": "pressure", "bg": "bg"},
    "pvtw": {"p_ref": "pressure", "cw": "compressibility", "viscosibility": "compressibility"},
    "density": {"oil": "density", "water": "density", "gas": "density"},
    "rsvd": {"depth": "depth", "rs": "rs"},
    "pbvd": {"depth": "depth", "pb": "pressure"},
}
SYSTEMS = ("METRIC", "FIELD")


def factor(quantity: str, frm: str, to: str) -> float:
    """The factor taking a quantity from unit system frm to to (METRIC or FIELD)."""
    if frm not in SYSTEMS or to not in SYSTEMS:
        raise ValueError(f"unit systems METRIC and FIELD only, not {frm} -> {to}")
    f = TO_FIELD[quantity]
    return 1.0 if frm == to else f if to == "FIELD" else 1 / f


def convert_fluid(fluid: dict, to: str) -> dict:
    """A copy of fluid (header and tables, as get_model gives them) in unit system to. Its header says the unit system
    it is now in and the one it was stored in (unit_system_stored)."""
    frm = fluid["header"]["unit_system"]
    if frm == to:
        return fluid
    tables = {}
    for t, rows in fluid["tables"].items():
        cols = COLUMNS.get(t, {})
        tables[t] = [{k: (v * factor(cols[k], frm, to) if k in cols and v is not None else v) for k, v in r.items()}
                     for r in rows]
    return {**fluid, "header": {**fluid["header"], "unit_system": to, "unit_system_stored": frm}, "tables": tables}


def labels(unit_system: str) -> dict[str, str]:
    """The units a person reads for a unit system: depth, pressure and compressibility."""
    return ({"depth": "ft", "pressure": "psia", "compressibility": "1/psi"} if unit_system == "FIELD" else
            {"depth": "m", "pressure": "bar", "compressibility": "1/bar"})
