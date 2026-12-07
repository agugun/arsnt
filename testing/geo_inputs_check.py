#!/usr/bin/env python3
"""Geo inputs on real data, through to the geo model (TC-04; testing/data-management.md): the case's code is arsnt/verify/tc04_geo.py, where its docstring says
what it checks. `arsnt verify TC-04` runs it with a report.

  testing/geo_inputs_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS geo inputs" or exits 1.
"""
import sys

from _case import simple

if __name__ == "__main__":
    sys.exit(simple("TC-04", "tc04_geo", "geo inputs", "geo-inputs"))
