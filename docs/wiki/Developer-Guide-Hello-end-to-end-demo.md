`hello` makes the four modelers generate a small default model set and carries it through to a runnable OPM deck. It is the smoke test for a fresh install and the first test of every new build. It keeps the approval gate: one confirmation from you approves all four demo models.

**Flow**

1. **Trigger.** `/hello` (a skill in the agent client), "hello", or `arsnt hello`.
2. **Generate.** Fluid and geo first; then res and well, which sit on the hello grid.
   - Fluid: a built-in default composition goes through the real NeqSim path (characterise, black-oil tables, QC notebook). This tests the PVT engine.
   - Geo: a cartesian box with uniform properties.
   - Res: Corey SWOF/SGOF, rock and contacts through the res pipeline.
   - Well: one producer and one water injector with IJK completions tied to the hello geo version.
3. **Validate and submit.** Each model goes through its normal validator and QC report and is submitted as `qc_ready`, with origin `demo`.
4. **Approve once.** You reply "approve hello" (or `arsnt review approve-hello`); four approval records are written in your name with the comment "hello demo".
5. **Build the deck.** The deck builder renders the HELLO deck and checks it with the OPM parser.
6. **Run.** A full 5-year OPM Flow run (seconds on the demo grid) proves the deck runs: FOPR 500 sm3/d at the end.
7. **Report.** A pass/fail line per stage, with the deck path, FOPR and FPR at the end.

**Default data**

| Model | Defaults |
| --- | --- |
| Fluid | Built-in black-oil composition (C1–C6 + C7+), reservoir temperature 100 °C, PR + volume shift, 6 pseudo-components, 2-stage separator (30 bar / 40 °C, then 1.01325 bar / 15 °C), METRIC |
| Geo | Cartesian 10 × 10 × 3, cells 100 × 100 × 10 m, top 2000 m; PORO 0.20, PERMX/Y 100 mD, PERMZ 10 mD, NTG 1; no faults |
| Res | Corey SWOF/SGOF (Swc 0.2, Sorw 0.2, Sorg 0.1, Sgc 0.05); ROCK 4.5e-5 1/bar at 200 bar; datum 2000 m at 200 bar, OWC 2100 m (below the grid); no aquifer |
| Well | PROD1 at (10,10), layers 1–3, ORAT 500 sm3/d, BHP limit 100 bar; INJ1 water at (1,1), layers 1–3, rate 600 sm3/d, BHP limit 350 bar; group FIELD; no history |
| Deck | Start 2026-01-01, 5-year prediction, run in full by hello, monthly reports; FOPR, FWPR, FGOR, FWCT, FPR, WBHP |

The demo datum (200 bar) is above the demo oil's bubble point (about 132 bar), so the model starts undersaturated.

**Keeping demo data apart**

- Model versions and decks carry an `origin` (built, imported, demo); a trigger stops a deck from mixing demo and real models.
- Hello models are named HELLO\_FLUID, HELLO\_GEO, HELLO\_RES, HELLO\_WELLS; a hello run reuses versions that are waiting or approved, and builds new ones only when needed.
- `hello --clean` deletes demo versions still in draft or under review. Approved demo versions stay, because approved data is never deleted.
