Norne's deck comes with the results of a commercial simulator run (Eclipse 2014.2, in opm-tests). `arsnt verify` builds the full-field deck in a study from its case folder (the norne folder's inbox, with Eclipse's run in reference/) (`data from-deck`, `study build`), runs it to its end with OPM Flow (about 5 minutes), and compares the two runs over the whole history. The differences are reported, not a pass mark: two simulators on one deck don't agree exactly, and the tolerance only says when a difference has moved enough to be worth a look. The NORNE-ECL table lists each regression reference first, followed by the measured difference in the ARSNT 1.2.0 [<u>engineering report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-verify-1.2.0.md) (OPM Flow 2026.10).

| Value | Reference / measured (Flow 2026.10) | Tolerance |
|----|----|----|
| Field oil produced (FOPT) | −0.18 % / −0.175 % | ±0.5 points |
| Field water produced (FWPT) | +0.39 % / +0.387 % | ±0.5 points |
| Field gas produced (FGPT) | −0.10 % / −0.096 % | ±0.5 points |
| Field water injected (FWIT) | +0.07 % / −0.082 % | ±0.5 points |
| Field gas injected (FGIT) | 0.0 % / 0.0 % (rate control in both) | ±0.5 points |
| Field pressure (FPR), largest difference and at the end | 1.07 bar for both / 0.225 bar maximum and 0.083 bar at the end | ±1.0 bar |
| Oil produced per well (WOPT), median of the absolute differences | 0.31 % / 0.313 % | ±0.5 points |

The earlier comparison reported +7.9 % for K-3H. In the 1.2.0 report the difference was +8.154 % on a small volume. Compare well volumes alongside percentages. Agreement between simulators does not establish field accuracy.

**SPE3** (SPE3-ECL): the third SPE comparative project, gas cycling of a retrograde gas condensate, as OPM's black-oil deck (9 × 9 × 4 cells, 15 years), compared the same way from its case folder. Eclipse's run in opm-tests keeps only oil vectors: field oil produced −0.03 %, and the one producer's oil 0.03 %, each with ±0.5 points.

**SPE10 Model 2** (SPE10): 60 × 220 × 85 cells (1.1 million), read into a study, rebuilt, compared with its source deck and run, only when named. opm-tests holds no machine-readable reference for it, so its run's end is reported, not compared. OPM Flow 2026.04 refuses its OLDTRAN keyword, which the import now drops and says, and its saturation end-points, which fail Flow's consistency check by a rounding (SOGCR −5.6e-17, the original deck too). The study turns that check off for every Flow run of its decks (arsnt study flow-options SPE10_RUN --check-satfunc-consistency=false, its first step). On 8 December 2026 it passed 10 of 10 checks: Flow ran the rebuilt deck to its end in 33 minutes, reporting 2,874,404 stb of oil (FOPT), 7,045,901 stb of water (FWPT), a water cut of 0.905 and 4,573 psia (FPR).
