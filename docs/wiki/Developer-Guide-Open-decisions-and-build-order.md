**Decisions needed from you**

- [x] Lab report format: Excel (decided)
- [x] Separator conditions for black-oil conversion: field separator stages (decided)
- [x] EOS settings: selectable per fluid model (decided); defaults Peng-Robinson with volume shift, 6 pseudo-components
- [x] Tuning autonomy: agent tunes autonomously within tolerance (decided)
- [x] Geo modeler engine: Python only (decided)
- [x] Ownership of SWOF/SGOF, ROCK, contacts and region arrays: res modeler, a fourth model kind (decided 2026-11-21, version 0.3; a fresh database, regions moved to res)

**Build order**

1. Database schema with approval gate (done).
2. Data MCP server with validators and the human-only approve tool (done).
3. PVT engine server on NeqSim, fluid modeler and its QC notebook (done).
4. Deck builder and hello (done).
5. Well and geo modelers, with QC notebooks (done).
6. Run agent with live progress, results and comparisons (done).
7. Deck importer with round trips on SPE1, SPE9 and Norne (done).
8. Studies: board, data manager, study data layer, review feedback, results viewer (done, 0.2).
9. Reverse process through studies, deck comparison, testing scenarios (done).
10. Res model and res modeler, `arsnt doctor` and the opm-doctor skill (done, 0.3).
11. Static view of the geo model and initialisation view of the deck in ResInsight, with testing scenarios; install and workspace scripts, upgrade path, default workspace, permissions, ResInsight install, backup and clean (done).
12. SCAL workbook loader, analytical aquifers (build and render), res QC notebook; history matching in four phases: misfit and HM report, parameters and variant decks, optimiser and match proposals, Norne (done).
13. Review workbench for geo, res and well: anchored comments, threads, what-if previews, proposals, approve and reject in the workbench; `arsnt workspace` commands (done, 0.3).
14. Releases from `vX.Y.Z` tags (release workflow, `get.sh`, `upgrade.sh`), user and developer modes (`arsnt mode`), and the rename from `opmagent` to `arsnt` (done, 0.4).
15. Next: prediction runs as a checked step, tests that bad input is rejected, agent evaluation and a CI workflow that runs the tests on every pull request.
