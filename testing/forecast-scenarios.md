# Forecast scenarios

A study's forecast cases (#149): its base (the confirmed history match, else the study's run) run on to a later end
date, with the wells as they are or with new wells and controls, then compared in one report. Two fields: Troll West,
a deck built from its models, scripted; and Norne, a verbatim deck with its own history, by hand.

## Troll West, scripted

On the Troll West study of TC-08 (`testing/data-management.md`, "The whole study"), after its phase 2. The script
works on a copy of that workspace, so TC-08's results stay as they are.

```bash
testing/forecast_check.py --from ~/arsnt-testing/whole-troll    # PASS or FAIL per check; a few minutes
```

| Scenario | What it is |
| --- | --- |
| base | the study's two producers, P1 and P2, run on to 2040 under their plan's controls |
| injw | the same, with water injector I1 down-dip at cell (15, 60), completed in layers 1–2 by grid cells (no survey), on RATE 3000 sm³/d with BHP ≤ 200 bar from 2027 |

The workspace has `auto_approve` on, so injw's well version is approved without a person; in a real workspace you
approve it (`arsnt review approve well <id>`), then `arsnt scenario build`.

**Last run (2026-12-06): 11 of 11.**

| Check | Result |
| --- | --- |
| base: created, its deck built, its initial state carried over from the study's deck | pass: carried over from deck 1 (same fluid, geo and res, same fluids in place), accepted by a person |
| A scenario adding a well the base has (P1) is refused | pass: "P1 already in the base well model" |
| injw: its well version approved, its deck built and carried over | pass |
| Both run and their results are stored; both reach 2040-01-01 | pass |
| injw: I1 injects water | pass: 14.1 million sm³ by 2040 |
| injw produces more oil than base | pass: 300,071 against 248,120 sm³ (+21 %) |
| The comparison report is made; the study's forecast task can complete | pass: 5.3 MB |

An injector first placed at (15, 92), layers 8–10, took 5 sm³/d: those layers are tight. The comparison report
shows that at once (its water injection plot is flat), which is what it is for.

## Norne, by hand

Norne imported as a study (NORNE_D, as in `history-match-norne.md`), its deck verbatim: its SCHEDULE as it is, 36
wells and their 1997–2006 history, completions by grid cells and no surveys. Its run (run 1) is the base: a confirmed
match needs a person's decisions, so this case uses the study's run (the matched base is in the unit tests).

```bash
export ARSNT_CONFIG=~/arsnt-testing/norne/arsnt.toml
arsnt study run NORNE_D                                    # the study's run, to 2006-12-01
arsnt scenario create NORNE_D base --end 2015-01-01
arsnt scenario create NORNE_D infill --end 2015-01-01 --data ~/norne-infill --description "infill producer B-5H from 2007"
arsnt scenario run NORNE_D base
arsnt scenario run NORNE_D infill
arsnt scenario compare NORNE_D
```

`~/norne-infill` holds three tables: B-5H, PRODUCER, OIL, group MANI-D1, at cell (17, 50); perforated in layers 5–14
from 2007-01-01; ORAT 1500 sm³/d with BHP ≥ 150 bar.

**Last run (2026-12-06), by hand: as expected.**

| Step | Result |
| --- | --- |
| base: the deck's history kept as it is, run on to 2015; initial state accepted (oil in place 160.8 million sm³) | pass |
| infill: B-5H's WELSPECS, COMPDAT and WCONPROD after the last history date, nothing before it; the well QC passes a well with no survey | pass (failed before the fix: KeyError 'well_name') |
| Both run to 2015-01-01 (about 7 and 6 minutes) | pass |
| The comparison report | pass: base run 67.2, base 75.7, infill 75.3 million sm³ of oil; recovery 41.8, 47.1, 46.8 % |

The infill doesn't pay: B-5H at (17, 50) is in watered-out rock, 93 % water cut from its first months, on its BHP
limit throughout (450 sm³/d of oil in 2007, 17 in 2012, none by 2015, 0.35 million sm³ in all), and it takes
pressure from its neighbours, so the field makes 0.43 million sm³ less. That is the comparison doing its job: the
plots show it at a glance.

## The study report on Troll West

The study report (#150) of the same study, from the database. On TC-08's workspace, or on the copy the check above
leaves with `--keep` (which has the scenarios too); it writes the report into the study's folder and an event, and
changes nothing else.

```bash
testing/study_report_check.py --ws ~/arsnt-testing/whole-troll    # PASS or FAIL per check; seconds
```

**Last run (2026-12-06), on the copy with the scenarios: 6 of 6.** The report is made (HTML, Word, trace.json); its
77 numbers all read back from the database as shown, from eight tables (data sources, the four model versions, the
initial-state review, results, the study); every section is there; the summary and discussion are placeholders; the
Word file has the same 10 sections and 19 tables.
