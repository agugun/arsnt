"""SPE3 rebuilt and run, against Eclipse (#267): the third SPE comparative solution project, gas cycling of a
retrograde gas condensate, as OPM's black-oil deck (vaporised oil, VAPOIL), 9 x 9 x 4 cells, 15 years.

Its deck (OPM's opm-tests, ODbL) is read into a study, its four models are rebuilt from it, the deck is built from the
models, and OPM Flow runs it. The run is compared with the Eclipse run that ships with opm-tests
(spe3/eclipse-simulation), at Eclipse's report times, as NORNE-ECL compares Norne: field oil, water and gas produced,
gas injected, the average pressure, and each producer's oil, reported as they are, not behind a pass mark. What
passes or fails is the chain: the deck rebuilt, initialised, and run to its end.
"""
from __future__ import annotations

from pathlib import Path

from .core import workspace
from .norne_eclipse import case_folder, compare, rebuild_and_run

CASE = "SPE3-ECL"
TITLE = "SPE3 rebuilt and run in OPM Flow, against Eclipse"
SAMPLES = ["opm-tests"]
NAME = "SPE3_RUN"
DECK = "opm-tests/spe3/SPE3CASE1.DATA"
ECLIPSE = "opm-tests/spe3/eclipse-simulation/SPE3CASE1.SMSPEC"


def run(ws: Path) -> None:
    cfg, con = workspace(ws)
    folder = case_folder("spe3")              # its inbox copied into the study's, as a person would (#267)
    smspec = rebuild_and_run(cfg, con, NAME, Path(DECK).name, "#267: SPE3 rebuilt and run, against Eclipse",
                             inbox=folder / "inbox")
    if smspec:
        compare(smspec, folder / "reference" / Path(ECLIPSE).name, NAME, CASE)
