# Direct fluid import: bounded INCLUDE source observation

## Scope and placement

The direct OPM deck import workflow (`arsnt.deck.import_pipeline.import_to_drafts`, origin
`imported`) observes the original deck and supported literal INCLUDEs before and after
`import_deck` extraction, including any extraction-time parser re-reads. The exact
`arsnt.import_source_observation.v1` observation is placed in the fluid draft's existing
`spec_json.import_source_observation` before automatic draft QC; the import coverage HTML
and result carry a compact diagnostic state. The component-dependency manifest (#640)
already binds the bytes of the stored specification. No new approval prompt, migration,
rule/profile change, acceptance eligibility or receipt format is introduced.

The historical #635 registered-file check remains path/registry-byte-only; the new
`read_fluid_import_observation` is an internal read-only comparison via the exact revision's
registered root deck. It checks that the recorded root digest agrees with the registered
root and compares a fresh scoped observation, with no automatic registration, repair or
reconstruction of historical observations. It retains the caller's transaction, if any.
It is not yet part of receipt currentness or engineering acceptance enforcement. A historical
record cannot be retroactively fixed by observing today's files.

## Observation boundary

The scanner hashes each distinct normalized relative file once per observation and records
lexical INCLUDE occurrences (parent identity, line, target identity) even when repeated.
The root's directory resolves nested relative INCLUDE names, not the containing include's
directory (consistent with the existing supplemental scanner in `deck/init_view.py`).
Quoted literal paths (including spaces/slashes) and simple unquoted names are supported;
`--` comments outside quotes are ignored. It captures bytes and directives in the same
stable file read, checks ordinary file inode metadata across the read, and avoids FIFOs
and symlinked sources. Evidence contains opaque SHA-256 path/byte identities, lengths and
fixed reason codes, not filesystem path strings or exception text. Opaque path hashes are
identities, not encryption; the observation is not an authenticated attestation.

For this version, absolute paths, external traversal, PATHS aliases and other substitutions,
unquoted directory names with slash delimiters, non-ASCII literal names, unterminated or
ambiguous directives, SKIP directives, text after END, binary/external readers (IMPORT,
GDFILE, RESTART), symlinks, cycles, missing/non-regular/unreadable/unstable input and scanner
limits are explicit incomplete observations, not silently accepted closure. Limits are
512 distinct files, 4096 recorded include edges, depth 64, 512 MiB read per observation and
1 MiB line length. They are diagnostic coverage limits, never parser limits or engineering
tolerances. The lexical scan may conservatively flag some valid OPM decks; OPM retains its
existing import permissions/errors, and a diagnostic failure does not fail an otherwise
successful import.

A matched pair of completed observations means only that these scoped observations agreed
around extraction. It does **not** prove which bytes OPM actually read, an atomic filesystem
snapshot, full parser-equivalent INCLUDE closure, complete case dependency closure, solver
validation, PVT derivation or engineering acceptance. A transient mutation/reversion between
reads, or mutable filesystem path races, can evade bracket detection. Capturing exact
parser-consumed bytes safely would require parser integration or immutable staging; this
package does neither. The existing initialization/Flow scanner and gate are unmodified.

## Results and follow-up

- `observed_consistent`: completed scoped before/after observations match.
- `not_evaluated`: changed or incomplete bracket, unsupported scope or capture failure.
  Reason codes and both observations are preserved when available.
- Current comparison: `matches_observation`, `differs_from_observation` or `not_evaluated`.
  Incomplete current observation (for example a deleted or symlink-replaced include) is
  not a successful comparison. Missing/corrupt/historical bracket is unavailable.
- The study data-from-deck, package extraction, copied and rebuilt-model routes (origin
  `built`) are not upgraded by this direct-import package; no new provenance is claimed for
  them. Future work: extend observations to those workflows, prove importer/parser
  equivalence, bind current scoped comparison into a versioned receipt without breaking
  historical receipts, and resolve the remaining policy/authority and case gates.

Tests: bounded lexical observation (including nested references, comments and repeat edges),
mutation, missing/symlink-replaced inputs, cycles/unsupported directives, diagnostics failure,
limits, historical/corrupt evidence, read-only revision lookup and direct OPM import draft
integration. Field accuracy is not asserted. Shared guide revisions remain pending verified
access and human review (Developer Guide, Engineering Methods and References, Test Cases,
Troubleshooting, User Guide); Command Reference unchanged.
