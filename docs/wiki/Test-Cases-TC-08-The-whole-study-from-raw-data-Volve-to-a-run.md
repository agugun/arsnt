Volve's raw data, loaded together, goes through the data manager, the four modelers and the deck builder to an OPM Flow run, with what the raw data lacks taken from Volve's own deck and marked so: 18 of 18 checks (8 December 2026).

**Data.** The case folder volve-whole: TC-09's extract as Equinor gives it (original); EDM's wells, EDM's surveys tied to the picks in depth, and the perforations and production in a study's form (derived); and three files made from Volve's deck (reverse-engineered: from a simulation deck, not measured): geo.json's contacts, rock and SCAL (the deck's EQLNUM 5 and SATNUM 1), the types of the wells the raw data doesn't type (F-1 B an injector, F-11 B a producer), and the perforations the export lacks (F-1 C, F-15 D). The fluid is built from the deck's PVTNUM 5 tables, not from an inbox file: no command does that yet, and the folder's README says so.

**Process.** `arsnt verify TC-08` (or testing/whole\_study\_check.py): the study started with arsnt study init, its inbox loaded, Volve's deck read for its fluid, the four models built and approved, the deck built and initialised. verify accepts the initial state in its own workspace when it matches the reference; the script stops there for a person instead, and `--after-accept` goes on. Then Flow runs 2007 to 2016.

| Check | Result |
| --- | --- |
| The deck read; fluid from its PVTNUM 5 validated and approved | pass |
| Geo, res and well ready from the raw data and the deck's part; no well produces without a perforation | pass |
| Geo, res and well built and approved; the wells get deck names | pass |
| The deck built, validated, initialised; it waits for its initial state to be accepted | pass: 89.3 million Sm³ of oil in place, 327 bar |
| The initial state matches the reference, and is accepted | pass: FOIP, FGIP, FWIP within 0.1 %, FPR within 0.1 bar |
| Flow runs the deck to its end; the producers produce oil | pass: F-12 4.30, F-14 2.12, F-11 B 0.47, F-1 C 0.32, F-15 D 0.17 million Sm³ |

The run checks the chain, not a history match: 7.4 million Sm³ of oil against 11.2 in the history, from one of the deck's eleven PVT, SCAL and equilibration regions and porosity from two wells' logs. TC-09 says how EDM's surveys and OpenWorks' picks were made to agree.

**Found and fixed** before 1.0, on the earlier whole study: arsnt results open printed a traceback for a deck the workspace doesn't have (#133).
