"""Well inputs on real data: wellheads, surveys, perforations, read the way the well modeler reads them (#60, #267;
testing/data-management.md).

Volve's raw data (Equinor's data village, Equinor Open Data Licence): EDM.XML (the wells, their wellheads and KB,
and the definitive surveys in metres, TVDSS), the OpenWorks perforations and the daily production workbook (each
well's type and phase).
  stored:    every named wellbore with its wellhead and KB; the surveys as EDM gives them; the perforations, the
             undated ones from the well's first production (#190)
  read back: type and phase from the production workbook (#203)
  consumed:  the well modeler reads them: a trajectory for each completed well with a survey

  testing/well_inputs_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS well inputs" or exits 1.
"""
from __future__ import annotations

from pathlib import Path

from . import tc09_volve as volve
from .core import call, workspace

CASE = "TC-05"
TITLE = "Well inputs: wellheads, surveys, perforations (Volve)"
SAMPLES = ['volve-raw']
INBOX = [volve.EDM, volve.PERFS, volve.PRODUCTION]       # the case folder volve-wells has the same


def run(ws: Path) -> None:
    volve.need_raw()
    cfg, con = workspace(ws)
    name = "WELL_INPUTS"
    print(f"\n== {name}: Volve's EDM, perforations and production workbook as they came")
    volve.new_study(cfg, name, "#60: well inputs on Volve's raw data", INBOX)
    call(cfg, "data", "start_task", name=name)
    m = call(cfg, "data", "load_study_data", name=name)
    volve.wells(cfg, con, name, m)
