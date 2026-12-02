Four modelers build approved inputs from the study data the data manager prepares; the deck builder assembles them; the run agent runs and stores; the results viewer opens runs in ResInsight; the deck importer turns existing decks back into model inputs (see Reverse deck). In your own session the `study` skill coordinates: it hands each agent its ready task.

| Agent | Inputs | Output | Engine / tools | Writes to |
| --- | --- | --- | --- | --- |
| Data manager | Study inbox: lab report workbook, LAS, tops, well tables, Volve exports, SCAL workbook, geo.json; or an existing deck, or another study's input | Study data tables, originals filed with checksums (DO-1) | `arsnt.data` (load, checks, store) | study data |
| Fluid modeler | The study's selected lab sample (or an Excel lab report) | PVTO, PVDG, PVTW, DENSITY, RSVD/PBVD | NeqSim (PVT engine server), QC notebook | fluid model versions |
| Geo modeler | Tops, LAS logs, surveys, geo spec (surfaces, layers, areal grid) | Corner-point grid, PORO, PERMX/Y/Z, NTG, PVTNUM, faults | Python (lasio, numpy, gstools kriging), QC notebook, static view | geo model versions |
| Res modeler | A geo version, contacts and datum pressure, SCAL (workbook, Corey or tables), rock, region rules, aquifers | SWOF/SGOF per SATNUM, ROCK, contacts (EQUIL), SATNUM/EQLNUM/FIPNUM/ROCKNUM, SWATINIT, aquifers | Python, QC notebook | res model versions |
| Well modeler | Wells, surveys, perforations, history (incl. Volve), controls, groups | Wells, trajectories, MD completions, history and prediction events | Python, QC notebook | well model versions |
| Deck importer | An existing OPM/Eclipse deck | Fluid, geo, res and well drafts, deck spec, coverage report | OPM parser (`opm.io`) | model versions (origin imported) |
| Deck builder | Requirement + four approved versions | Validated OPM .DATA deck and include files, initialisation view | Python renderer, OPM parser check | decks |
| Run agent | A validated deck | Runs (history and prediction), live progress, summary vectors, comparisons | Release OPM Flow (simulation server) | runs, results |
| Results viewer | A finished run, a geo static view or an initialised deck | ResInsight session: grid, properties over time, summary vectors | ResInsight | (nothing) |
| History matcher | A finished run, measured history (`data_production`), the deck's approved models | Misfit, sensitivities, optimised match proposals, HM report | HM server: misfit, variant decks run in parallel in Flow, bounded least squares | hm\_\* tables, hm\_proposals |

The study-specific settings (start date, report steps, summary vectors, solver tuning) live in the deck builder's requirement spec, not in the models.
