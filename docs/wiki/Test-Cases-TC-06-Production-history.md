Norne's per-well history, as a plain monthly table, reaches the well model with every well and phase exact, WAG injectors' gas included: all 7 checks pass.

**Data.** Norne's history from OPM's opm-tests: the Eclipse run's history vectors (oil, water and gas produced) and its injection (water and gas, from the schedule's reported rates), 36 wells, November 1997 to December 2006; 9 injectors, 4 of them WAG. Case folder: norne (the history is derived from its deck's Eclipse run by arsnt samples derive).

**Process.** `norne_history_table.py` writes it as a person would (format only): Wellbore, Month, Oil (Sm3), Water (Sm3), Gas (Sm3), Water injected (Sm3), Gas injected (Sm3), Days on; 1,626 well-months, summing to the run's totals within 0.3 Sm³. `testing/history_check.py` loads it with a wells table, then a copy where a producer reports injection.

| Check | Result |
|----|----|
| Stored: one row per well and month; the original filed; units with the source | pass: 1,626 rows |
| Read back: totals per well and phase | pass: exact |
| Consumed: the well history gives the run's totals per well and phase | pass: exact |
| Consumed: the WAG injectors keep both water and gas | pass: 8.68 billion Sm³ of gas kept |
| Combined: production vs well types holds; a producer given injection is reported | pass |

**Found and fixed.** Column names with units ("Oil (Sm3)", "Month", "Days on") weren't read, and the table was only listed as not recognised ([<u>\#123</u>](https://github.com/agugun/arsnt/issues/123)); a WAG injector's history kept one phase and lost all of Norne's gas injection ([<u>\#124</u>](https://github.com/agugun/arsnt/issues/124)).
