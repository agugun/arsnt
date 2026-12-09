"""SPE10 Model 2 rebuilt and run (#267): the tenth SPE comparative solution project's fine model, 60 x 220 x 85
cells (1.1 million), a waterflood with one injector and four producers, 2000 days.

Its deck (OPM's opm-tests, ODbL; the permeability and porosity are public domain, Christie and Blunt, SPE 72469) is
read into a study, rebuilt, compared with its source deck (study compare, as TC-02 does for the smaller decks), and
run in OPM Flow. opm-tests holds no machine-readable reference for Model 2 (only plots
against the published results), so the run's end is reported, not compared: what passes or fails is the chain, the
deck rebuilt from 1.1 million cells, initialised and run to its end. OPM Flow 2026.04 refuses the published
saturation end-points by a rounding (SOGCR -5.6e-17 in its consistency check, the source deck too), so the study
turns that check off (arsnt study flow-options --check-satfunc-consistency=false). A long run (OPM's notes: it needs the CPR
preconditioner), so it runs only when named: arsnt verify SPE10.
"""
from __future__ import annotations

from pathlib import Path

from .core import measure, workspace
from .norne_eclipse import case_folder, rebuild_and_run
from .tc02_decks import compare as compare_with_source

CASE = "SPE10"
TITLE = "SPE10 Model 2 rebuilt and run in OPM Flow (reported)"
SAMPLES = ["opm-tests"]
NAME = "SPE10_RUN"
DECK = "opm-tests/spe10/SPE10-MOD02-01.DATA"
FLOW_OPTIONS = ["--check-satfunc-consistency=false"]   # the published end-points fail Flow's check by a rounding


def run(ws: Path) -> None:
    import numpy as np
    from opm.io.ecl import ESmry
    cfg, con = workspace(ws)
    smspec = rebuild_and_run(cfg, con, NAME, Path(DECK).name, "#267: SPE10 Model 2 rebuilt and run",
                             timeout_s=6 * 3600, inbox=case_folder("spe10") / "inbox", flow_options=FLOW_OPTIONS)
    compare_with_source(con, NAME)
    if not smspec:
        return
    sm = ESmry(str(smspec))
    for key, label, unit in (("FOPT", "oil produced at the end (FOPT)", "stb"),       # the deck is in FIELD units
                             ("FWPT", "water produced at the end (FWPT)", "stb"),
                             ("FWCT", "water cut at the end (FWCT)", ""),
                             ("FPR", "average pressure at the end (FPR)", "psia")):
        if key in sm.keys():
            measure(f"{key.lower()}_end", float(np.asarray(sm[key], float)[-1]), label, unit, report_only=True)
