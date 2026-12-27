# Geo review workbench

Status: phases 1 to 4 built, then approval in the workbench and the review flow for all four kinds (see **Phase 1 / 2 /
3 / 4 as built**, **Approval in the workbench** and **The review flow** under Plan). Branch: `feat/review-steps`.

## Summary

Building a geo model is not a one-pass job. The engineer looks at it, points at something ("W2's porosity in
layer 5 is too high", "TopRes misses the W3 top by 8 m"), the agent investigates and answers or proposes a change,
the engineer agrees or pushes back, and a new version is built and compared with the last one. Today each step of
that loop goes through a different channel: a static QC HTML, ResInsight, free-text `arsnt review comment`, and
investigation notebooks read after the fact. Nothing ties a comment to the place in the model it is about. Nothing
shows a reply next to it, and nothing shows what changed between two versions.

The **geo review workbench** is a local web app, `arsnt geo review <version>`, that puts the loop in one place:

```
              engineer (browser)                                  geo agent (Claude Code)
 ┌─────────────────────────────────────────┐            ┌────────────────────────────────────┐
 │ model panel: maps, sections, well tracks │            │ await_review_activity(version)     │
 │   click a well / layer / surface ─► pin  │            │ read thread + pinned view          │
 │ thread per pin: comment, reply, figures  │◄── DB ───►│ investigate (geo_qc_lib, notebook) │
 │ proposal card: spec diff ─► accept       │            │ reply / post_review_view / propose │
 │ version diff: vN vs vN+1                 │            │ accepted ─► build vN+1, answer     │
 └─────────────────────────────────────────┘            └────────────────────────────────────┘
                 approve / reject: unchanged (reviewer profile or `arsnt review`)
```

The database stays the only channel between the two. The web app is the engineer's. The agent never talks to it,
and the app never runs the agent. Ownership stays as it is: the engineer comments, accepts proposals and approves
versions. The agent investigates, answers and builds. Every model change is still an ordinary reviewed version.

## What already exists

- **Model data, read-only:** `geo_qc_lib.load()` reads a version as stored (arrays checked by sha256, tables from
  the database). Its figures are plotly: `fig_surfaces`, `fig_layer_maps`, `fig_section`, `fig_well`,
  `fig_distributions`, `fig_poroperm`, `fig_at_wells`. Its checks are `tops_misfit`, `at_wells`, `leave_one_out`,
  `property_checks`, `volumes` and the rest.
- **QC findings:** `qc_summary.json` per version (pass / warn / fail with messages, and what each is about: see
  "What a finding is about" below).
- **Comments:** `review_feedback` (kind, version, `item` free text, comment, severity change / question / note,
  status open / addressed / wontfix, one `response`). Only the reviewer writes comments, and a comment can't be
  changed. The modeler answers each one once, with the version that addresses it.
- **Investigations:** `create_investigation_notebook` / `run_investigation_notebook`, HTML registered as evidence.
- **Static 3D view:** EGRID + INIT for ResInsight (`arsnt results open --geo <id>`).
- **Proposal pattern:** history-match proposals (`hm_proposals`): the agent proposes, the engineer accepts or
  rejects, and acceptance turns into work for the owner.

The workbench mostly arranges these. The new parts are the anchors, threads, view specs, proposals and the diff.

## Design

### 1. View specs: one vocabulary for the engineer and the agent

Every figure in the workbench is drawn from a **view spec**, a small JSON naming a `geo_qc_lib` figure and its
arguments:

```json
{"fig": "section", "version_id": 42, "kw": "PORO", "well": "W2", "along": "y"}
{"fig": "layer_map", "version_id": 42, "kw": "PERMX", "layer": 5, "log": true}
{"fig": "well", "version_id": 42, "well": "W2"}
{"fig": "surfaces", "version_id": 42, "surface": "TopRes"}
{"fig": "diff_map", "version_id": 43, "base_version_id": 42, "kw": "PORO", "layer": 5}
```

The server renders a spec with the same library the QC notebook uses, so the workbench, the notebook and the
agent all see the same picture. A comment stores the spec of the view it was made on. The agent replies with
specs too, so its "look at this" is a view the engineer can open, pan and pin again, not a PNG. Only figures in a
fixed registry can be named, and the arguments are checked. A spec is data, never code.

#### Distributions and statistics (#500)

G04 and G05 of the Studio plan (agugun/arsnt-studio#98), rule Geo.DIST. `arsnt/geo/distributions.py` does the
counting; the views draw from it, and `/api/view` returns the numbers with the figure under `stats`. `summarize`
gives the same numbers to the agent.

```json
{"fig": "distributions", "version_id": 42, "kw": "PERMX", "weight": "pore_volume", "log": true}
{"fig": "poroperm", "version_id": 42, "color_by": "SATNUM"}
```

- **Cells:** active cells (ACTNUM > 0, else all) with a finite value. Inactive cells and active cells with no
  value are counted (`inactive`, `missing`), never used. On a log axis a value at or below 0 stays in the statistics
  and is counted as `off_log_axis`.
- **`distributions`:** one property (`kw`, PORO by default; `log` by default for PERMX, PERMY and PERMZ). The
  `weight` is `cells`, or `pore_volume` where `meta.distributions.weights` lists it: the cell pore volume of Core's
  geo QC volume check (`geo_qc_lib.cell_pore_volume`, thickness × dx × dy × PORO × NTG), so the weighted total is
  the QC pore volume. A model read from the database alone has no cell geometry here, so no pore-volume weight.
  Cells with no positive pore volume are counted (`no_weight`). Core computes the bins (numpy's "sturges" edges
  over the model cells and the log samples together) and draws them as `bar` traces: model cells by the weight,
  and, for PORO and PERMX, the log samples once each, each as a fraction of its own total.
- **Statistics:** count, min, max, mean (Σwx/Σw), std (weighted, ddof 0), median and P10, P50, P90 (P10 is the low
  end). By cell, numpy.percentile's default linear interpolation; pore-volume weighted, its `inverted_cdf`, the
  only method numpy supports with weights (D1, settled on #500). `percentiles` names the method.
- **Outliers:** no new rule. PORO, PERMX and NTG report the active cells outside the limits their existing QC
  checks use (`outside_qc_limits`, naming the check); other properties report none.
- **`poroperm`:** PERMX (log) against PORO over the active cells with both values, offered on every model with
  both, deck-only and imported grids included. All drawable cells up to 4,000, else 4,000 chosen at random with a
  fixed seed; `stats.cells.selection` and the title say which. Each point's text is its cell (I, J, K, 1-based).
  `color_by` takes a region keyword the model has (`meta.distributions.color_by`); cells without a region value are
  their own trace. A click on a point (role `cells`) locates its cell (#502): Core reads its own `"i,j,k"` text and
  returns `{"cell": [i, j, k], "kw": "PERMX"}` with the cell's describe, after checking the text, that the cell is in
  the grid, and that the click's `x`, `y` equal that cell's PORO and PERMX on this revision; otherwise it refuses
  rather than pin another cell. Comment pins stay on maps and sections.
- The QC notebooks' own figures (`fig_distributions`, `fig_poroperm` in the HTML report) are unchanged.

#### Volumes by layer, zone and region, and region maps (#504)

G07 and G08 of the Studio plan (agugun/arsnt-studio#98, "Region validation" and "Volumetric QC").
`arsnt/geo/volumes.py` is the one volume computation per cell: the review's `volumes` view and both geo QC notebooks
(`geo_qc_lib.cell_pore_volume` and `volumes`, `geo_import_qc_lib.volumes`) use it, so their totals agree.

```json
{"fig": "volumes", "version_id": 42, "by": "SATNUM"}
{"fig": "volumes", "version_id": 43, "by": "layer", "base_version_id": 42}
```

- **Per cell:** bulk volume from the geometry Core already uses (thickness × dx × dy on a built model's areal grid;
  the corner-point hexahedron of the registered grid file on an imported grid, read when first asked and only if
  its sha256 is unchanged); net rock volume = bulk × NTG; pore volume = bulk × NTG × PORO, with PORO taken as net
  porosity (D1, stated in `convention`). NTG is 1 where the model has none, and `notes` says so. No HCPV (D2: it
  waits for saturation data; the built model's QC keeps its OWC-based HCPV).
- **Cells:** active cells with a geometry. `cells.inactive` and `cells.no_geometry` count the others; each row and
  the totals count active cells missing PORO or NTG (`missing_poro`, `missing_ntg`) and leave them out of the
  volumes they can't give. Each row also gives the mean PORO and NTG by cell.
- **`by`:** `layer`, `zone` (built models) or a region keyword the model has (SATNUM, PVTNUM, EQLNUM, FIPNUM,
  ROCKNUM, MULTNUM, FACIES), as `meta.volumes.by` lists them; active cells without a region value are a row of
  their own ("no value"), so every grouping sums to the same totals. A model without a cell geometry has no
  `volumes` view. Units come from the version's unit system (`m3`/`rm3`, `ft3`/`rft3`; `meta.volumes.units`), and
  `notes` says when none is recorded.
- **`base_version_id`:** another version of the same model, with the same `by` and unit system. `stats.compare`
  matches the groups by name (layer number, zone, region ID), never by position, and says when a group is in one
  version only (`in`: `both`, `this` or `base`), with this, base and the difference for each volume.
- **Figure:** bars at numeric positions 1..n with the groups as tick labels (bulk, net, pore), or the differences
  with a base. `/api/view` returns the table under `stats`; `summarize` gives it to the agent. A click on a bar (role
  `volumes`) anchors its layer or zone; a region has no anchor key yet.
- **Region maps:** `layer_map` and `section` of a region keyword (`meta.regions`) draw one colour per region ID
  (cycling past ten), a legend of the IDs and the ID as an integer in the hover, and never a log scale.
  `summarize` of a region layer map counts the active cells per region ID. An imported grid's region arrays, kept
  in their own files for the res model, are now read into the review (sha256 checked, as the import QC reads them).
- **Unchanged:** QC checks, limits and statuses; the region validator's rules (D3: no new region or volume rule);
  the other views.


#### Grid quality, geometry flags and geometry layer maps (#506)

G09 of the Studio plan (agugun/arsnt-studio#98 "Grid geometry QC"), rule Geo.GRID. `arsnt/geo/grid_quality.py`
gives each cell's geometry from what Core already uses: on an imported grid, the registered corner-point file
(read once, shared with #504's volumes) through the import QC's `cell_geometry`; on a built model, its layer depths
and areal grid. A version without a cell geometry has no `grid_quality` view and no geometry keywords.

```json
{"fig": "grid_quality", "version_id": 42, "metric": "aspect_hv"}
{"fig": "layer_map", "version_id": 42, "kw": "ACTIVE", "layer": 3}
```

- **Metrics** (`meta.grid_quality.metrics`, with units and labels): `bulk_volume`, `dx`, `dy`, `dz` (signed
  thickness), `depth` (cell centre), and the D1 ratios `aspect_hv` = max(DX, DY) / |DZ| (undefined where |DZ| <
  `THIN_M`) and `aspect_lateral` = max(DX, DY) / min(DX, DY), with no limit. No skewness (D2). The view is a histogram
  over the active cells from Core's bins (numpy "sturges"), with #500's statistics by cell; a ratio's undefined
  cells are counted as `undefined`.
- **Flags** (`stats.flags`, each with `count` and the cells as #497 lists them): non-positive bulk volume, inverted
  (DZ below 0) and collapsed (|DZ| < `THIN_M`) active cells, using the import QC's own tests, and inactive cells
  thinner than `THIN_M`, counted apart as pinched out or intentionally inactive. Where the version records them,
  active cells below its PINCH threshold and below its MINPV pore volume are counted as `information` (D3), never as
  a finding. CornerGrid's hexahedron volume is unsigned: an inverted cell shows as inverted, not as a negative volume.
- **Geometry layer maps:** `layer_map` takes `DZ`, `DEPTH`, `BULK_VOLUME` and `ACTIVE` (`meta.geometry_keywords`,
  apart from the property `keywords`). `ACTIVE` shows inactive cells instead of blanking them, as two categories
  ("inactive", "active"), never on a log scale. Sections and difference maps take property keywords only.
- **Unchanged:** QC checks, limits and statuses; the property keyword list; the other views.


#### Vertical property profiles (#509)

G06 of the Studio plan (agugun/arsnt-studio#98), rule Geo.PROP. `arsnt/geo/profiles.py` draws one property keyword
down the cells of one column, depth increasing downward, wherever Core has a cell geometry (#506), imported grids
included.

```json
{"fig": "profile", "version_id": 42, "kw": "PORO", "column": [3, 2]}
{"fig": "profile", "version_id": 42, "kw": "PERMX", "well": "W2", "log": true}
```

- **Column:** `column` [i, j] (1-based), or `well`, a well Core places (built models). Core's echo of a well's
  profile carries both, and is accepted back when they agree. The default is the first well, else column [1, 1].
- **Depth (D2):** each cell's top and base are the mean depths of its top and bottom faces, down the column by k;
  the column's x, y drift is not drawn (`stats.depth_basis`). The axis is labelled with the version's length unit
  (the QC notebook's section and well figures too, which said "TVD (m)" whatever the unit).
- **Cells told apart:** active cells with a value are steps (trace role `profile`); inactive cells are grey bands and
  active cells without a value red bands (`layout.shapes` rectangles over their depth range, none drawn as a value);
  cells thinner than `THIN_M` a dotted line. Layer tops are thin lines, a built model's zone tops named lines.
- **`stats`:** a row per layer (`layer`, `top`, `base`, `thickness`, `active`, `state`, `pinched`, `value`), the
  `transitions` (the change across each boundary between two cells with values, else why not), `counts`, `unit`,
  and the layers outside the property's existing QC limits. No transition is flagged (D3).
- **At a well:** its log samples (PORO, PERMX) and upscaled values (PORO, PERMX, NTG), on the same axis.
- **Click:** role `profile` gives the cell of the column at the clicked depth (the first down the column where an
  inverted cell overlaps another), or the column outside them.

#### One cell filter across the statistics views (#514)

The filters of agugun/arsnt-studio#98: one optional `filter` in the spec of `distributions`, `poroperm`, `volumes`
and `grid_quality` (D1: the views whose numbers are computed over a set of cells), the same for each.

```json
{"fig": "distributions", "version_id": 42, "kw": "PORO",
 "filter": {"layers": [2, 4], "zone": "Upper", "region": {"kw": "FACIES", "ids": [1, 3]}}}
```

- **Fields:** `layers` [first, last] (1-based, inclusive), `zone` (one of the version's zones), `region` (a region
  keyword the version has and IDs its active cells carry). Each is optional; they combine with AND. `check_spec`
  refuses anything the version lacks and echoes the filter normalized (IDs sorted, once each); `{}` or none is
  today's view, unchanged. The spatial views refuse a filter (a follow-up issue).
- **Which cells:** the filter keeps cells; the view works over the active cells among them, as before over all.
  `inactive`, `missing` and the geometry flags count only cells the filter keeps; a cell it leaves out is neither
  active nor inactive there (`volumes.cells_kept`, `active`, `inactive`; `review_views.filtered` gives the view a
  shallow copy of the version with the mask, never changing the version's data).
- **`stats.filter`:** the filter, "N of M active cells pass the filter (…)", the cells kept and left out, and `empty`
  when no active cell passes: the view then answers with no values, not an error. The figure's title says the same.
  The log samples and upscaled values drawn alongside a built model's histogram or crossplot are all of them
  (`not_filtered`).
- **Volumes (D2):** rows over the cells kept; a layer or zone the filter leaves out entirely has no row. Against a
  base version the same filter applies to both, and is refused when the base lacks what it names.
- **`meta.filter`:** the views that take a filter, the number of layers, the zones and each region keyword's IDs.

#### The cell filter on layer maps, sections and profiles (#520)

The #514 filter also applies to `layer_map`, `section` and `profile` (D1), which join `meta.filter.views`. `diff_map`
takes none, and the `ACTIVE` layer map draws every cell with a `not_filtered` note, since it is the activity itself.

- **What's drawn (D2):** the values are the version's, read without the filter, so activity and geometry quantities
  are unchanged.
  - Active cells the filter keeps are drawn as before.
  - Active cells it leaves out are blank in the main heatmap and drawn in a trace of their own, role `filtered_out`,
    one neutral grey (`LEFT_OUT_COLOUR`), with no colour bar and the hover "left out by the cell filter".
  - Inactive cells stay as before.
  - The main trace's colour range stays the one over every active cell of the picture, and a region keyword keeps
    the whole picture's IDs and legend, so nothing recolours as the filter changes.
- **Sections:** a section with depths gets its left-out image from the same depth resampling (`fig_section` on an
  indicator array).
- **Profiles:** a profile row the filter leaves out has state `left_out` and `passes_filter: false`, and is drawn as
  a dotted grey band beside the inactive and missing bands, with no step.
  - Its transitions say why they have no change.
  - Its QC-limit list covers only kept cells.
  - Its counts add `left_out`.
- **What's said:** `stats.filter` and the title line count the active cells of the picture only, for example
  "6 of 11 active cells in this layer pass the filter (SATNUM 2)". A picture where the filter keeps nothing is still
  drawn, with `empty` set.
- **Clicks (D3):** `locate` treats a `filtered_out` click as a click on the picture's cell. `/api/locate`'s
  `describe.cell` adds `passes_filter` (`passes_filter()`), so the agent knows the engineer pointed outside the
  filter.

#### Grid summary and cell tables (#516)

Two table views, GT01 and GT02 of agugun/arsnt-studio#98 (rules Geo.GRID and Geo.PROP), in `arsnt/geo/tables.py`.
`/api/view` serves them like any other view, with `figure: null` and the rows in `stats` (D1); every geo version
lists them last in `meta.views`. The browser page says to open them in ARSNT Studio.

- `grid_summary` takes no arguments. Its rows have a stable `key`, a label, the value, its unit and where Core read
  it: version and status, origin (imported with its files, built, or read from the database alone), grid type, NX,
  NY, NZ, total, active and inactive cells, unit system and length unit, coordinates (map coordinates, or grid
  coordinates located through MAPAXES, or the built model's areal grid), MAPAXES, GRIDUNIT and MAPUNITS as the grid
  file records them, the depth convention, zones, and each keyword's source. Core records no CRS and no depth datum,
  so both say "not recorded" (D3): nothing is inferred.
- `cells` pages over the cells in global-index order: `offset`, `limit` (200 by default, at most 1,000: D2, a
  transport cap) or `cell` [i, j, k], which Core answers with the offset of the page that holds it. It takes the
  #514 filter, and the rows are then the cells the filter keeps. A row: `ijk` (1-based), `global_index`
  i + nx·(j + ny·k) on 0-based i, j, k (its stable `id`), `active_index` (0-based among the active cells, null for an
  inactive one), `active`, `depth`, `bulk_volume` and `pore_volume` from the #506 geometry and #504 volumes (null
  without a geometry), and `values`: each property and region keyword as stored, a missing value null, never 0. An
  inactive cell's values are shown as stored, with `active` false. `sources` says where each keyword comes from:
  the imported or built file (with whether its sha256 still matches), or a constant.

#### Revision comparison and the diff map's changed cells (#524)

GT06 and G10 of agugun/arsnt-studio#98, in `arsnt/geo/revisions.py`.

- **`revision_compare` (D1):** a table view like #516's (`figure: null`, rows in `stats`), listed with them in
  `meta.views`. It takes `base_version_id`, a version of the same model with the same unit system.
  - **Rows:** one per property or region keyword in either version, over the cells active in both: `compared`,
    `changed`, `unchanged`, `missing_in_one` (a value in one version only, counted as changed) and `delta`, this
    minus the base over the changed cells with a value in both (count, min, mean, max).
  - **Region keywords:** a changed count, no `delta` (IDs are categories).
  - **A keyword in one version only:** its `presence` (`this` or `base`) and no numbers.
  - **`activity`:** the cells active in both, only in this version, only in the base and in neither.
  - **Units:** `unit` is null, because Core records no unit for a property (GT02 gives none). `basis` says so, and
    states the rule and the cells compared.
- **What counts as changed (D2):** the version diff's own rule (`review_diff._change`). Two values are equal when
  they agree to 5 significant digits, or within 1e-6 of their size. `revisions.changed` applies it cell by cell, with
  the same answer as `_change` on every pair.
  - **Rebuild noise:** a rebuild's kriging isn't bit-for-bit, and arrays are stored to 6 significant digits. A cell
    whose two values straddle a 5th-digit rounding boundary still counts as changed.
  - **Example:** a preview that changes only kv/kh shows a few PORO, PERMX and PERMY cells changed, with PORO's
    change within the stored 1e-6.
- **Comparable grids only (D3):** cells are compared one for one only between versions with the same areal grid, NZ
  and layering (`comparable()` gives `layer`). Otherwise the view is refused, and the diff map's zone means are the
  way to compare.
- **The diff map (D4):** it draws and measures only the places compared: a cell of the layer active in both
  versions, or, for zone means, a column with an active cell in the zone in both.
  - **Colour range and stats:** both come from those places. The stats (now served with the figure) add `changed`,
    by D2's rule, with `compared` and whether it counts `cells` or `columns`, and `activity_changed`.
  - **Activity changes:** places active in one version only are drawn in a grey trace of their own, role
    `activity_changed`, with no colour bar.
  - **Clicks:** `locate` treats such a click as a click on the cell, and `/api/locate`'s `describe.cell` adds
    `active_in` {`this`, `base`}.
  - **Unit systems:** versions whose unit systems differ are refused, as `volumes` and `revision_compare` refuse
    them.

#### Property statistics table (#526)

GT03 of agugun/arsnt-studio#98, `tables.property_stats`.

- **`property_stats` (D1):** a table view like #516's (`figure: null`, rows in `stats`). Each row is one property
  keyword with `distributions.stats()`'s fields unchanged: `count`, `missing`, `inactive`, `min`, `max`, `mean`,
  `std`, `P10`, `P50`, `P90`, `median`, and `outside_qc_limits` where an existing check limits the property.
  Region keywords have no row (IDs are categories).
- **`by` (D2):** a region keyword gives one row per property and region ID, over the active cells with that ID. That
  is the same as #514's filter on that ID. An ID with no active cell gives no row.
- **`weight` (D3):** `cells` or `pore_volume` where the version offers it. The weight and percentile method are
  stated once (`weight`, `percentiles`, `basis`), not per row.
- **The cell filter (D4):** taken like `distributions`. With `by`, the rows are the filter's cells split by ID.
- **No new rule or number (D5):** permeabilities are linear values, as `distributions` gives them unlogged.

#### QC findings: observed value, limits and evidence (#529)

GT05 of agugun/arsnt-studio#98. Each geo QC finding (imported grids, `geo_import_qc_lib`; built models,
`geo_qc_lib`) can carry three optional fields beside `affects` (#497), through `qc_lib.finding`:

- **`observed`:** the value the check judged, `{"value", "unit", "what"}`, or `{"min", "max", "unit", "what"}` for
  a check with a limit at each end (NTG within 0–1). For example the largest PORO of an active cell, the thinnest
  active cell in the grid's unit, or a count of cells, wells, layers or files.
- **`limits`:** the limits the check applies, `[{"status", "when", "value", "unit"}]`, where `when` is "above",
  "below" or "at or below". A check with two levels has two (TOP_WARN/TOP_FAIL, WELL_TOL's pair).
- **`evidence`:** `{"source", "basis"}`. `source` names the module constant (`geo_import_qc_lib.PORO_HIGH`), or the
  check function where the limit has no constant (a count above 0 in `fault_checks`). `basis` is the check's own
  comment or wording, not new reasoning about why the value was chosen.

Rules:
- **Only what the check already compares (D2):** the observed value against the limits gives the finding's status,
  which is unchanged. The `detail` sentence is unchanged.
- **None for:** "n/a" findings, checks that describe without comparing (Grid orientation, Cell sizes), "check could
  run", the grid-file sha check, and the two built-model checks that compare whole arrays with `np.allclose`
  (PERMY = PERMX, PERMZ / PERMX = kv/kh), which have no single value to report.
- **Units:** as the check states them (`m`, `mD`, the grid's unit, `rm3`); `null` where it states none.
- **Other domains (D4):** fluid, rock, reservoir and well findings don't fill them, so their reports are unchanged.
- **Served (D5):** the fields travel with the findings into the QC report, `meta.findings` and `describe`.
- **Not used:** `core/qc_policy`'s `RuleObservation` and catalogue (#451); moving onto it is a separate change.

#### Imported grids by depth, and faults (#535)

G01/G02 of agugun/arsnt-studio#98. In `arsnt/geo/sections.py`, called from `review_views.figure`:

- **Section by depth (D1):** an imported corner-point grid's section is drawn by depth, from the cell geometry Core
  already reads from the registered grid file (`geo_import_qc_lib.cell_geometry`, the same geometry as #506 and #509).
  - **Depths:** each cell lies between its top and bottom, the means of its four top and four bottom corners.
  - **Horizontal axis:** the distance between the columns' cell centres (their mean over the layers), from the first
    column, in the grid's length unit, or "unit not recorded".
  - **Sampling:** on 240 depth bins, as `fig_section` samples a built model.
  - **Not drawn:** an inactive cell, or one whose bottom isn't below its top (inverted or zero thickness).
  - **Throws:** a throw in ZCORN shows as it is. Nothing is detected.
  - **No geometry:** a deck-only grid stays by layer index, as before.
- **Layer lines (D2):** each layer's top, and the last layer's bottom, as thin lines (`role: skip`). Imported grids
  have no zones, so there are no horizons.
- **Faults (D3, D4):** as Core stored the FAULTS records (the geo `faults` table), with MULTFLT from
  `fault_multipliers`, or "MULTFLT 1, not set" where there is none. They are drawn in one trace (`role: faults`),
  with the fault name, face and MULTFLT in the hover.
  - **On a layer map:** a segment whose K1–K2 holds the layer is drawn on its cells' faces, on the map's cell-index
    axes. X is drawn on the +i face and X- on the −i face, Y and Y- likewise in j. Z and Z- are drawn as the cell's
    outline.
  - **On a section:** a face that crosses the section is drawn between the cell centres, from the top of K1 to the
    bottom of K2 at that column. That means X and X- along x, and Y and Y- along y. Faces parallel to the section,
    and Z faces, aren't drawn.
- **Served stats:** an imported grid's section has `basis` ("by depth from the cell geometry" or "by layer index (no
  cell geometry)") and `length_unit`. Its layer maps and sections have `faults`: each name drawn, with its number of
  FAULTS records.
  - **Built models:** they have no faults, and their served stats are unchanged. `summarize` also gives their
    section's basis.
- **Clicks:** a click on a depth section gives the cell at that column and depth, or the column where no active cell
  is there. A click on a fault gives no anchor.
- **Static review page:** it draws the same served figures.
- **No rule (D6):** nothing is detected from geometry or judged, and no check is added.
- **Out of scope (D5):** layer maps in map coordinates, done in #540 (below).

#### Layer maps in map coordinates (#540)

D5 of #535; G01 of agugun/arsnt-studio#98. An imported grid's layer map can be drawn in map x, y (`arsnt/geo/sections.py`):

- **Asking for it (D2):** `layer_map` takes `axes`.
  - `"index"` is the default, as before: cell indices, or a built model's own x, y.
  - `"map"` is accepted only for a version with a corner-point geometry, and `meta.layer_map_axes` lists what is.
  - Core echoes `axes` only for `"map"`, so index maps' specs are unchanged.
- **Cells (D1):** each cell drawn is its top face, the quadrilateral through its four top corners (`CornerGrid.corners()`, MAPAXES applied).
  - **The trace:** one flat `mesh3d` (z = 0, `meta.role: layer`), four vertices and two triangles per cell, in row order. The faces are coloured per cell (`intensitymode: "cell"`, each cell's value on both triangles).
  - **Colours:** exact, with no colour classes and no new number.
  - **Seen from above:** an orthographic camera looking down, x and y in the grid's length unit or "unit not recorded", at equal scale (`aspectmode: "data"`).
- **Which cells (D3):** active cells with a value; the ACTIVE map draws every cell.
  - **Region keywords:** one colour per ID, as on index maps.
  - **Log keywords:** log10.
  - **The cell filter (#520):** left-out cells are drawn in their own grey `mesh3d` (`role: filtered_out`). The colour range covers every cell drawn.
- **Faults (D4):** each FAULTS face on the layer runs along its cells' shared top edge (X: the +i edge, X-: the −i edge, Y and Y- likewise in j). Z and Z- are drawn as the top face's closed outline.
  - **The trace:** one `scatter3d` at z = 0 (`role: faults`), with #535's hover text.
- **Clicks (D5):** the cell whose top face holds the point, tested against the two triangles drawn. Left-out cells are still cells. Away from every cell, and on a fault, there's no anchor.
- **Pins:** at the mean of the cell's top corners.
- **Served stats (D6):** `axes: "map"`, `length_unit`, and `faults` from the map trace. `summarize` says the map is in map coordinates.
- **No rule (D7):** nothing is detected or judged.

#### Large-grid reads (#544)

The M2 gate of agugun/arsnt-studio#106 for imported grids: a version opens without parsing text it has parsed before,
and a view reads only the property cells it draws (`arsnt/geo/array_cache.py`). The review API's answers are unchanged.

- **Measured first (D1):** `tools/bench_geo_review.py` imports synthetic grids (10k, 100k and 1M cells, eight
  keywords) and times opening, the first and next layer map, a section and distributions (20 warm repeats: median, p95,
  max) and peak memory. It prints numbers and sets no target; results are on #544.
- **The parser (D3):** `parse_cells` gives `parse_array`'s values as a numpy array. Runs of plain numeric lines go to
  numpy in one call; lines with a repeat, a keyword or a `/` follow `parse_array`'s rules token by token. Whenever a run
  doesn't parse to its own token count, the whole text is parsed by `parse_array`, so values and errors are always its.
  `read_array` keeps its list answer.
- **Derived binary copies (D6):** the first time a registered file is parsed, Core writes what it parsed under
  `<file_store>/cache/geo-arrays/`, named by the file's sha256:
  - a cell array as a flat float64 `<sha256>.npy`, memory-mapped read only after;
  - the grid file as `<sha256>.grid.npz`: SPECGRID, COORD, ZCORN, ACTNUM, MAPAXES and the map flag, from which the same
    `CornerGrid` is built (a change of plan from cell arrays only, recorded on #544: the grid's geometry was the larger
    cost).
  - **Never authoritative:** the source's hash is checked first, as before. A copy that is missing, unreadable, not
    flat float64 or not a whole grid is parsed again from the source and rewritten. A folder that can't be written
    means the parsed values are used directly. Deleting the folder changes no answer; no database row records a copy.
- **What's read, when (D2):** the hash check stays at open, so a changed file is left out of `keywords` as before and
  `meta` is unchanged. Each keyword is parsed at most once ever (to write its copy); after that, opening a version
  reads only the copies' headers, and a layer map or section touches only the cells of a property it draws. The grid's
  cell geometry is still computed over the whole grid, once per version, from its copy.
- **One geometry:** the grid's cell geometry (`volumes.cell_geometry`) is computed once per version and shared by grid
  quality, sections and map layer maps, which each computed it before.
- **Listing views computes nothing:** `figs`, `geometry_keywords` and `volume_groups` (asked by `meta`) answer from
  whether the corner-point grid loads with the version's dimensions (`volumes.has_corner_grid`), which every such grid
  has a geometry and bulk volumes for. The geometry is computed when a view first uses it.
- **A bounded cache (D4):** `ReviewApp` keeps the version asked for, its own version and the other version a
  comparison reads; opening another version lets the rest go. Previews are cached as before.
- **Whole populations (D5):** distributions, statistics and volumes still read every cell of the keyword they're about.

### 2. Anchors: what a comment is about

A click on the model panel turns into an **anchor**, a structured `item`:

| Clicked | Anchor |
| --- | --- |
| a well marker | `{"well": "W2"}` |
| a cell on a map or section | `{"cell": [i, j, k], "kw": "PORO"}` (plus `well` if it is a well cell) |
| a layer tab | `{"layer": 5}`, or `{"zone": "Lower"}` |
| a surface | `{"surface": "TopRes"}`, or `{"surface": "TopRes", "well": "W3"}` for a top misfit |
| a QC finding | `{"finding": "<check id>"}` |
| nothing (general) | `{}` |

#### What a finding is about (#497)

A QC finding (`qc_lib.finding`) is `{area, check, status, detail}`. Where its check determines what it is about
and it warns or fails, it also has `affects`, with only the keys that apply:

| Key | Value |
| --- | --- |
| `cells` | `{"count": n, "ijk": [[i, j, k], ...], "truncated": bool}`: 1-based, in global order (i fastest, then j, then k); at most `qc_lib.CELL_LIMIT` (1,000) listed, `count` exact, `truncated` when more were found |
| `layers` | layer numbers, 1-based |
| `wells` | well names |
| `zones` | zone names (the zone's top surface) |

The checks that record it: imported grids (`geo_import_qc_lib`): inverted and collapsed active cells, porosity
above `PORO_HIGH` or not above 0, permeability above `PERM_HIGH`, kv/kh above 1, NTG outside 0-1 (cells); layers
without active cells (layers); well paths that miss the grid or reach only inactive cells (wells). Built models
(`geo_qc_lib`): cells held at the build's clip limits and NTG outside 0-1 (cells), zones pinched to the minimum
thickness (zones), wells sharing a grid column (wells), layers without log data (layers). The checks, limits,
statuses and details are unchanged; a passing or n/a finding has no `affects`. The cell limit only bounds the
report's size: the full set comes from running the check again. A summary written before #497 has no `affects`,
which reads as "not recorded", never as "no cells". `/api/meta` (findings) and `/api/locate`'s describe of a
`{"finding": ...}` anchor pass it on unchanged. Example (a synthetic 3 x 2 x 2 imported grid, as written):

```json
{"area": "grid", "check": "Layers increase with depth (k down)", "status": "fail",
 "detail": "1 active cells have their bottom above their top",
 "affects": {"cells": {"count": 1, "ijk": [[3, 2, 1]], "truncated": false}}}
{"area": "properties", "check": "Net to gross within 0-1", "status": "fail", "detail": "0.800 to 1.200, mean 0.836",
 "affects": {"cells": {"count": 1, "ijk": [[2, 2, 1]], "truncated": false}}}
{"area": "volumes", "check": "Every layer has active cells", "status": "warn",
 "detail": "layers without active cells: [2]", "affects": {"layers": [2]}}
```

The anchor goes into `review_feedback.item` as JSON. Older free-text items still work: the column stays text, and
a value that isn't a JSON object is read as `{"text": ...}`. With the anchor and the view spec, the agent knows
exactly what was meant, and its tools can go straight to the data (`at_wells` row, cell values, log samples over
that layer's depth range).

### 3. Threads

One comment is often not enough. "Why is this high?" gets "the Vsh cut-off keeps a shaly interval", which gets
"use 0.4 then", which gets a proposal. `review_feedback` keeps its rule that a comment never changes. A new table
holds the conversation under it:

`review_messages`: `id, feedback_id → review_feedback, author_role ('reviewer' | 'modeler'), author, body,
views_json (list of view specs), notebook_file_id (optional evidence), created_at`. Append-only (trigger, like
`review_feedback`).

- The engineer's first message is the `review_feedback` row itself. Follow-ups are `review_messages`.
- The agent's replies are `review_messages` with `author_role = 'modeler'`. The modeler profile can write only
  that role. It still can't write `review_feedback`.
- A thread is **waiting on the agent** when the engineer wrote last and it is open. It is **waiting on the
  engineer** when the agent wrote last or a proposal is open. The workbench and `study_status` show both counts.
- Closing is the same as now: `answer_review_feedback(id, ..., "addressed", addressed_in_version_id)` or
  `"wontfix"`. The engineer can reopen a thread by writing in it (status back to `open`). That is the one status
  change the reviewer makes, and it is logged as a message.

### 4. Proposals: agree on a change before it is built

The agent doesn't rebuild on every comment. When a thread leads to a change, it posts a **geo proposal**:

`geo_proposals`: `id, feedback_ids (the threads it answers), base_version_id, spec_patch_json (JSON merge patch
on the geo spec, e.g. {"petro": {"vsh_cutoff": 0.4}, "layers": [8, 4]}), curves_patch_json, rationale,
expected_json (what it should change: "W2 layer 5 PORO 0.27 → ~0.22", "Lower HCPV −6 %"), preview_json (§6),
status ('proposed' | 'accepted' | 'rejected' | 'built' | 'superseded'), decided_by, decided_at, built_version_id`.

- The workbench shows a proposal as a card: the spec diff, the rationale, the expected effect and the preview if
  there is one. Accept or reject (with a comment, which goes into the thread).
- Accept is the engineer's only, as with HM proposals. The agent sees it accepted, builds the new version from
  `base spec ⊕ patch`, and records `built_version_id`. The new version's assumptions say "geo proposal 7". Then it
  answers the threads with that version.
- One open proposal per base version. A new one supersedes the old.
- In a study, a proposal that needs other data (a curve the data manager didn't load) is a `raise_request`, as
  now, not a proposal.

### 5. Version diff

`arsnt geo review <v_new> --against <v_old>`, or the diff tab, which defaults to the version the new one was
built from:

- **Spec diff:** the JSON patch between the two specs, and the curves used.
- **Numbers:** cells, zone pore volume and HCPV, mean φ / k per zone, top misfit RMS per surface, at-well error
  RMS, and leave-one-out error, side by side with the delta.
- **QC findings:** fixed, still there, new.
- **Maps:** difference maps per keyword and layer (same grid), or, if the layering changed, per zone (zone
  averages), with the two versions' maps side by side.
- **Threads:** the comments this version addresses, each with the view spec it was made on drawn for both
  versions. This is how the engineer checks "did it fix what I pointed at".

### 6. What-if preview (phase 3)

`build_grid` writes to a folder and has no side effects on the database. A preview runs it into a scratch folder
under `<file_store>/previews/` with `base spec ⊕ patch`, computes the diff numbers and the anchored views, and
attaches them to the proposal (`preview_json`). Nothing is registered, and no version is made. Previews are
deleted after `[geo_review] preview_keep_days`.

- The agent can preview its own proposal before posting it, so it can say what the change actually does, not
  just what it expects.
- The engineer can turn the same knobs in the proposal card (cut-offs, kv/kh, poro-perm a/b, layers per zone) and
  ask for a preview. A preview from the engineer becomes a proposal with `author_role = 'reviewer'`, which the
  agent then builds like any accepted one.
- If a full build on Norne-size data is too slow for an interactive preview, the preview skips the property
  kriging outside the anchored layers. This is measured in phase 3 and decided then.

### 7. How the agent hears the engineer

Through the database, as chosen. Three ways in, from simple to live:

1. **On request:** the engineer tells the agent in Claude Code ("there are comments on the geo model").
   `get_review_feedback()` already lists open threads, and now includes the messages, anchors and views.
2. **In a study:** `study_status` reports threads waiting on the agent and accepted proposals, and the coordinator
   hands the geo task back, as it does for feedback today.
3. **Review session (live):** the engineer says "review session on v42". The agent calls
   `await_review_activity(version_id, timeout_s=600)`, a blocking tool that returns as soon as a thread is waiting
   on it or a proposal is decided (or on timeout, and the agent calls again). The agent answers, posts, and waits
   again. It stops when the engineer ends the session in the workbench (a `session_end` message) or after
   `[geo_review] session_idle_min`. Each wait is one tool call, so the session costs nothing while the engineer is
   thinking.

The workbench shows whether a review session is active ("geo agent is listening") from the agent's last
`await_review_activity` heartbeat in a small `review_sessions` table.

### 8. The web app

- `arsnt geo review <version> [--against <v>] [--port 0]` starts a local server, bound to 127.0.0.1 only, and
  opens the browser (or prints the URL for the Claude desktop browser pane). Python standard library HTTP server
  or Starlette (decided in phase 1, preferably with no new dependency). The frontend is static HTML + plotly.js
  from the package, with no build step and no CDN.
- **Layout:** the version picker, QC badges and the session indicator at the top. On the left, the model panel
  with tabs (Surfaces, Layers, Sections, Wells, Distributions, Diff). On the right, the threads list (filter:
  waiting on me / on agent / all), the open thread and proposal cards. Pins are drawn on the figures as markers.
- **Reads** use `geo_qc_lib.load` with a cache per version. **Writes** go through the reviewer functions in
  `core/review.py` and the new `core/geo_review.py`, never raw SQL from the request handler.
- It works for any geo version, including ones from a deck. A deck-based version has no logs, so the well tracks
  show the model column only.

**Who is the reviewer.** The app writes as the reviewer (`ARSNT_REVIEWER` or the OS user, as now). An agent on
the same machine could reach a localhost port, so the server takes a random token at start. It is printed in the
engineer's terminal and passed in the URL fragment, never written to disk or the database, and every write needs
it. The app is not on the agents' tool lists, and `arsnt setup` doesn't allow `arsnt geo review` for the
agents.

**Approve / reject** stay where they are in phase 1 and 2: the app shows the exact `arsnt review approve geo
<id>` command with the QC report it was reviewed against. Moving approval into the app behind the token is a
decision for after phase 2 (see Decisions).

### 9. Tools and commands

Data server, geo profile (new):

| Tool | Does |
| --- | --- |
| `get_review_thread(feedback_id)` | the comment, anchor, view spec and all messages |
| `reply_review(feedback_id, body, views=[], notebook_path=None)` | a modeler message (views checked against the registry) |
| `render_review_view(spec)` | the figure's data summary as text for the agent (values at the anchor, ranges), so the agent can reason about what the engineer sees without a picture |
| `propose_geo_change(base_version_id, feedback_ids, spec_patch, rationale, expected, preview=True)` | a proposal (with a preview in phase 3) |
| `get_geo_proposal(id)` / `list_geo_proposals(version_id)` | status, decision, comment |
| `mark_proposal_built(id, version_id)` | after the build |
| `await_review_activity(version_id, timeout_s)` | blocks until something is waiting on the agent |

Changed: `get_review_feedback` also returns the anchor (parsed), the view spec and the messages.
`arsnt geo build` / `study build geo` take `--from-proposal <id>`, which applies the patch and records it.

Reviewer (CLI and the app): `arsnt geo review`, `arsnt review thread <id> [--reply ...]`,
`arsnt review proposal <id> accept|reject`.

The geo-modeler skill gets a **Review session** section: how to read an anchor, answer with views not prose
alone, when to propose versus investigate, never build without an accepted proposal (or an explicit instruction in
chat), and always answer the threads with the built version.

### 10. Tables

New: `review_messages`, `geo_proposals`, `review_sessions`. Changed: none (`review_feedback.item` holds JSON from
now on, which is still text). One new trigger: `review_messages` append-only. `geo_proposals.status` moves only
along proposed → accepted | rejected | superseded, accepted → built. Only the reviewer decides (the same
FORBIDDEN check as `hm_proposals`). This is additive, so existing databases are migrated in place.

The names are kind-neutral (`review_messages`, not `geo_review_messages`) on purpose: res and well get the same
workbench later, with their own figures in the registry and their own proposal table or a shared one (see
Decisions).

## Plan

**Phase 1: read-only workbench and anchored comments.**
`arsnt geo review`, the view registry over `geo_qc_lib`, the model panel tabs, pins, and anchored comments
written to `review_feedback` with the token. `get_review_feedback` returns anchors and views.
Gate: on hello, a comment pinned on a W1 cell in layer 2 arrives at the agent with the anchor and the spec.
`render_review_view` returns that cell's PORO, the W1 upscaled value and the layer's range. Browser check with
the built-in browser.

**Phase 1 as built** (`arsnt/geo/review_views.py`, `arsnt/geo/review_app.py`, `review_static/index.html`):

- `arsnt geo review <version> [--port N] [--no-open]` serves the workbench on 127.0.0.1 and prints the link with
  the session token in the fragment. Standard library `http.server`, one request at a time, no new dependency
  (decision 2). plotly.js comes from the installed plotly package (`plotly>=5.22` for label shadows), so there's no CDN.
  A tab that opens a restarted server's link takes the new token from the fragment.
- **Item format:** `review_feedback.item` holds `{"anchor": {...}, "view": {...}}`. Cells are **1-based** `[i, j, k]`,
  as in the deck. `core/review.get` parses every item into `anchor`, `view` and a short `label` (free text reads as
  `{"text": ...}`). So `get_review_feedback`, `arsnt review feedback` and `study_status` all show the label.
- **Views:** `surfaces`, `layer_map` (any layer, not only the QC notebook's three), `section` (through a well, or
  through a cell: `fig_section(..., cell=(i, j))` is new in `geo_qc_lib`), `well`, `at_wells`, `distributions`,
  `poroperm`. Every trace carries `meta.role`, and `locate()` turns a click into an anchor on the server. Comment
  pins are drawn on layer maps and sections, and a click on a pin opens its comment.
- **Workbench:** a cell, well, top, well-track depth, at-wells point or QC finding becomes the anchor. The panel
  shows the model's values there (every keyword, zone, depths, nearest well, the well's upscaled vs model values
  per layer, top misfits) and offers the next view (section along x / y through the cell, the layer map, the well
  track). "show view" on a comment reopens the view it was made on. The approve / reject commands are shown; the
  QC report is served at `/qc`.
- **Agent tools** (geo and reviewer profiles, read-only): `review_context(feedback_id)` gives the comment, the
  values at its anchor and a summary of its view. `render_review_view(spec, anchor)` gives the same for any view the
  agent wants to look at.
- **Safety:** writes need the token (`X-Review-Token`) and a Host of 127.0.0.1 / localhost on the server's port.
  Comments go through the reviewer profile's `add_review_comment` (audited). A finding anchor must be one of the
  version's. `arsnt setup` puts `Bash(arsnt geo review:*)` under `ask` for the agents.
- **Not yet:** versions from a deck have no QC payload, so the workbench refuses them for now (phase 2: read the
  model without logs). Picking a version switches the page; there is no side-by-side diff (phase 2).
- **Gate:** `tests/test_geo_review.py` runs on the logs-based test field (4 wells, 10 x 10 x 5) rather than hello,
  whose geo model has no logs to anchor to. A click on a layer map in B's column anchors
  `{"cell": [9, 3, 2], "kw": "PORO", "well": "B"}`. The comment posted there (token required) reaches the geo
  agent with that anchor and view, and `review_context` returns the cell's PORO, B's upscaled vs model values per
  layer and the layer map's values at every well. Bad specs (unknown figure, keyword or argument, layer out of
  range) are refused. The real server answers on 127.0.0.1 and refuses a foreign Host. Browser check: every tab,
  cell / top / finding anchors, posting, pins and "show view", in the Claude desktop browser pane, light and dark.

**Phase 2: threads, proposals, version diff, review session.**
`review_messages`, `geo_proposals`, `review_sessions`, the new tools, `--from-proposal`, the diff tab, and
`await_review_activity`.
Gate: the scripted loop on SPE9-from-deck and a synthetic logs case. The engineer pins a finding, the agent
replies with a section view and proposes `vsh_cutoff` 0.5 → 0.4, the engineer accepts, the agent builds v2 and
answers the thread, and the diff shows the anchored cell's change, the HCPV delta and the QC finding fixed. The
same loop as a `testing/geo_review_loop.sh` scenario.

**Phase 2 as built** (`core/review.py` threads and sessions, `core/proposals.py`, `geo/proposal_build.py`,
`geo/review_diff.py`, the workbench page):

- **Decision 3:** a kind-neutral `model_proposals` table (`model_kind` CHECK `geo` for now), so res and well need
  no new table in phase 4. `hm_proposals` stays as it is.
- **Threads carry everything.** `review_messages` (append-only: triggers refuse update and delete) has a `kind`:
  `message`, `answer` (the modeler's answer is kept here too, so a reopened thread keeps its history), `reopen` (the
  engineer writing in an answered thread: status back to open, response cleared), `proposal`, `accepted`,
  `rejected`, `built`. A thread waits on the modeler while it is open and the engineer wrote last (or nobody has
  replied), and on the reviewer while it is open and the modeler wrote last. So a decision on a proposal needs no
  event of its own: it is a reviewer message, and the thread waits on the modeler again.
- **Proposals:** a JSON merge patch on the base version's spec, limited to `layers`, `areal`, `petro`, `curves`,
  `contacts` and `min_thickness` (other surfaces need other tops: a data request). The merged spec is checked
  (layers per zone, cut-off ranges), and a patch that changes nothing is refused. Each proposal answers at least one
  open thread. A new proposal supersedes a waiting one on the same base, and an accepted one blocks new ones until
  it is built (a partial unique index plus triggers for the status moves). Accept or reject is the reviewer's only:
  `decide_geo_proposal` (reviewer profile), the workbench, or `arsnt review proposal accept|reject <id>`, where
  accept needs `accept` typed at the terminal, so an agent's Bash can't accept.
- **`--from-proposal`:** `arsnt geo build --from-proposal <id>` and `arsnt study build geo <study>
  --from-proposal <id>` build only an accepted proposal. They use the base's data (the study's tables, or the base's
  recorded tops and LAS files, refused if those changed since), with the merged spec. The version's assumptions name
  the proposal, its spec records `proposal_id`, and the proposal is marked `built` with a message in its threads.
  The agent then answers the threads with the version.
- **Diff** (`review_diff`, `/api/diff`, the Diff tab): spec keys changed, numbers side by side (cells, mean PORO,
  tops misfit RMS per surface, at-well RMS for phi / log10 perm / NTG, leave-one-out RMS, pore volume / HCPV /
  mean phi / perm per zone), and QC findings fixed / still / new. Maps compare by layer on the same grid, by zone
  mean when the layering changed, and not at all when the areal grid changed. The comments the version answers
  link to their view on either version. Default base: the proposal's base, else the version before. A new
  `diff_map` view (blue-red, centred on zero) is also open to `render_review_view`.
- **Review session:** `await_review_activity(model_name | version_id, timeout_s ≤ 1800)` returns `waiting_on_you`
  with the threads (at once if something already waits), `session_ended`, or `timeout`. It polls every 2 s on its
  own connection, outside the data server's lock, so the agent's other tools keep working. `review_sessions` holds
  one open session per model. The workbench shows "geo agent listening" (a wait in the last 60 s) and the counts
  waiting on each side, and "End session" ends it. `study_status` says how many open comments wait on the modeler.
- **Workbench:** threads with the agent's messages, "open view" on each view it attached, proposal cards (changes,
  expected, Accept / Reject with a reason, then the decision and "diff vN vs vM"), Reply / Reopen with an optional
  "with current view", the "waiting on me" filter, and polling every 4 s, so the agent's replies show up without a
  reload. Links between versions keep the token (session storage), and `?view=` / `?diff=` open a view or a diff.
- **Not in phase 2:** the gate's SPE9-from-deck run. Deck-based versions still have no QC payload, so the workbench
  and proposals refuse them; reading a model without logs is moved to phase 3. On the synthetic case no QC finding
  fails, so "fixed" is shown by the unit test of the diff, not by the scenario.
- **Gate:** `tests/test_geo_review_loop.py`, the loop with both sides:
  - pin, wake the waiting agent, reply with a view, the engineer's answer during a wait (other tools still answer);
  - checks on bad patches, supersede, accept (token needed);
  - build v2 (10 x 10 x 6) from it, once only;
  - diff by zone with its spec, numbers and thread, and `diff_map`;
  - answer, reopen, end the session while the agent waits;
  - rejection with a comment, and the database's status and append-only rules.

  `testing/geo_review_loop.sh` ([testing/geo-review.md](../../testing/geo-review.md)) runs the same through the real
  server and CLI in about 20 s. The browser check in the Claude desktop pane covers the thread with the agent's
  views, accepting in the card, the polled update after the CLI build, the diff tab and its "view on v1", and the
  listening indicator and End session.

**Phase 3: what-if preview.** Scratch builds, preview numbers and views on proposals, engineer knobs. Measure
preview time on Norne and decide the partial-kriging shortcut. Also: deck-based versions in the workbench (the
model read without logs or a QC payload), moved here from phase 2.

**Phase 3 as built** (`geo/preview.py`, the What-if tab, `review_views.load_db_only`):

- **Decision 4: both.** The engineer previews and proposes too. `request_geo_change` (reviewer profile) and the
  What-if tab's "Ask the agent to build this" make the engineer's previewed change a proposal by the reviewer,
  accepted at once, which the agent builds like any other. Without a ticked comment, the rationale becomes a
  general comment first, so every change has a thread.
- **Previews:** `preview_geo_change(base_version_id, spec_patch)` (geo and reviewer profiles) runs the version's
  own build (`build_grid`) on the base's own data with base spec ⊕ patch, into `<file_store>/previews/`.
  - The data: the study's tables and logs, or the recorded tops and LAS files. `base_inputs`, which
    `--from-proposal` now uses too, so a preview and the build from it read the same data.
  - Nothing is registered and no version is made. The arrays and layer depths are kept as `preview.npz`, the summary
    in `review_previews`.
  - The summary: changes, grid, numbers against the base, QC findings fixed / still / new (the notebook's checks run
    on the preview), and how maps compare.
  - A preview is drawn like a version (view specs with `preview_id`, `diff_map` against its base), and the agent's
    `propose_geo_change(..., preview_id)` attaches it, so a proposal card says what it does before anyone accepts it.
  - Grids are deleted after `[geo_review] preview_keep_days` (7); the summaries stay.
- **Timing; no partial-kriging shortcut.** Norne was the planned case, but it has no logs (a deck), so there is
  nothing to preview. On synthetic fields one build takes 0.9 s at 30,000 cells (10 wells), 1.9 s at 200,000 (20
  wells) and 6.2 s at 675,000 (30 wells); the test field takes about 0.1-0.7 s. Fast enough for an interactive
  preview, so the shortcut isn't needed.
- **Numbers:** the mean of every property is added (geometric for permeabilities), so a kv/kh change shows as
  `mean_PERMZ`. A change counts as 0 when the two values agree to the 5 significant digits shown, or within 1e-6:
  kriging isn't bit-for-bit, and an error statistic near zero is all noise.
- **Models without a QC payload** (from a deck, as the SPE1 sample study's) open in the workbench, read from the database alone
  (`load_db_only`).
  - Arrays come from their registered files, sha256-checked. Views are on cell indices (i, j, layer): layer maps,
    sections by layer, distributions, diffs. Inactive cells (ACTNUM 0) are blank.
  - Well, surface and log views are hidden: there are no tops or logs. Such versions can't be previewed or patched
    (no spec); true depths and 3D stay in the ResInsight static view.
- **What-if tab:** knobs for Vsh cut-off, kv/kh, poro-perm a / b, minimum thickness and layers per zone, each
  highlighted when changed from the version. Preview shows the difference map from the version (by layer or zone
  mean) or the preview's own map, the changes, the numbers that moved and the findings. Then "Ask the agent to
  build this", with the open comments to tick. Proposal cards show "by you" or "by the geo agent", and "show the
  preview" when they carry one.
- **Gate:** `tests/test_geo_review_preview.py`:
  - the agent's preview: refusals, drawn as a diff, attached only to its own patch;
  - the version built from that proposal has the preview's arrays, to rtol 1e-5;
  - the engineer's preview, views and clicks on it, and request: supersedes the agent's waiting proposal, the
    agent hears it, builds it ("by the engineer" in the assumptions); a request without a thread opens a comment;
  - pruning (grid gone, summary kept);
  - a preview from a study's data;
  - a geo model from a deck in the workbench by cell index (hello's until 1.2.0, SPE1's since, #356).

  `testing/geo_review_loop.sh` adds the what-if steps: 22 checks. v3, built from the engineer's kv/kh 0.05, changes
  only mean PERMZ, to the preview's value. Browser check: knobs, Preview, the PERMZ difference map, the numbers,
  "Ask the agent to build this" with no thread, and hello's model with its limited tabs.

**Phase 4: res and well.** The same workbench with their figure registries (SCAL curves, contacts on sections,
well trajectories and perforations against layers).

**Phase 4 as built** (`arsnt/reviews.py`, `res/review_views.py`, `res/preview.py`, `res/proposal_build.py`,
`well/review_views.py`):

- **Scope (decided with the engineer):** res gets everything geo has; well is reviewed only. A well model is built
  from data (wells, surveys, perforations, history, controls). A change to it is a data edit, the data manager's
  (a study request), so well has no proposals or previews.
- **One command per modeler:** `arsnt geo review`, `arsnt res review`, `arsnt well review` (since the
  review flow, also `arsnt review open <kind>`). The same app and page serve all three, by kind. `arsnt setup` asks before an agent starts any of them.
- **Kinds:** `arsnt/reviews.py` picks a kind's views module, which has one interface: load, views, view
  arguments, spec checks, figures with `meta.role` on each trace, click to anchor, describe, summarize, and the
  diff's metrics. Geo's controls stay the page's own. Res and well get generic controls from each view's arguments.
- **Res views:**
  - `kr` and `pc` per SATNUM, with `base_version_id` drawing the base's curves dotted;
  - `regions` (any region or grid keyword, by layer);
  - `contacts` per EQLNUM, with the base's where they differ;
  - `contact_section`: one row or column of cells at their depths, coloured by a keyword, with the OWC and GOC lines;
  - `aquifers`.

  Anchors: SATNUM curve and saturation, EQLNUM contact, cell, aquifer. `review_context` gives the end points, the
  pore volume in the gas cap, oil column and water per EQLNUM, or the cell's values and which interval it is in.
- **Res grid:** the static view's INIT when the version has one, else made from the geo version (cell-centre depths,
  PORV = bulk × PORO × NTG) with the version's region arrays. A res version without a QC payload (from a deck)
  reads its tables from the database.
- **Res proposals and previews:** `res.pipeline.resolve_spec` now holds what the build applies to a spec (SCAL
  tables, contacts, rock, aquifers, one region number per layer), shared by the build, the proposal check and the
  preview.
  - `preview_res_change` resolves the patched spec on the base's own grid, with no Flow run, in under a second. It
    compares pore volume per contact interval, contacts, end points per SATNUM, rock, region counts, and QC findings.
  - `propose_res_change`; `arsnt res build --from-proposal` and `arsnt study build res --from-proposal`.
  - The What-if knobs: datum pressure, OWC and GOC per EQLNUM; Swc, Sorw, nw, now and krw max per Corey SATNUM
    (measured tables have none); rock cr.
- **Well views:** `plan`, `well_section`, `perforated_cells`, `history`, `cumulative` and `schedule`. Paths need
  surveys, so a deck's cell completions show the schedule and history only. Anchors: well, MD, perforation (with
  its cells), cell, date and quantity. Diff numbers: wells, perforations, events, cumulative volumes, perforated
  length.
- **Tools:**
  - The kind-neutral ones (`review_context`, `render_review_view`, `get_review_thread`, `reply_review`,
    `review_diff`, `await_review_activity`) work for geo, res and well, by the modeler's profile.
  - Res gets `preview_res_change` and `propose_res_change`.
  - Generic `get_proposal`, `list_proposals`, `decide_proposal`, `request_change` and `preview_change` serve any
    kind; the geo-named tools stay.
- **Database:** `model_proposals` and `review_previews` are rebuilt in place with `model_kind IN ('geo','res')`
  (migration `model_proposals_res`, rows kept).
- **Spec diffs** key a list of objects by its satnum, eqlnum or region: `scal.2.nw 3 -> 2.5`, not the whole list.
- **Gate:** `tests/test_review_res_well.py`:
  - res: views, refusals, clicks on a curve, a region cell and a section cell; a comment pinned on EQLNUM 1's OWC;
    the res agent hears it and sees the pore volumes, previews OWC 2100 → 2060 (oil PV moves to water), replies with
    the preview's contacts view, and proposes; refusals; built only after accept; the diff; then the engineer's own
    SCAL change (`scal.2.nw`), previewed with the base curves dotted, requested and built;
  - well: views, clicks on a perforation and a history month, comment, the well agent's session, review_context,
    reply; no proposals or previews; the diff between two versions;
  - res and well models from a deck in the workbench (SPE1's since 1.2.0, #356);
  - the proposal kinds and per-item spec diffs.

  Browser check in the Claude desktop pane: the res tabs, the thread with the engineer's proposal card, the What-if
  knobs (SATNUM 2 nw 3 → 2.5), the preview over the dotted base curves; the well tabs (no What-if) and a click on a
  perforation.

**Approval in the workbench (decision 1)** (`review_app.decision_state` / `decide_version`, the page's decision
box): approve and reject move into the workbench, for geo, res and well alike, with three safeguards on top of the
session token.

- **Started from a terminal:** `arsnt geo|res|well review` lets the app decide only when its stdin is a
  terminal. A workbench an agent starts (with no terminal, after `arsnt setup`'s permission prompt) shows the
  `arsnt review approve|reject` commands instead and refuses `/api/decide`, as do tests and scripts unless
  they pass `can_decide=True`.
- **Typed confirmation:** the model name and version (`FieldG_Geo v2`), as the terminal asks for `approve`.
- **Open change comments block approval:** the box lists them, and the server refuses. Questions and notes only
  show. Reject needs a comment, which reaches the modeler as a terminal rejection's does.
- **Same decision as the terminal:** it goes through the reviewer profile's `approve` / `reject` (audited, in
  `approvals`), against the QC report the app serves at `/qc`.
- **Gate:** `tests/test_review_decide.py`:
  - refused on a workbench without a terminal;
  - the token, the confirmation, a change comment blocking (a question doesn't);
  - approved once it is answered, with the approval's QC report and the audit entry;
  - not twice;
  - a rejection needs and passes on its comment;
  - res the same way.

  Browser check: the box with the blocker, Approve disabled, Reject enabled by the confirmation and a reason, and
  the version rejected with its reason in the threads.

**The review flow: steps, version chain, fluid** (after decision 1; `review_static/index.html`, `review_app.versions`,
`fluid/review_views.py`, `reviews.WORKBENCH`, `arsnt review open`). The engineer found the review hard to follow:
the QC report, the QC findings tab, the terminal commands and the review session all said parts of the same thing,
and fluid was reviewed another way. Review is now one loop in one place, the same for every kind:

```
 1 QC report ──► 2 Discuss ──► 3 Decide            (the step strip at the top of the workbench)
      ▲              │
      └── vN+1 ◄─────┘  accepted proposal or answered comments: the new version opens on its QC report,
                        with what changed on top
```

- **Step strip:** 1 QC report · 2 Discuss · 3 Decide, worked out in the page from what it already has:
  - QC report: fail / warn / pass counts;
  - Discuss: comments waiting on you, on the agent, or open on this version (the session counts and the decision's
    blockers);
  - Decide: ready, blocked by N change comments, not submitted, or the decision made; "in your terminal" when the
    workbench can't decide.

  The step to be on is marked: the report until its tab has been opened, then Discuss while anything is open or
  the version isn't waiting for review, then Decide. A click goes to the step: the report tab, the comment box,
  the Decision box (or the terminal commands).
- **QC report tab:** the first tab, where the workbench opens (a deep link to a view or a diff still opens there).
  It holds the findings (a click pins a comment, as before) and the report itself in an iframe from `/qc`, with a
  link to open it in its own tab. It replaces the QC findings tab, the header's QC report link and the QC badge:
  the report is shown in one place. The Decision box's link opens the tab.
- **Version chain:** `ReviewApp.versions(name)` gives each version with its status, the proposal it was built from
  (and on which version) and the comments it answered. It rides `/api/meta` and the 4-second `/api/comments` poll,
  so an open page sees a new version without a reload.
  - The version picker says where each version came from: "v2 · from proposal #1 on v1", "answers #3", "first
    build".
  - A version that appears while the page is open is offered in a bar under the steps: Open (lands on its QC
    report tab) or Later.
  - A later version's QC report tab starts with **what changed** from its base (`review_diff`'s default base):
    the proposal's rationale, the spec changes, QC findings fixed / still there / new, and the comments it answers,
    with a link to the Diff tab.
- **One command:** `arsnt review open <fluid|geo|res|well> <version> [--port] [--no-open]`. `arsnt
  <kind> review` stays as the same thing per model, and `arsnt fluid review` is new. `arsnt setup` puts
  `review open` and `fluid review` under "ask" with the others.
- **Fluid in the workbench, light:** `reviews.WORKBENCH` (fluid, geo, res, well) is what the workbench opens;
  `reviews.KINDS` (geo, res, well) stays the kinds with threads and live sessions, so the agents' thread tools
  still refuse fluid. `fluid/review_views.py` has the views interface with no figures:
  - the QC report tab (its plots are the report's), findings, comments, the step strip, the chain and the Decision
    box (same safeguards);
  - anchors: a QC finding, `text`, or general;
  - diff numbers from the build's `qc_json` metrics (Psat lab and model and its error, Rs and Bo at Pb, GOR, API);
  - no views, proposals, previews or threads. `/api/meta` says `threads: false`, and the page drops Reply and the
    listening indicator: the fluid modeler answers comments in its next version, as before.
- **Skills and docs:** the modeler skills and the workspace `CLAUDE.md` name `review open` and the three steps; the
  fluid skill reads finding anchors; the study coordinator points the engineer to `review open` at approval time.
  The user guide's review parts follow the same steps (QC report, then discuss and decide) for all four models.
- **Gate:**
  - `tests/test_geo_review.py`: the page has the strip, the QC report tab first and the iframe; `/qc` serves the
    report;
  - `tests/test_geo_review_preview.py`: after a build from the engineer's proposal, the next poll's chain has v2
    from that proposal on v1, and `/api/meta` agrees;
  - `tests/test_review_fluid.py`: fluid in the workbench (meta without views or threads, the report, a comment on
    the model, a finding-only anchor check, a thread reply refused, approval blocked by the change comment, then
    approved once it is answered); `review open` for each kind and the per-model forms.

  Browser check in the Claude desktop pane: geo v3 opens on its report with the strip (0 fail, no open comments,
  ready), a change comment turns it to "waiting on the geo agent" and "blocked by 1 change comment"; the picker's
  chain, the new-version bar (Open, Later), what changed from v2 and its Diff link; a demo fluid version through
  `arsnt review open fluid 1` with its findings, the report, a question pinned on the Psat finding, and no Reply.
  The QC report itself loads MathJax 2 and 3 several times and logs errors from that, inside the iframe or not.

## Decisions

1. ~~**Approval in the app.**~~ Settled after phase 4: approve and reject in the app, with safeguards (see
   **Approval in the workbench** under Plan).
2. ~~**HTTP stack.**~~ Settled in phase 1: the standard library's `http.server`.
3. ~~**Proposal table.**~~ Settled in phase 2: a kind-neutral `model_proposals` (geo only for now).
4. ~~**The engineer's own proposals.**~~ Settled in phase 3: yes, previewed and accepted at once.
5. **3D.** ResInsight stays the 3D view (a button that opens the static view at the anchored cell). Or is a
   light in-browser 3D view (plotly mesh of the active cells, one property) worth adding in phase 2?
