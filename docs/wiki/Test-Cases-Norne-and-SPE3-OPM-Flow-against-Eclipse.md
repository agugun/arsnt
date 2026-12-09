Norne's deck comes with the results of a commercial simulator run (Eclipse 2014.2, in opm-tests). `arsnt verify` builds the full-field deck in a study from its case folder (the norne folder's inbox, with Eclipse's run in reference/) (`data from-deck`, `study build`), runs it to its end with OPM Flow (about 5 minutes), and compares the two runs over the whole history. The differences are reported, not a pass mark: two simulators on one deck don't agree exactly, and the tolerance only says when a difference has moved enough to be worth a look.

| Value | Flow against Eclipse | Tolerance |
| --- | --- | --- |
| Field oil produced (FOPT) | −0.18 % | ±0.5 points |
| Field water produced (FWPT) | +0.39 % | ±0.5 points |
| Field gas produced (FGPT) | −0.10 % | ±0.5 points |
| Field water injected (FWIT) | +0.07 % | ±0.5 points |
| Field gas injected (FGIT) | 0.0 % (under rate control in both) | ±0.5 points |
| Field pressure (FPR), largest difference and at the end | 1.07 bar | ±1.0 bar |
| Oil produced per well (WOPT), median of the absolute differences | 0.31 % | ±0.5 points |

The report lists every well. K-3H differs most, +7.9 %, on a small volume. Neither run is the truth: the comparison shows that ARSNT's study of a real deck (the deck it writes back, the run, and the results it reads) matches what the deck's own authors got.

**SPE3** (SPE3-ECL): the third SPE comparative project, gas cycling of a retrograde gas condensate, as OPM's black-oil deck (9 × 9 × 4 cells, 15 years), compared the same way from its case folder. Eclipse's run in opm-tests keeps only oil vectors: field oil produced −0.03 %, and the one producer's oil 0.03 %, each with ±0.5 points.

**SPE10 Model 2** (SPE10): 60 × 220 × 85 cells (1.1 million), read into a study, rebuilt, compared with its source deck and run, only when named. opm-tests holds no machine-readable reference for it, so its run's end is reported, not compared. OPM Flow 2026.04 refuses its OLDTRAN keyword, which the import now drops and says, and its saturation end-points, which fail Flow's consistency check by a rounding (SOGCR −5.6e-17, the original deck too). The study turns that check off for every Flow run of its decks (arsnt study flow-options SPE10\_RUN --check-satfunc-consistency=false, its first step). On 8 December 2026 it passed 10 of 10 checks: Flow ran the rebuilt deck to its end in 33 minutes, reporting 2,874,404 stb of oil (FOPT), 7,045,901 stb of water (FWPT), a water cut of 0.905 and 4,573 psia (FPR).
