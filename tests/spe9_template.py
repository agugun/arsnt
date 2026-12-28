"""The SPE9 study the initialization gate tests start from (#622): SPE9's deck and the two files it includes read into
a study, its four models built from it and approved by a person, its deck built and its initial state waiting for
acceptance, the way tests/spe1_template.py makes SPE1's. Built once per test run and copied for each test.

The deck is OPM's (tests/data/spe9/NOTICE.md): 24 x 25 x 15 cells, FIELD units, 26 wells.
"""
from __future__ import annotations

from pathlib import Path

from tests import template as T

FOLDER = Path(__file__).with_name("data") / "spe9"
DECK = FOLDER / "SPE9.DATA"
INCLUDES = (FOLDER / "TOPSVALUES.DATA", FOLDER / "PERMVALUES.DATA")
STUDY = "SPE9"


def _build(folder: Path) -> dict:
    from arsnt.core import db
    from arsnt.core.config import Config
    from tests.spe1_template import build
    cfg = Config(database=folder / "opm.db", file_store=folder / "files")
    db.init_db(cfg.database)
    for sub in ("inbox", "qc"):
        (cfg.file_store / sub).mkdir(parents=True, exist_ok=True)
    return build(cfg, STUDY, DECK, "Gate the initialization QC on sample data: SPE9 from its deck", INCLUDES)


def clone(cfg) -> dict:
    """SPE9's four models approved, its deck built and its initial state waiting for acceptance, in cfg's workspace
    (a copy of the run's template)."""
    return T.clone(cfg, "spe9", _build)
