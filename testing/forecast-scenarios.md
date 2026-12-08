# Forecast scenarios

A study's forecast cases (#149): its base (the confirmed history match, else the study's run) run on to a later end
date, with the wells as they are or with new wells and controls, then compared in one report. Two ways on Norne: the
Norne sample study (a deck rebuilt from its models), scripted; and Norne's verbatim deck with its own history, by
hand. (The scripted field before 1.0 was removed with its data: #267.)

## The Norne sample study, scripted

On a workspace whose Norne sample study has run (`arsnt study init NORNE --sample norne` taken to its run, as the
User Guide's guided study does). The script works on a copy of that workspace, so the study's results stay as they
are.

```bash
testing/forecast_check.py --from ~/arsnt-testing/norne-sample    # PASS or FAIL per check; about 15 minutes
```

| Scenario | What it is |
| --- | --- |
| base | Norne's 36 wells run on under their last controls to 2015 |
| infill | the same, with producer D-5H, an engineer's choice (not data): completed by grid cells (29, 22, layers 10–14), ORAT 1500 sm³/d with BHP ≥ 150 bar from 2007 |

The checks: base created, its deck built and its initial state carried over; a scenario adding a well the base has is
refused; infill's well version approved and its deck carried over; both run to 2015; D-5H produces oil; the field's
oil of each reported, not a pass mark (whether the infill pays is the comparison's question); the comparison report
made and the forecast task completed. The workspace has `auto_approve` on, so infill's well version is approved
without a person; in a real workspace you approve it (`arsnt review approve well <id>`), then `arsnt scenario build`.

**10 of 10 on 8 December 2026** (#269), on the Norne sample study taken to its run with the terminal
(`auto_approve` on): base and infill both reach 2015-01-01, their initial states recorded as "carried over from
deck 1" (the same 160.8 million sm³ of oil in place); D-5H produces 0.83 million sm³ of oil; the field's oil by 2015
is 75.70 million sm³ for base and 76.18 million for infill (+0.6 %); the comparison report is made and the forecast
task can complete. About 15 minutes.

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

## The study report on the Norne sample study

The study report (#150) of the same study, from the database. On the study's workspace, or on the copy the check
above leaves with `--keep` (which has the scenarios too); it writes the report into the study's folder and an event,
and changes nothing else.

```bash
testing/study_report_check.py --ws ~/arsnt-testing/norne-sample    # PASS or FAIL per check; seconds
```

Its numbers must come from each part of the database the study has: its data and its runs' results always, an
accepted initial state's fluids in place, a history match's misfits when it has one. A study read from a deck has no
QC numbers of its models.

**6 of 6 on 8 December 2026** (#269), on the copy the forecast check kept: 23 numbers, each read back from the
database (data sources, initial-state reviews, results), the 10 sections, the Word file with the same 12 tables.
