#!/usr/bin/env python3
"""Production history on real data, through to the well history (TC-06; testing/data-management.md): the case's code is arsnt/verify/tc06_history.py, where its docstring says
what it checks. `arsnt verify TC-06` runs it with a report.

  testing/history_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS history" or exits 1.
"""
import sys

from _case import simple

if __name__ == "__main__":
    sys.exit(simple("TC-06", "tc06_history", "history", "history"))
