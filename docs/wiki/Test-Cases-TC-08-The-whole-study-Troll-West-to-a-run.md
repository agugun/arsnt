One field's data, loaded together, goes through the data manager, the four modelers and the deck builder to an OPM Flow run: 20 of 20 checks, then 5 of 5 once a person accepted the initial state.

**Data.** Troll West in one inbox:

| Input | From | By hand |
| --- | --- | --- |
| Fluid | Sodir's 31/2-14 PVT report (GECO), typed from its pages (`type_pvt_31_2_14.py`) | C10+ density 0.911, derived from the stock-tank oil's density: the report gives none |
| Geo | TC-04's logs (interpreted), Sodir's tops and surveys; 10 + 10 layers, 125 m cells, SATNUM by zone | — |
| Contacts | Sodir's wellbore history of 31/2-5: GOC 1,547 m, OWC 1,568 m TVDSS (31/2-10 and 31/2-17 B agree) | datum at the GOC at the bubble point, 157.0 barg |
| SCAL | TC-03's Corey workbook (31/2-5) | — |
| Wells | TC-05's wellheads | a **development plan**, not data (`troll_development_plan.py`): two horizontal producers at 1,560 m TVDSS, 1,000 m perforated each, ORAT 1,500 Sm³/d, BHP ≥ 130 bar |

**Process.** `testing/whole_study_check.py` runs in two phases. Phase 1 loads everything, runs the checks below and the builds, and stops at the deck's initial state. A person looks at it (`arsnt results open --deck 1 --init`) and accepts it at a terminal (`arsnt review accept-init 1`). Phase 2 (`--after-accept`) completes the deck task and follows the Flow run to its end.

| Check | Result |
| --- | --- |
| Combined checks hold; each broken case reported (no porosity log, perforation beyond its survey, producer with injection) | pass; OWC vs SW logs can't run (no SW curve) |
| All four modelers ready; `complete_task` records the row counts and unlocks fluid, geo and well | pass |
| A request from fluid to data blocks fluid, reopens data, is resolved | pass |
| A log edited in `data/` is refused, named by `verify`, cleared by a reload | pass |
| Fluid: the tolerance miss (Bo −3.0 %, Rs +11.0 %) stops for the engineer's decision | pass; accepted |
| Models and deck built; the deck initialises (201 million Sm³ of oil, 158.3 bar) and waits | pass |
| `accept-init` refuses without a person; accepted by a person | pass |
| Flow runs the 10 years to the end (79 s); both producers produce oil | pass: P1 0.058, P2 0.152 million Sm³ |

The run checks the chain, not the field: with 10 layers over the 200 m Sognefjord zone, the 21 m oil leg and the GOC share one layer, so the producers draw the gas cap (3.3 and 1.0 billion Sm³ of gas). An engineer would refine the layers around the oil leg.

**Found and fixed.** `arsnt results open` printed a traceback for a deck the workspace doesn't have ([#133](https://github.com/agugun/arsnt/issues/133)). **Open:** the 31/2-14 fluid misses Bo and Rs after regression, likely from the derived C10+ density and generalized C7–C9; an inbox subfolder named after a category is filed twice over (`data/logs/logs/`).
