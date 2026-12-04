A real deck read into a study gives back its four models and the same deck: SPE9 and Norne pass all 74 checks; Volve's deck is refused, for 0.6.0.

**Data.** SPE9 and Norne from OPM's opm-tests (ODbL); Volve's VOLVE\_2016 deck and its 32 includes from Equinor. Nothing is typed: the data manager reads each deck itself.

**Process.** `testing/deck_study_check.py --decks spe9,norne,volve`, in a new workspace: `arsnt data from-deck` (a check, then the load) and `data verify`; the four models and the deck rebuilt; `study compare --deck-only`; then `data from-study` into a second study; and a changed source file, which must stop it.

|  | SPE9 | Norne |
| --- | --- | --- |
| Grid (active cells) | 24 × 25 × 15 (9,000) | 46 × 112 × 22 (44,927) |
| Wells | 26 | 36 |
| Table rows stored | 198 in 13 tables | 5,773 in 15 tables |
| Models rebuilt, deck compared | all four; the source deck again | all four; the source deck again |
| `from-study` | the same | the same; stops on a changed `EQLNUM.INC` |

**Found and fixed.** The study's period wasn't read back after loading a deck ([#90](https://github.com/agugun/arsnt/issues/90)); `data from-deck --json` printed text before its JSON ([#91](https://github.com/agugun/arsnt/issues/91)). **For 0.6.0:** OPM's parser stops on Volve's extra ROCK and RSVD records, which Eclipse accepts ([#92](https://github.com/agugun/arsnt/issues/92)), and the importer refuses a deck whose active cells change by MINPV/PINCH (386,892 → 203,522) ([#93](https://github.com/agugun/arsnt/issues/93)).
