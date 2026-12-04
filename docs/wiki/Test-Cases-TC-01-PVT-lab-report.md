A scanned PVT report goes through the data manager to the fluid modeler, which now builds it within every tolerance (Bo −1.4 %, Rs +2.4 %, viscosity +5.5 %).

**Data.** Sodir's report on well 15/12-4 (Statoil Lab, FMT test 4B, 1984): a black oil at 120 °C, Pb 256.1 barg; composition to C10+ (MW 287.8, density 0.877), single flash, 18 CCE, 9 DL and 17 viscosity points. No separator tests, no water salinity.

**Process.** The report is typed into the PVT template from its page images (`type_pvt_15_12_4.py`): gauge pressures as printed, the single flash as the separation, C7–C9 without SG (the report gives none). Then `arsnt data load` and `arsnt study build fluid`.

| Check | Result |
| --- | --- |
| Check: fluid ready, only warnings (gauge, generalized C7–C9 SG, default table range) | pass |
| Stored: 1 sample, 14 components, 18 CCE, 9 DL, 17 viscosity and 1 separator rows, pressures + 1.01325 bar | pass |
| Read back: `fluid_sample` gives the same numbers | pass |
| Consumed: the fluid model built, Psat within 2 %, QC against CCE, DL, viscosity and flash | pass: Psat +0.1 %, 24 pass, 2 warn, 0 fail |

**Found and fixed.** `study build fluid` couldn't accept a tolerance miss ([#70](https://github.com/agugun/arsnt/issues/70)); the volume shift didn't reach Bo ([#71](https://github.com/agugun/arsnt/issues/71)); a blank salinity became 0 ppm silently ([#72](https://github.com/agugun/arsnt/issues/72)); oil viscosity is now regressed to the lab points, +52 % → +5.7 % ([#73](https://github.com/agugun/arsnt/issues/73)); the DL Rs now counts liberated gas as labs do ([#82](https://github.com/agugun/arsnt/issues/82)); and the modeler regresses the EOS to the DL when Bo or Rs miss ([#84](https://github.com/agugun/arsnt/issues/84)). A gas condensate report (15/9-11) is out of scope: the modeler builds black oils ([#74](https://github.com/agugun/arsnt/issues/74), an idea).
