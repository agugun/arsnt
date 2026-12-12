![Test Cases illustration 4](images/test-cases-004-7b98927a3862.png)

*Figure T-4. Deck-to-study reconstruction and verification.*

A real deck read into a study gives back its four models and the same deck: SPE1, SPE3, SPE9 and Norne pass all 148 checks; Volve's passes its 35, then 6 once a person has accepted its initial states (since \#92 and \#93).

**Data.** SPE1, SPE3, SPE9 and Norne from OPM's opm-tests (ODbL; SPE10 Model 2's 1.1 million cells are a case of their own, SPE10); Volve's VOLVE_2016 deck and its 32 includes from Equinor. Nothing is typed: the data manager reads each deck itself.

**Process.** `testing/deck_study_check.py `--decks spe1,spe3,spe9,norne,volve, in a new workspace: `arsnt data from-deck` (a check, then the load) and `data verify`; the four models and the deck rebuilt; `study compare --deck-only`; then `data from-study` into a second study; and a changed source file, which must stop it. The compare passes when every difference left is a drop the import reported (items OPM Flow refuses, such as Volve's EQLOPTS QUIESC and MOBILE and PRIORITY), named with the check. A deck whose initial state has warnings (Volve) waits for a person: the script stops, says what to look at and accept, and the same command with --after-accept, in the same --ws, completes the deck tasks and runs the compares.

|  | SPE9 | Norne |
|----|----|----|
| Grid (active cells) | 24 × 25 × 15 (9,000) | 46 × 112 × 22 (44,927) |
| Wells | 26 | 36 |
| Table rows stored | 198 in 13 tables | 5,773 in 15 tables |
| Models rebuilt, deck compared | all four; the source deck again | all four; the source deck again |
| `from-study` | the same | the same; stops on a changed `EQLNUM.INC` |

**Found and fixed.** The study's period wasn't read back after loading a deck ([<u>\#90</u>](https://github.com/agugun/arsnt/issues/90)); `data from-deck --json` printed text before its JSON ([<u>\#91</u>](https://github.com/agugun/arsnt/issues/91)). **Fixed in 0.6.0:** OPM's parser stopped on Volve's extra ROCK and RSVD records, which Eclipse accepts ([<u>\#92</u>](https://github.com/agugun/arsnt/issues/92)), and the importer refused a deck whose active cells change by MINPV/PINCH (386,892 → 203,522) ([<u>\#93</u>](https://github.com/agugun/arsnt/issues/93)).
