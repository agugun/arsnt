"""Read-only fluid numerical validity mapping (#455), not a production gate.

Every REAL column of the eight stored fluid tables has one field-level rule.
The existing schema supplies any sign bound; the engineering policy requires
finite numeric evidence. Neither a partial set of valid values nor a complete
set of these outcomes proves full fluid-model eligibility.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from ..deck import units


@dataclass(frozen=True)
class NumericRule:
    table: str
    column: str
    bound: str  # positive | nonnegative | finite_only

    @property
    def rule_id(self) -> str:
        return f"fluid.numeric.{self.table}.{self.column}"

    @property
    def criterion(self) -> str:
        return {
            "positive": "finite numeric value > 0",
            "nonnegative": "finite numeric value >= 0",
            "finite_only": "finite numeric value",
        }[self.bound]

    version = 1

    def failure(self, value) -> str | None:
        return _failure(value, self.bound)

    def unit(self, system: str) -> str:
        if system not in units.SYSTEMS:
            raise ValueError(f"unknown stored unit system {system!r}")
        quantity = units.COLUMNS.get(self.table, {}).get(self.column)
        if quantity is None:
            # These unchanged columns use identical physical units under the
            # existing deck conversion: Bo/Bw (volume ratio), viscosity (cP).
            quantity = {"bo": "fvf", "bw": "fvf", "mu_o": "viscosity",
                        "mu_g": "viscosity", "mu_w": "viscosity"}[self.column]
        return _UNIT_LABELS[quantity][units.SYSTEMS.index(system)]


# Source: core/schema.sql (also schema_base.sql), REAL NOT NULL declarations.
# No sign constraint exists for depth or viscosibility: do not invent one.
# Existing plausibility warnings and region/flag/branch rules are separate.
_FIELDS = {
    "pvto": (("rs", "nonnegative"), ("pressure", "positive"), ("bo", "positive"), ("mu_o", "positive")),
    "pvdo": (("pressure", "positive"), ("bo", "positive"), ("mu_o", "positive")),
    "pvdg": (("pressure", "positive"), ("bg", "positive"), ("mu_g", "positive")),
    "pvtg": (("pressure", "positive"), ("rv", "nonnegative"), ("bg", "positive"), ("mu_g", "positive")),
    "pvtw": (("p_ref", "positive"), ("bw", "positive"), ("cw", "nonnegative"),
             ("mu_w", "positive"), ("viscosibility", "finite_only")),
    "density": (("oil", "positive"), ("water", "positive"), ("gas", "positive")),
    "rsvd": (("depth", "finite_only"), ("rs", "nonnegative")),
    "pbvd": (("depth", "finite_only"), ("pb", "positive")),
}
_KEYS = {
    "pvto": ("version_id", "pvtnum", "rs", "pressure"),
    "pvdo": ("version_id", "pvtnum", "pressure"),
    "pvdg": ("version_id", "pvtnum", "pressure"),
    "pvtg": ("version_id", "pvtnum", "pressure", "rv"),
    "pvtw": ("version_id", "pvtnum"),
    "density": ("version_id", "pvtnum"),
    "rsvd": ("version_id", "eqlnum", "depth"),
    "pbvd": ("version_id", "eqlnum", "depth"),
}
# Label the stored deck units, not a conversion or new reference-condition
# convention. The ordering follows METRIC, FIELD (deck.units.SYSTEMS).
_UNIT_LABELS = {
    "pressure": ("bar", "psia"),
    "compressibility": ("1/bar", "1/psi"),
    "depth": ("m", "ft"),
    "rs": ("sm3/sm3", "Mscf/stb"),
    "rv": ("sm3/sm3", "stb/Mscf"),
    "bg": ("rm3/sm3", "rb/Mscf"),
    "density": ("kg/m3", "lb/ft3"),
    "fvf": ("rm3/sm3", "rb/stb"),
    "viscosity": ("cP", "cP"),
}
RULES = tuple(NumericRule(table, column, bound)
              for table, fields in _FIELDS.items() for column, bound in fields)


@dataclass(frozen=True, order=True)
class StoredValue:
    """Exact type-tagged SQLite scalar for a source anchor or invalid value.

    Numeric strings use round-trip repr. Even nonfinite values are strings,
    never invalid JSON numeric literals. No invented replacement number.
    """
    kind: str
    value: str


def stored_value(value) -> StoredValue:
    if value is None:
        return StoredValue("null", "NULL")
    if type(value) is int:
        return StoredValue("integer", str(value))
    if type(value) is float:
        return StoredValue("real", repr(value))
    if type(value) is str:
        return StoredValue("text", value)
    if type(value) is bytes:
        return StoredValue("blob", value.hex())
    if type(value) is bool:  # not a numeric value in this evaluator
        return StoredValue("boolean", str(value))
    raise ValueError("source contains a value outside supported SQLite scalar types")


def source_key_columns(table: str) -> tuple[str, ...]:
    """Ordered composite key columns of a mapped fluid source table."""
    return _KEYS[table]


def stored_row_key(table: str, row) -> tuple[tuple[str, StoredValue], ...]:
    """Type-tagged full SQLite composite key shared by source projections."""
    return tuple((column, stored_value(row[column])) for column in source_key_columns(table))


@dataclass(frozen=True)
class CellIssue:
    row_key: tuple[tuple[str, StoredValue], ...]
    observed: StoredValue
    reason: str  # missing | nonnumeric | nonfinite | bound_violation


@dataclass(frozen=True)
class NumericOutcome:
    rule: NumericRule
    version_id: int
    unit_system: str
    unit: str
    applicability: str
    result: str
    reason: str
    row_count: int
    valid_count: int
    finite_count: int
    missing_count: int
    nonnumeric_count: int
    nonfinite_count: int
    bound_violation_count: int
    finite_min: int | float | None
    finite_max: int | float | None
    issues: tuple[CellIssue, ...]


def _failure(value, bound: str) -> str | None:
    if value is None:
        return "missing"
    if type(value) not in (int, float):
        return "nonnumeric"
    if type(value) is float and not math.isfinite(value):
        return "nonfinite"
    if (bound == "positive" and value <= 0) or (bound == "nonnegative" and value < 0):
        return "bound_violation"
    return None


def evaluate_numeric(version_id: int, unit_system: str, tables: dict) -> tuple[NumericOutcome, ...]:
    """Inspect actual stored rows, without inferring phase N/A from an empty table.

    All eight table populations and full composite row keys must be supplied;
    absent/malformed source records are errors. Empty tables explicitly have
    unknown applicability and are not evaluated here. Presence is a different
    rule. Every stored value is checked even in an alternate/inactive table.
    Finite extrema include finite bound violations, not nonnumeric/nonfinite
    values. Exact source digest, authorization and persistence are outside this
    mapping. This is not a complete rule catalog.
    """
    if type(version_id) is not int or unit_system not in units.SYSTEMS:
        raise ValueError("numeric evaluation requires a fluid version ID and known stored units")
    if set(tables) != set(_FIELDS):
        raise ValueError("numeric evaluation requires all eight table populations")
    outcomes = []
    for table, fields in _FIELDS.items():
        rows = tables[table]
        if not isinstance(rows, (tuple, list)):
            raise ValueError(f"{table} population must contain explicit source rows")
        keyed = []
        seen = set()
        for row in rows:
            if type(row["version_id"]) is not int or row["version_id"] != version_id:
                raise ValueError(f"{table} row belongs to another version")
            key = stored_row_key(table, row)
            if key in seen:
                raise ValueError(f"{table} duplicate composite row key")
            seen.add(key)
            keyed.append((key, row))
        keyed.sort(key=lambda item: item[0])
        for column, bound in fields:
            rule = NumericRule(table, column, bound)
            invalid = []
            finite = []
            counts = Counter()
            for key, row in keyed:
                value = row[column]  # missing column is a source error, not a NULL
                reason = rule.failure(value)
                if reason is not None:
                    counts[reason] += 1
                    invalid.append(CellIssue(key, stored_value(value), reason))
                if reason is None or reason == "bound_violation":
                    finite.append(value)
            n = len(keyed)
            outcomes.append(NumericOutcome(
                rule=rule, version_id=version_id, unit_system=unit_system, unit=rule.unit(unit_system),
                applicability="applicable" if n else "unknown",
                result=("fail" if invalid else "pass") if n else "not_evaluated",
                reason=("invalid_cells" if invalid else "all_values_valid") if n else "table_empty",
                row_count=n, valid_count=n - len(invalid), finite_count=len(finite),
                missing_count=counts["missing"], nonnumeric_count=counts["nonnumeric"],
                nonfinite_count=counts["nonfinite"], bound_violation_count=counts["bound_violation"],
                finite_min=min(finite) if finite else None, finite_max=max(finite) if finite else None,
                issues=tuple(sorted(invalid, key=lambda issue: issue.row_key)),
            ))
    return tuple(outcomes)


def read_numeric(con, version_id: int) -> tuple[NumericOutcome, ...]:
    """Read the exact stored version's header and eight tables in one snapshot.

    Open a deferred read transaction if the caller has none; never commit or
    roll back the caller's transaction. The Core connection must be serialized
    by its owner. Missing version or failed reads raise, rather than returning
    plausible-looking empty or partial results. No database writes/migrations.
    """
    if type(version_id) is not int:
        raise ValueError("fluid version ID must be an integer")
    own = not con.in_transaction
    if own:
        con.execute("BEGIN")
    try:
        header = con.execute(
            "SELECT id, unit_system FROM fluid_model_versions WHERE id = ?", (version_id,),
        ).fetchone()
        if header is None:
            raise LookupError(f"fluid version {version_id} not found")
        # Identifiers come from the fixed internal mapping alone.
        tables = {table: con.execute(
            f"SELECT * FROM {table} WHERE version_id = ?", (version_id,),
        ).fetchall() for table in _FIELDS}
        result = evaluate_numeric(header["id"], header["unit_system"], tables)
        if own:
            con.execute("COMMIT")
        return result
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise
