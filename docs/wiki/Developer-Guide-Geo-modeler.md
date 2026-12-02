The geo modeler builds the static model: the grid and the properties attached to its cells. Its engine is Python only (lasio, numpy, gstools and our own scripts). Since 0.3, SCAL, rock compressibility, contacts and the region arrays belong to the res model.

**Pipeline**

1. **Read.** Tops (well, surface, x, y, TVD), LAS logs (TVD, or MD converted with the surveys), and a geo spec: surfaces in order, layers per zone, areal grid (x0, y0, dx, dy, nx, ny), curve and cut-off choices.
2. **Build.**
   - Surfaces: ordinary kriging of the tops (inverse-distance weighting below 3 wells), kept from crossing.
   - Layers split each zone proportionally; vertical pillars to COORD/ZCORN.
   - Logs upscaled per well and layer (porosity arithmetic, permeability geometric, NTG from the Vsh cut-off), then kriged per layer; a poro-perm transform when there is no permeability log.
   - PERMY = PERMX, PERMZ = kv/kh × PERMX. No faults are built yet (imported decks carry theirs).
3. **Validate.** Geo rules (Validation layers).
4. **QC notebook.** Surfaces against the tops, pinched zones, the model cell against each well's upscaled logs, leave-one-well-out porosity, PERMY/PERMZ against the spec, values at clip limits, volumes recomputed from the stored arrays, and the registered files' checksums. Plots: surface maps with tops, layer maps, sections through a well, logs against the model column, distributions, poro-perm.
5. **Static view.** The geo version as a deck (its GRID section with placeholder PROPS and SOLUTION) run through an OPM Flow dry run gives EGRID and INIT for ResInsight in a few seconds, in the version's QC folder. It is made after every geo build and again after a res build on it (adding EQLNUM, FIPNUM and the other region arrays); on SPE9 and Norne it equals the source deck's own INIT. Read only: it registers nothing.

Large cell arrays are stored as files (path and checksum in the database); small tables as rows.
