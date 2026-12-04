A real special-core-analysis report and a field's contacts reach the res model: all 38 checks pass, Norne's five equilibration regions included.

**Data.** Sodir's 31/2-5 SCAL report (Core Laboratories UK, for Norske Shell): plugs 9B (7,785 mD) and 5B (1,004 mD), tested water-oil and gas-oil, as SATNUM 1 and 2; no capillary pressure measured. Contacts from Norne's EQUIL (opm-tests): EQLNUM 1 (datum 2,582 m at 268.56 bar, OWC 2,692 m), and all five regions for the per-region case. The geo model under it is the test suite's synthetic one, moved 580 m down: a carrier, not data under test.

**Process.** Three workbooks (`type_scal_31_2_5.py`, `fit_corey_31_2_5.py`): the **measured** tables as printed; **Corey** parameters fitted to them (derived: least squares, rms 0.01–0.035); and the measured tables **completed by hand** with an SGOF end point from the fit. Each is loaded with Norne's contacts and the res model built; then two broken workbooks (no unit system, Sw not increasing) and Norne's five contact sets. `testing/scal_contacts_check.py`.

|  | Measured | Corey | Completed by hand |
| --- | --- | --- | --- |
| Data manager | not ready: a required gap per SATNUM asks for the SGOF end point (Sorg) | ready | ready |
| Stored, read back (rock types, contacts and their source) | — | pass | pass |
| Res built: SWOF per SATNUM, EQUIL from Norne | — | pass | pass |
| Assumptions: nothing invented; a blank Pc said | — | pass | pass |
| Five EQUIL regions: stored, read back, EQUIL per EQLNUM | pass (Corey workbook) |  |  |

**Found and fixed.** Contacts couldn't be read back ([#98](https://github.com/agugun/arsnt/issues/98)); a blank Pc became 0 silently ([#99](https://github.com/agugun/arsnt/issues/99)); an SGOF ending above kro 0 passed as ready, then failed in the validator ([#100](https://github.com/agugun/arsnt/issues/100)); Corey with Sgc 0 crashed the build ([#101](https://github.com/agugun/arsnt/issues/101)); contacts per EQLNUM couldn't be loaded ([#102](https://github.com/agugun/arsnt/issues/102)).
