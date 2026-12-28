# SPE9.DATA

The second deck of the initialization QC gate (#622): SPE's ninth comparative solution project (Killough, 1995), as
OPM keeps it. 24 x 25 x 15 cells, FIELD units, oil, water, gas and dissolved gas; 26 wells over 900 days.

- **Source:** OPM's opm-tests, `spe9/SPE9.DATA`, `spe9/TOPSVALUES.DATA` and `spe9/PERMVALUES.DATA` at commit
  `3cc7aa8e2aab749bdf48ab7d37afd63d471422c9` (https://github.com/OPM/opm-tests), the commit `arsnt samples fetch
  opm-tests` takes. Later commits change a PVTO record and the summary list: this is the copy the samples give users.
- **Licence:** the Open Database License (ODbL 1.0, http://opendatacommons.org/licenses/odbl/1.0/); its contents
  under the Database Contents License (DbCL 1.0, http://opendatacommons.org/licenses/dbcl/1.0/). The deck's own header
  says so, and is kept unchanged.
- **Credit:** OPM, the Open Porous Media initiative; Copyright (C) 2015 Statoil.
- **Checksums (sha256),** as recorded for the SPE9 case in `arsnt/samples/cases.json` (`tests/test_m3_gate.py` checks
  them):
  - `SPE9.DATA` `702177718d151eafaf365f236c3b177660d05079096cc5f29ca785768f9d5fff`
  - `TOPSVALUES.DATA` `a6f4b0a7075f22a0790f37f5e921500d682581c3ef91bf5484ca81833108d50d`
  - `PERMVALUES.DATA` `355dfe63d2ee7bd8f420701319a1dc55ff4a9c472700687dfb0551fa3b77e381`
