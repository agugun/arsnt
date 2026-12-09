#!/usr/bin/env python3
"""Volve's raw data through the data manager: one real field with every type together, stored, read back and
consumed (TC-09, #95; testing/data-management.md): the case's code is arsnt/verify/tc09_volve.py, where its docstring
says what it checks. Needs Volve's raw data (arsnt samples fetch volve-raw --from ..., or $VOLVE_RAW). Its parts are
cases of their own: the geo model TC-04 (geo_inputs_check.py), the wells TC-05, the files TC-07, the whole study to a
run TC-08 (whole_study_check.py).

  testing/volve_raw_check.py [--ws DIR] [--keep]

Prints PASS or FAIL per check; ends with "PASS volve raw" or exits 1.
"""
import sys

from _case import simple

if __name__ == "__main__":
    sys.exit(simple("TC-09", "tc09_volve", "volve raw", "volve-raw"))
