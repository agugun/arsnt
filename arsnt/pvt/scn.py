"""Single carbon numbers (C7-C29) in a lab composition: their generalized properties, for a row whose report
gives no MW or SG. Kept apart from the engine so reading a workbook does not load NeqSim."""
from __future__ import annotations

# Generalized single-carbon-number properties (Katz and Firoozabadi 1978, as tabulated by Whitson 1983):
# carbon number -> (molar mass g/mol, specific gravity). Used only for a C7-C29 row whose lab report gives no
# MW or SG; each value used is reported as a gap and listed in the model's assumptions. Never for the plus fraction.
GENERALIZED_SCN = {
    7: (96.0, 0.722), 8: (107.0, 0.745), 9: (121.0, 0.764), 10: (134.0, 0.778), 11: (147.0, 0.789),
    12: (161.0, 0.800), 13: (175.0, 0.811), 14: (190.0, 0.822), 15: (206.0, 0.832), 16: (222.0, 0.839),
    17: (237.0, 0.847), 18: (251.0, 0.852), 19: (263.0, 0.857), 20: (275.0, 0.862), 21: (291.0, 0.867),
    22: (300.0, 0.872), 23: (312.0, 0.877), 24: (324.0, 0.881), 25: (337.0, 0.885), 26: (349.0, 0.889),
    27: (360.0, 0.893), 28: (372.0, 0.896), 29: (382.0, 0.899),
}
SCN_SOURCE = "generalized single carbon number value (Katz-Firoozabadi)"


def scn_number(name: str) -> int | None:
    """'C8' -> 8 for a single carbon number C7-C29, else None."""
    s = str(name).strip().upper()
    if s.startswith("C") and s[1:].isdigit() and 7 <= int(s[1:]) <= 29:
        return int(s[1:])
    return None


def complete_scn(scn: list[dict]) -> tuple[list[dict], list[str]]:
    """The lab's single-carbon-number rows with any missing MW or SG taken from GENERALIZED_SCN, and one line per
    value taken (for the gaps and the assumptions). The rows keep the lab's order."""
    out, used = [], []
    for r in scn or []:
        n = scn_number(r["name"])
        mw, sg = r.get("mw_g_mol"), r.get("sg")
        if mw is None:
            mw = GENERALIZED_SCN[n][0]
            used.append(f"{r['name']} MW not in the lab report: {mw:g} g/mol, the {SCN_SOURCE}")
        if sg is None:
            sg = GENERALIZED_SCN[n][1]
            used.append(f"{r['name']} SG not in the lab report: {sg:g}, the {SCN_SOURCE}")
        out.append({"name": r["name"], "mol_percent": r["mol_percent"], "mw_g_mol": mw, "sg": sg})
    return out, used
