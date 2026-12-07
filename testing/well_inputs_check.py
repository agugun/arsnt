#!/usr/bin/env python3
"""Well inputs on real data: wellheads and deviation surveys (TC-05; testing/data-management.md): the case's code is arsnt/verify/tc05_wells.py, where its docstring says
what it checks. `arsnt verify TC-05` runs it with a report.

  testing/well_inputs_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS well inputs" or exits 1.
"""
import sys

from _case import simple

if __name__ == "__main__":
    sys.exit(simple("TC-05", "tc05_wells", "well inputs", "well-inputs"))
