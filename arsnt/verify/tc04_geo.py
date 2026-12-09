"""Geo inputs on real data, through to the geo model (#59, #267; testing/data-management.md).

Volve's raw data (Equinor's data village, Equinor Open Data Licence): the OpenWorks well picks, EDM's wells and
definitive surveys, every petrophysical LAS of the extract (15/9-F-1 C, F-11, F-12, F-14), and the Hugin's depth
horizons. Two studies:
  GEO_INPUTS  the picks, EDM and the LAS files as they came
      stored:    each pick's x, y and TVDSS as in the export, the picks left out said; each LAS byte for byte, tied
                 to its well
      gaps:      porosity looked for per well: F-1 C and F-12 have it (PHIF), F-11 and F-14 don't, and that is said
  VOLVE_GEO   what a geo model of the Hugin needs, with the engineer's geo.json (Hugin top to base, 10 layers, the
              top from its depth horizon)
      consumed:  geo ready and built; the logs in MD placed in TVD with EDM's surveys, porosity from PHIF; how far the
                 depth horizon is from the tops said

  testing/geo_inputs_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS geo inputs" or exits 1.
"""
from __future__ import annotations

from pathlib import Path

from . import tc09_volve as volve
from .core import call, workspace

CASE = "TC-04"
TITLE = "Geo inputs: tops, LAS logs, horizons, grid spec (Volve)"
SAMPLES = ['volve-raw']


def inbox() -> list[str]:
    """GEO_INPUTS' inbox: the picks, EDM and every LAS of the extract (the case folder volve-geo has the same)."""
    return [volve.PICKS, volve.EDM, *(p.relative_to(volve.RAW).as_posix() for p in sorted(volve.RAW.rglob("*"))
                                      if p.suffix.lower() == ".las" and "Well_logs_pr_WELL" in p.parts)]


def run(ws: Path) -> None:
    volve.need_raw()
    cfg, con = workspace(ws)
    name = "GEO_INPUTS"
    files = inbox()
    print(f"\n== {name}: Volve's picks, EDM and {len(files) - 2} LAS files as they came")
    volve.new_study(cfg, name, "#59: geo inputs on Volve's raw data", files)
    call(cfg, "data", "start_task", name=name)
    m = call(cfg, "data", "load_study_data", name=name)
    volve.tops(cfg, con, name, m)
    volve.logs(cfg, con, name, m)
    volve.geo(cfg, con)
