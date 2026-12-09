"""A whole study from raw data, taken to a deck that OPM Flow runs (#64, #95, #267; testing/data-management.md).

Volve (Equinor's data village and its reservoir model, Equinor Open Data Licence). From the raw data: the wells and
surveys (EDM, tied to the picks in depth), the tops, the logs, the BCU and Hugin horizons, the perforations and the
production history. Where the raw data stops, from Volve's deck as ARSNT reads it (study VOLVE_DECK), filled in as an
engineer would and said so (REVERSE-ENGINEERED from the deck, not measured): the fluid (the deck's PVT tables of the
region with the most pore volume), SCAL (its SWFN, SGFN, SOF3 as SWOF, SGOF), the contacts and rock of that region,
the type of the perforated wells with no production, and the perforations of the producers the export lacks (the
deck's connections as MD along the tied survey).

  - fluid, geo, res and well built from the study's data, the deck built from them
  - its initial state waits for a person; arsnt verify accepts it on the reference match (its own workspace)
  - OPM Flow runs it to its end; the producers produce oil, against the history the deck gave Flow

  testing/whole_study_check.py [--ws DIR] [--keep]           phase 1: up to the initial state
  arsnt review accept-init <deck>                            you, at a terminal
  testing/whole_study_check.py --ws DIR --after-accept       phase 2: Flow runs it

Prints PASS or FAIL per check; ends with "PASS whole study" or exits 1.
"""
from __future__ import annotations

from pathlib import Path

from . import tc09_volve as volve
from .core import workspace

CASE = "TC-08"
TITLE = "The whole study from raw data: Volve to a run"
SAMPLES = ['volve-raw', 'volve']
WAITING = volve.WAITING


def _run(cfg, con) -> None:
    volve.whole(cfg, con)


def after_accept(cfg) -> None:
    volve.after_accept(cfg)


def run(ws: Path) -> None:
    """Phase 1; the initial state accepted on the reference match (verify's own workspace); phase 2."""
    from .core import reference_accept
    volve.need_raw()
    if not volve.DECK.is_file():
        raise SystemExit(f"VOLVE_DECK={volve.DECK}: no deck (arsnt samples fetch volve --databricks <profile>, "
                         "or --from ...)")
    cfg, con = workspace(ws)
    _run(cfg, con)
    if WAITING and reference_accept(cfg, con, WAITING["deck_id"]):
        after_accept(cfg)
