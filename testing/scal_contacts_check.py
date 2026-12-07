#!/usr/bin/env python3
"""SCAL workbooks and contacts on real data, through to the res model (TC-03; testing/data-management.md): the case's code is arsnt/verify/tc03_scal.py, where its docstring says
what it checks. `arsnt verify TC-03` runs it with a report.

  testing/scal_contacts_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS SCAL and contacts" or exits 1.
"""
import sys

from _case import simple

if __name__ == "__main__":
    sys.exit(simple("TC-03", "tc03_scal", "SCAL and contacts", "scal-contacts"))
