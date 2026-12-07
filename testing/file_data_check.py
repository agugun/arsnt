#!/usr/bin/env python3
"""File-native data on real files: stored unchanged, catalogued, found by a modeler, opened (TC-07; testing/data-management.md): the case's code is arsnt/verify/tc07_files.py, where its docstring says
what it checks. `arsnt verify TC-07` runs it with a report.

  testing/file_data_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS file data" or exits 1.
"""
import sys

from _case import simple

if __name__ == "__main__":
    sys.exit(simple("TC-07", "tc07_files", "file data", "file-data"))
