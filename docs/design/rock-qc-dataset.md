# Rock (SCAL) QA/QC source dataset — M0A.4a (#469), M0A.4b (#471), M0A.4c (#475), M0A.4d (#477), M0A.4e (#479), M0A.4f (#481), M0A.4g (#487), M0A.4h (#489), M0A.4i (#490)

The first rock data adapter under #440 (component datasets) and #439 (rule mapping), and the rock counterpart of
the fluid source dataset ([fluid-qc-dataset.md](fluid-qc-dataset.md), #465). It projects what a res version
stores, with the existing deterministic saturation-function rules as explicit outcomes. It adds no engineering
predicate, threshold, tolerance or review decision. Its declared transport for Studio is `arsnt res qc-data`
(#475, below).

## Entry point and read boundary

`arsnt.validators.rock_qc_dataset.read_rock_qc_dataset(con, version_id)` returns a strict-JSON-compatible
dictionary. It reads the res version header, the SATNUM/ROCKNUM `res_properties` rows with their `files`
registrations, and the six tables `swof`, `sgof`, `swfn`, `sgfn`, `sof3` and `rock` in one SQLite read
transaction. It opens and releases that transaction only when the caller has none, so a caller transaction
(including an uncommitted draft) is left open. A concurrent writer cannot mix table snapshots. After the rows
are materialized, all projection is pure (`build(header, props, tables)`), with no further query.

There is no migration, database or file write, model regeneration, notebook or HTML access, and the registered
region array files are not opened. An unknown version, a nonpositive ID, a row of another version, a duplicate
composite key or an unknown unit system raises; no partial dataset is returned.

`validators.res.validate` is unchanged and remains the production check used by the existing review and approval
gates. This module reproduces its comparators so the outcomes are traceable to it.

## Envelope v1

| Field | Meaning |
| --- | --- |
| `schema` | `{"name": "arsnt.rock_qc_dataset", "version": 1}` |
| `revision` | res version `id`, `res_model_id`, `version`, `model_name`, `unit_system`, `geo_version_id`, `origin`, captured `status` (not acceptance) |
| `saturation_family` | `SWOF`, `SWFN`, `mixed` or `none`, from which tables hold rows |
| `grid_cells` | nx·ny·nz of the res version's geo grid (#471) |
| `region_sources` | SATNUM and ROCKNUM provenance, array read state and distinct values (below) |
| `rocknum_rock_evidence` | ROCKNUM values beside the ROCK regions, evidence only (#471) |
| `derived_end_points` | the QC notebook's per-SATNUM end points, labelled derived (#471) |
| `simulator_endpoints` | OPM Flow's unscaled table endpoints per SATNUM: SWL…SGU (#477), KRW…PCG (#479); derived evidence |
| `rock_pore_volume` | OPM Flow's ROCK pore-volume formula, the stored coefficients per ROCK record and the record-selection rule (#481); evidence |
| `stored_source_fingerprint` | format `arsnt.rock_qc_source.v2` (v1 before #487), `sha256` |
| `tables` | the six source populations in the order above, even when empty |
| `rule_catalog` | 86 rule identities/versions (62 from #469, 18 region and 6 notebook from #471) with family, legacy key/severity, `legacy_source` and definition |
| `outcomes` | one entry per evaluated scope, including N/A and not evaluated |
| `counts` | totals by result and by applicability; instances, not distinct rules |
| `scope_gaps` | what this dataset does not evaluate (below) |
| `engineering_eligibility` | always `not_evaluated` |

No overall severity, pass/fail or acceptance is computed. A rule fail is a predicate result, not a policy
decision, and the rules are not a complete rock engineering catalog.

## Stored tables, references and units

Each table has `table`, `key_columns`, `columns` (`name`, `is_key`, `unit`, `role` of `revision`, `region`,
`saturation` or `quantity`), `row_count` and `rows`. Keys are `(version_id, satnum, saturation)` for the five
saturation tables and `(version_id, region)` for ROCK (the region a ROCKNUM value selects). Rows are ordered
numerically by key, with an exact typed fallback for invalid key values.

Every cell keeps its SQLite scalar kind and round-trip string (`{"kind","value"}`), plus `number`: the finite
numeric value for plotting, or null for null, text, BLOB or nonfinite values. Infinity and NaN never appear as
JSON numbers. Every row reference in the outcomes uses the same `{table, key:[{column, kind, value}]}` identity
as `rows[].ref`, and resolves to exactly one source row.

Units label the stored deck values; nothing is converted:

| Columns | METRIC | FIELD |
| --- | --- | --- |
| `sw`, `sg`, `so` | fraction | fraction |
| `krw`, `krow`, `krg`, `krog` | dimensionless | dimensionless |
| `pcow`, `pcog` (pressure difference, as OPM documents SWOF/SGOF/SWFN/SGFN) | bar | psi |
| `rock.p_ref` | bar | psia |
| `rock.cr` | 1/bar | 1/psi |

Pc sign follows the stored table (Pcow = Po − Pw, Pcog = Pg − Po in the deck convention). A negative Pc is not
flagged: no rule or schema constraint forbids it.

## Region sources

For SATNUM and ROCKNUM: `source` is `constant` (with the typed `const_value`), `file` (with `file_id`,
`file_kind`, the registry's `registered_sha256` and `registered_size_bytes`, and the recorded `recorded_min` and
`recorded_max`), or `absent` (the simulator default of one region; the legacy validator also assumes 1).
Since #471 each also has `array` (`state`, `reason`, `read_size_bytes`), `values_read` (true only for a verified
file) and `distinct_values` (`[{value, cells}]`; a constant covers every grid cell). See the region section below.

## Rules and outcomes

| Family | Rules | Source and comparator |
| --- | --- | --- |
| `presence` | 5 | `validators.res`: one family only (`sat_family`), SWOF when no second family, SWFN and SOF3 in the second family (`required`), ROCK present (`required`). The legacy message is kept on a fail. |
| `numeric` | 19, one per REAL column | Finite numeric value, plus the existing schema CHECK only: saturation and kr in [0, 1], `p_ref` > 0, `cr` ≥ 0, Pc finite only. |
| `region_key` | 6, one per table | `satnum`/`region` is an integer ≥ 1 (declared INTEGER, CHECK ≥ 1). |
| `table` | 32 | `validators.res` per SATNUM: at least 2 rows; strictly increasing saturation; kr monotonic; kr = 0 at the stated end; Pc trend warnings; SGOF starts at Sg = 0; kro at connate water between SWOF and SGOF, and between SOF3 krow and krog at the highest So, `abs(difference) > 1e-6` warns. Same order, exact equality and severity (`error` or `warning`). |

Each outcome has `family`, `rule_id`, `rule_version`, `legacy_key`, `legacy_severity`, `scope` (`table`, the
`column` where defined, the typed `satnum` for table rules), `applicability` (`applicable`, `not_applicable` or
`unknown`), `result` (`pass`, `fail`, `not_applicable` or `not_evaluated`), a machine-readable `reason` and
`evidence`. Evidence holds the ordered row references, violating adjacent pairs with their values, the compared
endpoint values with difference and tolerance, or the invalid cells.

Explicit non-results:

| Result / reason | When |
| --- | --- |
| `not_evaluated` / `table_empty` | numeric or key rule on an empty table: unknown, never a pass |
| `not_evaluated` / `fewer_than_two_rows` | table rules after a failed minimum-row rule (the legacy validator stops there too) |
| `not_evaluated` / `invalid_input` | a cell the rule compares is null, text, BLOB or nonfinite; the invalid cells are listed |
| `not_evaluated` / `invalid_region_key` | the SATNUM group's key is not a valid integer |
| `not_evaluated` / `mixed_saturation_family` | both families hold rows: the legacy validator does not run the second family's rules or the family presence rules |
| `not_applicable` / `no_swof_table_for_satnum` | SGOF kro consistency where SWOF has no table for that SATNUM |
| `not_applicable` / `swfn_family_selected`, `swfn_family_not_selected` | presence rules of the family not in use |

The probe behind the numeric rules: SQLite's CHECKs admit `pcow`/`pcog` as +Infinity, text or BLOB (no CHECK),
`p_ref`/`cr` as +Infinity or text, and `satnum` as text or 1.5. The legacy validator raises `TypeError` on a text
Pc; the dataset reports it as invalid and keeps evaluating the unaffected columns.

## Stored-source fingerprint

SHA-256 over the UTF-8 bytes of `json.dumps(..., ensure_ascii=True, sort_keys=True, separators=(",", ":"),
allow_nan=False)` of `{format, header, regions, tables}`: the header fields `id`, `res_model_id`, `version`,
`unit_system`, `geo_version_id`, `origin` and, since format v2 (#487), `rock_selector` as typed scalars; per region keyword `keyword`, `source`,
`const_value`, `file_id`, `registered_sha256`; and each table's rows in dataset order, every column as
`{kind, value}`. It excludes plotting numbers, model name, status, description, spec/assumption JSON, QC report
files, rules and outcomes. It is a scoped content fingerprint, not full model identity, artifact authenticity,
a persisted run, freshness proof or authorization. A data or region registration change changes it; a rename or
review status change does not.

## Scope gaps (reported in the envelope)

- `rocknum_rock_correspondence_has_no_rule`: no existing rule ties ROCK rows to ROCKNUM values. Since #471 they
  are shown side by side in `rocknum_rock_evidence`, with no outcome.
- `notebook_static_view_region_checks_not_mapped`: the notebook's region checks (SATNUM/EQLNUM tables against
  Flow's active cells, FIPNUM pore volume) need the Flow static view; contacts and aquifers belong to #441.
- `laboratory_scal_not_persisted`: no laboratory SCAL samples or measurements are stored, so no lab overlay or
  match statistics exist.
- `unsupported_keyword_families_not_stored`: SLGOF, SOF2, ROCKTAB, ENDSCALE, STONE1/2, EHYSTR/IMBNUM.
- `region_contact_aquifer_rules_not_mapped`: the remaining `validators.res` rules (regions, SWATINIT, contacts,
  aquifers) belong to initialization and reservoir QC.
- `deck_tolcrit_and_endpoint_scaling_not_read` (#477): `simulator_endpoints` use TOLCRIT's simulator default and
  are table endpoints; a deck's own TOLCRIT or ENDSCALE arrays sit in its pass-through keywords, which a res
  version does not see.
- `deck_rockopts_rockcomp_not_read` (#481): a deck's ROCKOPTS (STORE reference pressure, record selector) and
  ROCKTAB/ROCKCOMP compaction sit in its pass-through keywords, which a res version does not see.
- `deck_rockopts_may_override_stored_selector` (#487; before it `rock_record_selector_not_determined`, #481): a
  deck rebuilt from imported data may carry its source's own ROCKOPTS (imports made before #485, `ROCKOPTS …
  SATNUM`), which the deck builder follows over the stored selector (`render.rock_selector`); a res version does
  not see it.
- `immutable_run_binding_not_implemented` (before #475: `transport_and_immutable_run_binding_not_implemented`; the
  transport now exists, a QC-run binding does not), `engineering_policy_and_acceptance_not_evaluated`.

## Transport: `res qc-data` (#475)

`arsnt --config <workspace.toml> res qc-data <version_id> --json` prints this dataset, declared in
`arsnt contract --json` as `commands["res qc-data"]` with `dataset_schema` `{name: "arsnt.rock_qc_dataset",
version: 1}`, its top-level keys and exit codes (0: the dataset, failed checks and unread arrays included; 1:
refused, reason on stderr, nothing on stdout). `arsnt.res.qc_data.read_workspace_rock_qc_data(cfg, version_id)`:

- accepts only a positive integer version ID and a `current` workspace (`database_state`); never creates or
  migrates one;
- opens the database read-only (`?mode=ro`, `PRAGMA query_only`), rechecks the schema version and pending
  migrations in its read transaction and captures the rows and registry records there (`_capture`);
- reads the registered SATNUM/ROCKNUM arrays after that transaction (`read_arrays`, #471's verification) and
  builds the same envelope as `read_rock_qc_dataset`.

No location rule is added for array files: registered `property` files legitimately live outside the file store
(deck imports, res specs), so the registered path, regular-file, no-symlink, size and SHA-256 checks apply as in
#471. There is no laboratory artifact selection (nothing is persisted), and the res QC report is not read. The
schema identity lives in `rock_qc_schema.py` so `arsnt contract` does not import the dataset's notebook code.
The Studio side is in [studio-contract.md](../studio-contract.md).

## Verification

`tests/test_rock_qc_dataset.py`: legacy parity on 34 valid and mutated fixtures, with and without ROCK (both
families, mixed, empty, single-row, regions without a SWOF table, tolerance boundary, negative Pc), comparing
fail outcomes with legacy findings by key, severity, SATNUM and count, and checking the legacy validator output
is unchanged; exact violation evidence; reference resolution; invalid values (text and BLOB Pc, Infinity and text
ROCK, text and noninteger region keys) with strict JSON; FIELD/METRIC labels; region registration without file
access; fingerprint recomputation and change scope; unknown version; caller transaction; concurrent WAL writer.
A source-level test is not field UAT or engineering validation.

## Region arrays and SATNUM coverage — M0A.4b (#471)

`rock_regions` maps the SATNUM/ROCKNUM rules of `validators.res.validate` (sites res.003–005 and res.007–010 in
Studio #100's inventory) over the validator's population: every cell of the res version's geo grid.

**Verified read.** `read_rock_qc_dataset` captures each registered array's `files` record (path, kind,
SHA-256, size) in the same read transaction as the tables. After the transaction it opens only that registered
path (`O_NOFOLLOW`), reads the bytes once, and parses those same bytes with the validator's parser
(`_util.parse_array`, split out of `read_array` with no change in behavior). `build()` itself does no I/O.

| `array.state` | `reason` | Effect |
| --- | --- | --- |
| `verified` | `registered_bytes_match` | values used |
| `unavailable` | `file_missing`, `unparseable` | `array_read` fails, as the validator's "cannot read" error |
| `refused` | `invalid_registration` (kind not `property`, bad digest or path), `symlink`, `not_regular_file`, `file_unreadable`, `size_mismatch`, `hash_mismatch` | `array_read` not evaluated; stricter than the validator, which reads the path as it is |
| `not_read` | `not_read` | `build()` called without reads |
| `not_applicable` | `constant_source`, `absent_source_default_1` | no file |

**Rules** (`family: region`, `legacy_source: arsnt/validators/res.py`, legacy key, severity and message kept):

| Rule | Validator site | Result |
| --- | --- | --- |
| `rock.region.<kw>.array_read` | res.003/004 `array_read` error | file sources only |
| `rock.region.<kw>.array_length` | res.005 `array_length` error | file sources only |
| `rock.region.<kw>.integer_values` | res.007 `range` error | only once the length is right, as the validator |
| `rock.region.<kw>.contiguous` | res.008 `regions` error | every value set the validator holds |
| `rock.region.satnum.tables_cover.<table>` | res.009 `regions` error | per saturation table with rows |
| `rock.region.satnum.tables_used.<table>` | res.010 `regions` warning | only when no table is missing (the validator's `elif`) |

Deliberate differences, where the validator would fall back silently: when the SATNUM array is unavailable,
refused or has invalid values, the validator uses `max(SATNUM)` of whatever it holds or one region; here coverage is
`not_evaluated` with that reason. An absent SATNUM uses one region (`satnum_basis = absent_source_default_1`), as
the simulator and the validator do. ROCKNUM has no coverage rule: `rocknum_rock_evidence` lists its distinct values
and the ROCK regions, with `rule: null`.

## Notebook end points and diagnostics — M0A.4b (#471)

`rock_diagnostics` restates the res QC notebook's SCAL and ROCK diagnostics (`notebooks/res_qc_lib.py`,
`scal_checks` and `rock_checks`), with `family: notebook`, `legacy_source` the notebook, `legacy_key` the check
label and `legacy_severity` the notebook's status on a violation (`warn`, or `fail` for "SWOF present"). The
catalog lists each constant with its value and `role: qc_report_diagnostic`: they are recorded diagnostic
constants, not engineering acceptance criteria.

| Rule | Notebook check | Criterion |
| --- | --- | --- |
| `rock.notebook.scal.swof_present` | SWOF present | end points can be read |
| `rock.notebook.scal.mobile_oil_window` | mobile oil window | 1 − Swc − Sorw ≥ `MOBILE_WARN` (0.2) |
| `rock.notebook.scal.kro_connate` | kro at connate water, SWOF and SGOF | \|Δ\| ≤ `KRO_TOL` (1e-6) |
| `rock.notebook.scal.sgof_within_room` | SGOF ends within 1 − Swc | last Sg ≤ 1 − Swc + 1e-6 |
| `rock.notebook.scal.pcow_trend` | Pcow does not rise with Sw | each step ≤ 1e-12 |
| `rock.notebook.rock.cr_range` | compressibility in the usual range | `CR_RANGE`: METRIC 1e-6–1e-3 1/bar, FIELD 7e-8–7e-5 1/psi |

`derived_end_points` holds, per SATNUM with SWOF-shaped rows, the output of `res_qc_lib.end_points` itself (Swc,
Sorw, krw at Sorw, kro at Swc from SWOF and SGOF, mobile oil, Pc maximum and at maximum Sw, Sgc, Sg maximum, Sorg),
its `basis` (stored SWOF/SGOF rows, or SWFN/SGFN with krow/krog interpolated from SOF3 by `core.satfun.swof_sgof`,
as the notebook loads them) and the stored source rows. These are derived values, not stored rows.

Each SATNUM is projected on its own, with the model's saturation family as the notebook chooses it. A SATNUM
with SWOF but no SGOF, in a model where another has SGOF, has those two checks
`not_applicable / no_sgof_table_for_satnum`; the notebook lists them as `n/a` (before #473 it compared with NaN
and reported two warnings). Where no SATNUM has SGOF the notebook does not list them. The deliberate difference
that remains: a SATNUM or ROCK row with a null, text, BLOB or nonfinite input
value is `not_evaluated / invalid_input` (the notebook would raise), and the others are still evaluated.

## Verification (#471)

`tests/test_rock_regions_diagnostics.py`: region parity with `validators.res` on 12 fixtures with real registered
array files and constants (absent, two regions, missing and unused tables, wrong length, gaps, constants, ROCKNUM
file, gaps and length, second family), validator output unchanged; distinct-value and coverage evidence; ROCKNUM/
ROCK evidence without an outcome; changed bytes (hash and size), symlink, unparseable file and wrong registration
kind; notebook parity with `scal_checks`/`rock_checks` on 17 fixtures (mobile window below and at 0.2, kro,
room, Pcow, SWOF-only, a SATNUM without SGOF, no saturation functions, second family, compressibility at and beyond both ends in METRIC
and FIELD); end points equal to `end_points`; invalid inputs.

`tests/test_rock_qc_contract.py` (#475): the declaration (schema, keys, exit codes, contract 1) and a light
contract import; output equal to the in-process reader with no database, WAL, registry or file change and no
writable connection; first and second family, SWOF only and an empty model; missing, changed, resized and
symlinked arrays as explicit states with exit 0; missing, older, newer and pending workspaces, unknown, zero and
other-kind version IDs as exit 1 with no stdout; non-integer IDs; one snapshot under a concurrent WAL writer.

## Simulator table endpoints — M0A.4d (#477)

`simulator_endpoints` holds, per SATNUM of the model's saturation family, the raw (unscaled) table endpoints as
OPM Flow derives them, reproduced in `arsnt/validators/rock_endpoints.py` from opm-common
`opm/input/eclipse/EclipseState/Grid/SatfuncPropertyInitializers.cpp` at commit
`c5d350e7fa29e4515d72707c2092bb05928d5542`:

| Endpoint | Family I (SWOF/SGOF) | Family II (SWFN/SGFN/SOF3) | OPM function |
| --- | --- | --- | --- |
| SWL | first Sw of SWOF | first Sw of SWFN | `findMinWaterSaturation` |
| SWU | last Sw of SWOF | last Sw of SWFN | `findMaxWaterSaturation` |
| SWCR | last Sw with Krw ≤ TOLCRIT | same, SWFN | `findCriticalWater` |
| SGL | first Sg of SGOF | first Sg of SGFN | `findMinGasSaturation` |
| SGU | last Sg of SGOF | last Sg of SGFN | `findMaxGasSaturation` |
| SGCR | last Sg with Krg ≤ TOLCRIT | same, SGFN | `findCriticalGas` |
| SOWCR | 1 − (first Sw with Krow ≤ TOLCRIT) | last So with Krow ≤ TOLCRIT (SOF3) | `findCriticalOilWater` |
| SOGCR | 1 − (first Sg with Krog ≤ TOLCRIT + SWL) | last So with Krog ≤ TOLCRIT (SOF3) | `findCriticalOilGas` |

- The critical scans are OPM's `std::lower_bound` (`crit_sat_increasing_KR`, `crit_sat_decreasing_KR`),
  reproduced step by step: a Kr column that does not rise or fall steadily gets what Flow's binary search gives
  (the existing table rules report the ordering). SOGCR sums Sg and SWL before subtracting from one, as OPM does.
- TOLCRIT is the OPM Flow keyword's default, 1e-6, recorded per entry in `simulator_constants` with its source;
  it is not an ARSNT threshold.
- Each endpoint has `state` (`evaluated`, `not_applicable`, `not_evaluated`), `reason`, `value` (typed, with a
  plotting `number`), `unit` (`fraction`), `source_rows` (typed row references; SOGCR also cites SWL's row),
  `definition` and `opm_function`. Reasons: `read_from_table`, `derived_from_table`;
  `no_water_table_for_satnum`, `no_gas_table_for_satnum`, `no_oil_table_for_satnum` (family II without SOF3);
  `no_immobile_state` where OPM's scan has no answer (an increasing Kr already above TOLCRIT at the first row or
  never above it, a decreasing Kr never at or below it: OPM asserts or reads out of range); `invalid_input` with
  the invalid cells (the schema's CHECKs normally prevent these); `swl_<reason>` for family I SOGCR when SWL is
  not evaluated.
- No saturation tables, or a mixed family (which OPM refuses; the presence rules report it): an empty list.
- Evidence only: no rule, outcome, threshold, ordering or feasibility check, or severity. These are not the QC
  notebook's `derived_end_points` (its Sgc, for example, is the last Sg); both are kept, each labelled.

`tests/test_rock_endpoints.py` (#477): each endpoint of both families traced to its OPM function (TOLCRIT itself
immobile, a value just above it), SOGCR's summation order (Sg + SWL = 1 gives 0), OPM's binary search on an uneven
Krw, no immobile state (three ways), missing water, gas and SOF3 tables, invalid cells, empty and mixed families,
and no added rule or outcome.

## Relative permeability and capillary pressure endpoints — M0A.4e (#479)

Each `simulator_endpoints` entry also holds KRW, KRWR, KRG, KRGR, KRO, KRORW, KRORG, PCW and PCG, from the same
pinned `SatfuncPropertyInitializers.cpp`, with OPM's `TableColumn::lookup`/`eval` (`Tables/TableColumn.cpp` at
the same commit) for the interpolated ones:

| Endpoint | Family I (SWOF/SGOF) | Family II (SWFN/SGFN/SOF3) | OPM function |
| --- | --- | --- | --- |
| KRW | last Krw of SWOF | last Krw of SWFN | `findMaxKrw` |
| KRWR | Krw at Sw = 1 − (SOWCR + SGL) | same, SWFN | `findKrwr` |
| KRG | last Krg of SGOF | last Krg of SGFN | `findMaxKrg` |
| KRGR | Krg at Sg = 1 − (SOGCR + SWL) | same, SGFN | `findKrgr` |
| KRO | first Krow of SWOF (first Krog of SGOF without water) | last Krow of SOF3 | `findMaxKro` |
| KRORW | Krow at Sw = SWCR + SGL | SOF3 Krow at So = 1 − SWCR − SGL | `findKrorw` |
| KRORG | Krog at Sg = SGCR | SOF3 Krog at So = 1 − SGCR − SWL | `findKrorg` |
| PCW | first Pcow of SWOF | first Pcow of SWFN | `findMaxPcow` |
| PCG | last Pcog of SGOF | last Pcog of SGFN | `findMaxPcog` |

- Interpolation: an argument at or beyond the column's largest value takes that row, at or below its smallest
  that row (weight 1); otherwise OPM's interval bisection with `w1 = 1 − (x − x_i)/(x_{i+1} − x_i)`, evaluated as
  `y_i·w1 + y_{i+1}·(1 − w1)`. An argument equal to an interior table value lands on the interval below with
  weight 0, as in OPM. Each argument keeps OPM's order of arithmetic. Interpolated entries add `interpolation`
  (`argument`, `argument_column`, `weight1`), cite the bracketing rows and the rows of the #477 endpoints they
  use, and list those in `depends_on`.
- Units: Kr `dimensionless`, Pc the stored label (`bar`, `psi`).
- Phase activity (a res version stores no phase list) is inferred model-wide and recorded per entry as
  `phase_activity`: water if the model has SWOF/SWFN rows, gas if SGOF/SGFN rows, oil always. An inactive
  phase's connate or critical saturation is OPM's 0 inside dependent calculations (SGL in KRWR/KRORW of an
  oil–water model; SWL, also inside SOGCR, in KRGR of an oil–gas model); #477's own entries keep their states.
- States: `not_applicable / water_phase_inactive|gas_phase_inactive` for an inactive phase's own endpoint (OPM's
  placeholder 0 is not reported); `not_applicable / no_<phase>_table_for_satnum`; `not_evaluated /
  sof2_not_stored` where OPM reads SOF2 (family II: KRO unless water and gas are active, KRORW without gas, KRORG
  without water); `not_evaluated / <endpoint>_<reason>` when a #477 endpoint it uses is not evaluated or not
  applicable in an active phase; `not_evaluated / invalid_input`.
- Evidence only: no rule or comparison (for example KRO against Krog at Sg = 0).

`tests/test_rock_endpoints.py` (#479): `lookup`/`eval` (clamping at both ends, bisection weights, an interior hit);
both families' values against hand calculations; an argument beyond the table; oil–water and oil–gas models with
OPM's 0; the family II SOF2 cases; dependencies not evaluated; a SATNUM without a gas table in a gas model;
invalid Pc and FIELD units.

## ROCK pore-volume formula — M0A.4f (#481)

`rock_pore_volume` (`arsnt/validators/rock_pore_volume.py`) states the rule OPM Flow applies with ROCK, read from
source at pinned commits, so Studio never assumes one (for example `exp(cr·Δp)`):

- `formula`: if `cr > 0`, `x = cr·(p − p_ref)` and the reference porosity is multiplied by `1 + x + x²/2`
  (opm-simulators `blackoilintensivequantities.hh::updatePorosityImpl` @ `851b1548`), before any ROCKTAB/ROCKCOMP
  compaction multiplier; otherwise no term. `p` is the oil pressure if oil is active, else water, else gas.
  `p_ref` is ROCK item 1 unless ROCKOPTS item 2 is STORE, when it is the cell's initial equilibrated pressure
  (`FlowProblem.hpp::rockReferencePressure`). `not_exponential: true`.
- `records`: one per stored ROCK row, in key order: `region`, `source_row`, typed `p_ref` and `cr` cells with
  their stored units (`bar`/`psia`, `1/bar`/`1/psi`), and `state`: `applied / cr_positive`, `not_applied /
  cr_not_positive` (OPM's `cr > 0` condition: no term, multiplier 1), or `not_evaluated / invalid_input` with
  `invalid_cells`, using the dataset's own numeric checks (the schema's `p_ref > 0`, `cr ≥ 0`).
- Coefficients only: no pressure range and no sampled curve, which would be an invented choice; Studio evaluates
  the formula over the range it shows. `pore_volume_multiplier(p, p_ref, cr)` reproduces it in OPM's order of
  arithmetic for tests and checks; the dataset does not call it.
- `record_selection`: OPM's rule (opm-common keyword `ROCK` and `RockConfig.cpp` @ `c5d350e7`): ROCKOPTS item 3
  selects the region array, PVTNUM by default; without ROCKOPTS, ROCK has NTPVT records selected by PVTNUM;
  ROCKNUM only when ROCKOPTS names it with TABDIMS item 13 declared, or with ROCKCOMP and a ROCKNUM array.
  Until #487 `res_version_basis` was `not_determined`; it is now the stored selector (next section).
- Evidence only: no rule, outcome, range check or comparison.

`tests/test_rock_pore_volume.py` (#481): coefficients, rows and units in METRIC and FIELD; `cr > 0`, `cr = 0` and
invalid cells; the formula text and pinned sources; the multiplier by hand (`cr = 1e-4`, `Δp = ±100`: 1.01005,
0.99005) and against `exp`; the contract's key list, the new scope gaps, unchanged evidence and no new outcome.

## Stored ROCK record selector — M0A.4g (#487)

Since #485 each res version stores `rock_selector` (`PVTNUM`, the default, or `ROCKNUM`), and the deck builder
follows it. The dataset reads it in the same read snapshot as the rest and reports it:

- `revision.rock_selector`.
- `rock_pore_volume.record_selection`: `res_version_basis: stored_selector`, `stored_selector`, and per selector
  `arsnt_built_decks` (PVTNUM: no ROCKOPTS, the ROCK count must equal NTPVT, #482; ROCKNUM: the deck writes the
  ROCKNUM array, ROCKOPTS before ROCK and TABDIMS item 13, and refuses records not numbered 1..n or a ROCKNUM value
  without a record, #485) and `note` (PVTNUM: do not label ROCK records as ROCKNUM regions; ROCKNUM: record n is
  ROCKNUM region n). OPM's rule text, `default_selector` and `stored_region_key` are unchanged.
- `rocknum_rock_evidence.rock_selector`, with a note per selector; still `rule: null` and no outcome.
- The stored-source fingerprint covers `rock_selector`: two versions with the same tables but different selectors
  build different decks. This changes every fingerprint once, so the format is `arsnt.rock_qc_source.v2`;
  compare fingerprints only within one format.
- An unknown stored selector is refused (no partial dataset). Dataset schema 1 and contract 1 are unchanged.

`tests/test_rock_dataset_selector.py` (#487): both selectors reported with their texts; the narrowed scope gap;
the fingerprint format, its change with the selector alone and none on a rename; an unknown selector refused; no
new outcome and the contract's keys unchanged; `res qc-data` equal to the in-process reader.

## ROCK record selection QA/QC — M0A.4i (#490)

`rock_record_selection_qc` gathers what is known about how a deck selects ROCK records, and says what is not.
Evidence only: no rule, outcome or threshold; `outcomes`, `counts`, `rule_catalog`, the fingerprint (format v2) and
`engineering_eligibility` are exactly as without it, so review readiness and approval are unchanged.

- `stored_selector` and `provenance.basis`: `res_spec_rock_regions` (a built version's spec gives `rock_regions`,
  matching the stored column), `imported_deck_rockopts` (an imported version stored as ROCKNUM because its source
  deck's ROCKOPTS named it), `default_pvtnum` (no `rock_regions`, an imported deck without ROCKOPTS naming ROCKNUM,
  or a version from before #485) or `not_determined` (the spec is unreadable or disagrees with the column; the
  stored column stands), each with a reason.
- `coverage`, for the selected array against the ROCK records (`records`):
  - ROCKNUM mirrors the deck build's checks (#485, `deck/build.py` `cross_checks`) without adding any:
    `numbering` (`contiguous_from_1` or `gaps_or_repeats`), the ROCKNUM `array` (source, registry state), and
    `value_coverage` (`region_values`, `missing_records`, `records_not_referenced`, information only).
    `problems` lists `records_not_numbered_1_to_n`, `no_rocknum_array` and `rocknum_value_without_record` with
    the deck build's message. Values come from the constant or the verified array; an array not read or not
    verified gives `state: not_evaluated` with the array's reason; an imported version with no ROCKNUM
    property (imported before #493, which kept ROCKNUM as a pass-through REGIONS keyword, or a source deck without
    ROCKNUM) is `not_evaluated` too, not a missing array; since #493 a ROCKNUM-selector import stores its ROCKNUM;
    non-integer or non-positive values are left to
    the region rules (`invalid_region_values`).
  - PVTNUM: `not_determined`. The record count must equal the fluid's PVT region count (#482), and a res version
    holds neither PVTNUM (a geo property) nor NTPVT; the deck build checks it.
- `deck_behaviour`: `not_determined` for every version, with what is known: a pass-through ROCKOPTS takes
  precedence over the stored selector (`deck/render.py` `rock_selector`); ROCKCOMP/ROCKTAB decks keep pass-through
  behaviour and are not modelled; the deck build refuses the coverage problems for built models and reports them
  as `cross_check_warnings` for imported ones (`deck_build_checks.applies_to_this_version`).

`tests/test_rock_selection_qc.py` (#490): every provenance basis; ROCKNUM complete, a value without a record, a gap,
an unused record, a constant, no array, an array not read or mismatched, invalid values; PVTNUM not determined;
deck behaviour per origin; the rest of the dataset identical with and without the block; the contract key and
`res qc-data` equal to the in-process reader.

## Per-SATNUM table origin — M0A.4h (#489)

`rock_table_origin` gives one entry per SATNUM with stored saturation tables, in SATNUM order, read from the
stored spec (`spec_json.res_spec.scal`) in the same read snapshot, with the res build's own reading
(`res.corey.rock_types`, `is_tabulated`, `COREY_DEFAULTS`, now shared by `res.pipeline.scal_tables` and
`hm.params.corey_types`). Every built version, including versions built from review or history-match proposals,
stores the spec `build_res_model` built from, so origin and rows can't disagree.

- `origin`: `corey`, `measured_tables`, `imported_deck` (tables from the source deck; no fitting record),
  `not_recorded` (no stored spec or scal: demo and older versions; or this SATNUM isn't in it) or `invalid` (a
  stored spec, scal, rock type or SATNUM that can't be read, a SATNUM given twice, or a Corey parameter that isn't a
  finite number), each with a `reason`. An `invalid` entry affects only itself; the dataset is still returned.
- `corey`: the ten parameters in `COREY_DEFAULTS` order, each with `state` (`given` or `defaulted`), `value` and
  `default` as typed scalars.
- `name`, `source`: as stored (`given`) or `not_given`.
- `pc_not_given`: for measured tables, row references to the stored SWOF/SGOF rows whose spec row left Pc blank;
  the build stores 0 there, a stand-in, not a measurement. Matched by saturation; spec rows with no stored row are
  listed in `pc_not_given_unmatched`.
- Evidence only: no rule, outcome, threshold, Corey re-fit or regeneration check. The fingerprint stays format v2
  and excludes the spec, as before: the stored rows carry every number that reaches the deck.

`tests/test_rock_table_origin.py` (#489): Corey given and defaulted, one rock type as a dict, measured tables with
and without a source and their Pc not given, mixed rock types, every whole-version and per-SATNUM state, the rest of
the dataset and the fingerprint unchanged, two versions built through `build_res_model`, and the transport;
`tests/test_review_res_well.py` checks a version built from a proposal.

## Documentation impact

Developer Guide (data adapters and versioning; #471 region read and new fields), Engineering Methods and
References (rock source/evidence boundaries, Pc sign and unit labels; #471 end point definitions, notebook
constants as diagnostics, region populations) and Test Cases (verification record): planned. The master Google Docs are not
edited in this package. User Guide and Troubleshooting: not affected until a Studio view exists.
Command Reference: not affected; `res qc-data` (#475) is documented in `docs/studio-contract.md` and flagged
for owner review, the master is not edited. #477: Engineering Methods and References (endpoint definitions, OPM
source and TOLCRIT basis), Developer Guide (the new field) and Test Cases: planned. #479: Engineering Methods and
References (kr/Pc endpoint definitions, interpolation, phase basis), Developer Guide and Test Cases: planned.
#481: Engineering Methods and References (rock compressibility: OPM formula, reference pressure, record
selection), Developer Guide and Test Cases: planned. #487: Engineering Methods and References (record selection by
stored selector), Developer Guide (fingerprint v2, `revision.rock_selector`) and Test Cases: planned. #490: User
Guide (res QA/QC selection block), Engineering Methods and References (record selection), Developer Guide
(`rock_record_selection_qc`) and Test Cases: planned. #489: User Guide (res QA/QC: origin and Pc not given),
Engineering Methods and References (Corey parameters and defaults), Developer Guide (`rock_table_origin`) and Test
Cases: planned.
