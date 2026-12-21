# Rock (SCAL) QA/QC source dataset — M0A.4a (#469)

The first rock data adapter under #440 (component datasets) and #439 (rule mapping), and the rock counterpart of
the fluid source dataset ([fluid-qc-dataset.md](fluid-qc-dataset.md), #465). It projects what a res version
stores, with the existing deterministic saturation-function rules as explicit outcomes. It adds no engineering
predicate, threshold, tolerance or review decision, and it is not a public transport: there is no CLI command,
contract declaration or Studio consumer in this package.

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
| `region_sources` | SATNUM and ROCKNUM provenance (below) |
| `stored_source_fingerprint` | format `arsnt.rock_qc_source.v1`, `sha256` |
| `tables` | the six source populations in the order above, even when empty |
| `rule_catalog` | 62 rule identities/versions with family, legacy key/severity and definition |
| `outcomes` | one entry per evaluated scope, including N/A and not evaluated |
| `counts` | totals by result and by applicability; instances, not distinct rules |
| `scope_gaps` | what this dataset does not evaluate (below) |
| `engineering_eligibility` | always `not_evaluated` |

No overall severity, pass/fail or acceptance is computed. A rule fail is a predicate result, not a policy
decision, and the 62 rules are not a complete rock engineering catalog.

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
`values_read` is always false: the arrays are not read, and region coverage is not evaluated here.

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
`unit_system`, `geo_version_id`, `origin` as typed scalars; per region keyword `keyword`, `source`,
`const_value`, `file_id`, `registered_sha256`; and each table's rows in dataset order, every column as
`{kind, value}`. It excludes plotting numbers, model name, status, description, spec/assumption JSON, QC report
files, rules and outcomes. It is a scoped content fingerprint, not full model identity, artifact authenticity,
a persisted run, freshness proof or authorization. A data or region registration change changes it; a rename or
review status change does not.

## Scope gaps (reported in the envelope)

- `region_array_coverage_not_evaluated`: the legacy SATNUM coverage rules (a table for every SATNUM value; tables
  beyond them) need the region array values. No existing rule ties ROCK rows to ROCKNUM values; none is added.
- `notebook_scal_and_rock_diagnostics_not_mapped`: `res_qc_lib` mobile oil window (0.2), SGOF within 1 − Swc and
  the compressibility range keep their notebook behavior.
- `laboratory_scal_not_persisted`: no laboratory SCAL samples or measurements are stored, so no lab overlay or
  match statistics exist.
- `unsupported_keyword_families_not_stored`: SLGOF, SOF2, ROCKTAB, ENDSCALE, STONE1/2, EHYSTR/IMBNUM.
- `region_contact_aquifer_rules_not_mapped`: the remaining `validators.res` rules (regions, SWATINIT, contacts,
  aquifers) belong to initialization and reservoir QC.
- `transport_and_immutable_run_binding_not_implemented`, `engineering_policy_and_acceptance_not_evaluated`.

## Verification

`tests/test_rock_qc_dataset.py`: legacy parity on 34 valid and mutated fixtures, with and without ROCK (both
families, mixed, empty, single-row, regions without a SWOF table, tolerance boundary, negative Pc), comparing
fail outcomes with legacy findings by key, severity, SATNUM and count, and checking the legacy validator output
is unchanged; exact violation evidence; reference resolution; invalid values (text and BLOB Pc, Infinity and text
ROCK, text and noninteger region keys) with strict JSON; FIELD/METRIC labels; region registration without file
access; fingerprint recomputation and change scope; unknown version; caller transaction; concurrent WAL writer.
A source-level test is not field UAT or engineering validation.

## Documentation impact

Developer Guide (data adapters and versioning), Engineering Methods and References (rock source/evidence
boundaries, Pc sign and unit labels) and Test Cases (verification record): planned. The master Google Docs are not
edited in this package. User Guide and Troubleshooting: not affected until a transport and Studio view exist.
Command Reference: not affected (no command).
