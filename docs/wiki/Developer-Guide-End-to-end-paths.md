## Reverse deck: deck importer

Import exception policy. OPM resolves INCLUDEs and defaults; missing INCLUDEs now throw a named error rather than terminating the server. Only recognized extra-record and random-text parser issues are retried with warnings; other refusals report keyword/file/line. Known Flow-refused options (e.g. OLDTRAN and selected EQLOPTS items) are explicitly dropped and reported. Coverage classifies mapped, applied, regenerated, passthrough and dropped content. Review coverage and round-trip evidence; not every Eclipse deck is supported. See [<u>importer.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/deck/importer.py#L326-L425).

The deck importer reads an existing OPM/Eclipse deck and splits it into fluid, geo, res and well model drafts plus a deck spec. Rebuilding that deck from the imported data must give the same simulation results as the original. Imported models go through the same QC and human approval as built ones.

**Parse with OPM, not by hand.** The importer loads the deck through `opm.io` (Parser, EclipseState, Schedule). OPM resolves INCLUDE files, defaults, units and keyword aliases exactly as the simulator will, so the importer maps OPM's interpretation rather than raw text.

**Mapping**

| Deck content | Goes to | Notes |
|----|----|----|
| PVTO/PVDO, PVDG/PVTG, PVTW, DENSITY, RSVD/PBVD | Fluid model | Tables stored as they are; no EOS. Origin imported, so QC shows table curves, not lab matches |
| Grid (DIMENS, DX/DY/DZ/TOPS or COORD/ZCORN), ADDZCORN (added to ZCORN, as Flow refuses it), PORO, PERM, NTG, ACTNUM, PVTNUM, MULT\*, MINPV, PINCH | Geo model | Cell arrays written to the file store as OPM computes them (COPY, MULTIPLY and the like already applied); region operators (MULTIREG and the like) too. PORV with every edit applied goes in EDIT, and its edits are not written again; edits on transmissibilities (TRANX/Y/Z), which are not cell arrays OPM keeps, are carried through as the deck has them |
| FAULTS, MULTFLT | Geo model |  |
| ROCK, SWOF/SGOF or SWFN/SGFN/SOF3 (kept as the deck has them), EQUIL, SATNUM, EQLNUM, FIPNUM, SWATINIT | Res model | EQUIL becomes contacts per EQLNUM |
| WELSPECS, COMPDAT, GRUPTREE, WCON\*, GCON\*, WECON, WEFAC | Well model | Completions stay IJK, tied to the imported geo version; a schedule the model can't hold exactly (e.g. WAG) is carried verbatim |
| RUNSPEC options, START, DATES/TSTEP, SUMMARY, TUNING, RPTRST | Deck spec | Becomes the requirement the deck builder rebuilds from |
| Aquifers (AQUFETP, AQUCT, AQUANCON), end-point scaling, hysteresis and other keywords without a model home | Passthrough | Re-emitted verbatim by the deck builder |
| EQLOPTS QUIESC, MOBILE, IRREVERS; PRIORITY when no GCONPRI or WELPRI uses it (a deck that uses it is refused) | Dropped | OPM Flow refuses them; the rest of EQLOPTS is kept. The import report, the data manager's warnings and the deck compare name each, with its file and line: Flow starts from plain equilibration, so the initial state may differ slightly from Eclipse's |

**Coverage report.** Every keyword in the deck is listed as mapped, passthrough or unsupported.

- *Passthrough:* keywords with no model home yet are stored verbatim in the deck spec and re-emitted unchanged, flagged in the report.

- *Aquifers*: AQUFETP, AQUCT and AQUANCON are mapped into the res model (deck units) and AQUDIMS is regenerated. A deck with any other aquifer form (AQUFET, numerical aquifers, AQUTAB, salinity or temperature items, internal connections) keeps all its aquifer keywords as passthrough, and the report says why.

- *Unsupported:* keywords that change results but can't be carried (e.g. compositional or thermal) stop the import, and the agent tells you which ones.

**Consistency rules**

- The deck builder's renderer and the importer share one keyword mapping, tested in both directions.

- Units stay those of the original deck; nothing is converted.

- Schema additions: an `origin` field on model versions (`built`, `imported`, `demo`; replaces `is_demo`), the source deck's file id, and a `deck_passthrough` table.

- New tools: data server profile `import` (can create drafts of all four model kinds); simulation server `compare_static`, `compare_init`, `compare_runs`.

### Round-trip verification

![Reverse deck round trip · import, approve, rebuild, run both, compare](images/developer-guide-006-b565ca5c8d40.png)

*Figure D-6. Reverse deck round trip · import, approve, rebuild, run both, compare*

Reverse deck round trip · import, approve, rebuild, run both, compare

An import is marked round-trip verified only when the rebuilt deck matches the original at all three levels; the result is stored in each imported model's `qc_json`.

| Level | What is compared | Pass (proposed, configurable) |
|----|----|----|
| 1\. Static | Both decks parsed by `opm.io`: grid geometry, active cells, every cell array, PVT and saturation tables, EQUIL, schedule events by date | Identical, floats within 1e-9 relative |
| 2\. Initialisation | INIT file and first restart from a zero-step run: pore volumes, transmissibilities, initial pressure and saturations, fluids in place by region | Within 1e-6 relative |
| 3\. Dynamic | Summary vectors over the full run: field, group and well rates and cumulatives, FPR, WBHP, water cut, GOR | Max difference per vector within 1e-4 relative |

The levels run in order and stop at the first failure, because a static difference explains any later one. Results are not required to be bit-identical: rewritten keywords can change floating-point order slightly.

The report names the first difference it finds, e.g. "PERMX differs at cell (12,4,3): 153.2 vs 150.0 mD" or "PROD1 WCONPROD missing on 2027-03-01". The importer fixes its mapping and repeats; anything it can't fix comes to you with the report.

### A study from a deck, and the deck comparison

The reverse process also runs through a study, so each agent rebuilds its own part. The data manager reads the deck into study data (`data from-deck`: tables as rows, grid and cell arrays as checked files); the fluid, geo, res and well modelers build their versions from it as given; the deck builder renders the deck with the source deck's dates, schedule and passthrough. A second study can take that input without reading the deck again (`data from-study`).

`arsnt deck compare A B` (and `study compare --deck-only`) proves two decks are the same simulation deck without running either: both are read by the OPM parser and compared on the grid, every table row (relative tolerance 1e-9), every cell array as OPM processes it, and the schedule. Three rules came from SPE1, SPE9 and Norne: output-only keywords such as the RPTRST the builder adds are listed, not failed; keywords that only set cell arrays are compared by their final values; well tables are compared well by well, keeping each well's own order. `study compare` then runs both decks and compares the static, initial and dynamic results.

**Testing scenarios.** `testing/` holds scenarios anyone can follow. The SPE9 reverse loop reads SPE9 into study input and builds the four models (scenario 1), then rebuilds from that input in a second study, renders, runs and views it (scenario 2); the generated deck must compare the same as SPE9.DATA. `testing/spe9_loop.sh` runs both in about 30 seconds.
