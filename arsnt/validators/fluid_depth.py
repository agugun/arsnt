"""Legacy RSVD/PBVD depth-profile rule evidence (#459).

These three fluid property checks use the existing *global* PVTO maxima.
They do not establish local saturation, PVTNUM/EQLNUM compatibility,
initialization acceptance, or full fluid model eligibility.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from ..deck import units
from .fluid_numeric import RULES as NUMERIC_RULES, StoredValue, stored_row_key, stored_value


LEGACY_RELATIVE_TOLERANCE = 1e-9


def overlapping_eqlnums(rsvd, pbvd):
    return {r["eqlnum"] for r in rsvd} & {r["eqlnum"] for r in pbvd}


def max_saturated_rs(pvto):
    return max(r["rs"] for r in pvto if r["is_saturated"])


def max_pvto_pressure(pvto):
    return max(r["pressure"] for r in pvto)


def profile_limit(reference):
    return reference * (1 + LEGACY_RELATIVE_TOLERANCE)


def exceeds_profile_limit(value, reference):
    return value > profile_limit(reference)


@dataclass(frozen=True)
class DepthRule:
    rule_id: str
    table: str
    legacy_key: str
    legacy_severity: str
    criterion: str
    column: str | None = None
    reference_column: str | None = None

    version = 1


EXCLUSIVE = DepthRule("fluid.depth.rsvd_pbvd_exclusive", "rsvd_pbvd", "rsvd_pbvd", "error",
                      "RSVD and PBVD must not coexist within one EQLNUM")
RSVD_RANGE = DepthRule("fluid.depth.rsvd_range", "rsvd", "rsvd_range", "warning",
                       "Rs <= global maximum saturated PVTO Rs * (1 + 1e-9)", "rs", "rs")
PBVD_RANGE = DepthRule("fluid.depth.pbvd_range", "pbvd", "pbvd_range", "error",
                       "Pb <= global maximum PVTO pressure * (1 + 1e-9)", "pb", "pressure")
RULES = (EXCLUSIVE, RSVD_RANGE, PBVD_RANGE)
TABLES = ("pvto", "rsvd", "pbvd")
_NUMERIC = {(r.table, r.column): r for r in NUMERIC_RULES}


@dataclass(frozen=True, order=True)
class RowRef:
    table: str
    key: tuple[tuple[str, StoredValue], ...]


def _ref(table, row):
    return RowRef(table, stored_row_key(table, row))


@dataclass(frozen=True)
class InvalidInput:
    row: RowRef
    column: str
    observed: StoredValue
    reason: str


@dataclass(frozen=True)
class DepthPoint:
    row: RowRef
    depth: int | float
    value: int | float
    exceeds_limit: bool


@dataclass(frozen=True)
class DepthOutcome:
    rule: DepthRule
    version_id: int
    unit_system: str
    eqlnum: int | None
    applicability: str
    result: str
    reason: str
    row_refs: tuple[RowRef, ...]
    relevant_refs: tuple[RowRef, ...] = ()
    invalid_inputs: tuple[InvalidInput, ...] = ()
    overlap_eqlnums: tuple[int, ...] = ()
    rsvd_eqlnums: tuple[int, ...] = ()
    pbvd_eqlnums: tuple[int, ...] = ()
    points: tuple[DepthPoint, ...] = ()
    violating_points: tuple[DepthPoint, ...] = ()
    reference_rows: tuple[RowRef, ...] = ()
    reference_population_count: int = 0
    reference_max: int | float | None = None
    comparison_limit: float | None = None
    relative_tolerance: float | None = None
    depth_unit: str | None = None
    value_unit: str | None = None


def _invalid_numeric(table, rows, columns):
    invalid = []
    for row in rows:
        for column in columns:
            reason = _NUMERIC[table, column].failure(row[column])
            if reason is not None:
                invalid.append(InvalidInput(_ref(table, row), column, stored_value(row[column]), reason))
    return tuple(sorted(invalid, key=lambda x: (x.row, x.column)))


def _invalid_region(table, rows, column):
    return tuple(sorted(
        (InvalidInput(_ref(table, row), column, stored_value(row[column]), "invalid_region")
         for row in rows if type(row[column]) is not int or row[column] < 1),
        key=lambda x: x.row,
    ))


def _invalid_flag(rows):
    return tuple(sorted(
        (InvalidInput(_ref("pvto", row), "is_saturated", stored_value(row["is_saturated"]), "invalid_flag")
         for row in rows if type(row["is_saturated"]) is not int or row["is_saturated"] not in (0, 1)),
        key=lambda x: x.row,
    ))


def _refs(table, rows):
    return tuple(sorted(_ref(table, row) for row in rows))


@dataclass(frozen=True)
class _Reference:
    reason: str | None = None
    rows: tuple[RowRef, ...] = ()
    count: int = 0
    maximum: int | float | None = None
    limit: float | None = None
    invalid: tuple[InvalidInput, ...] = ()


def _reference(rule, pvto):
    if not pvto:
        return _Reference(reason="pvto_empty")
    # PVTNUM identifies the source rows, not the EQLNUM to PVTNUM mapping.
    # The existing criterion uses global maxima over stored rows.
    invalid = _invalid_region("pvto", pvto, "pvtnum")
    if rule == RSVD_RANGE:
        invalid += _invalid_flag(pvto)
        if invalid:
            return _Reference(reason="invalid_reference_grouping_or_flag", invalid=invalid)
        population = [r for r in pvto if r["is_saturated"]]
        if not population:
            return _Reference(reason="no_saturated_pvto_rows")
    else:
        if invalid:
            return _Reference(reason="invalid_reference_grouping_or_flag", invalid=invalid)
        population = pvto
    col = rule.reference_column
    invalid = _invalid_numeric("pvto", population, (col,))
    if invalid:
        return _Reference(reason="invalid_reference_numeric_evidence", count=len(population), invalid=invalid)
    maximum = max_saturated_rs(pvto) if rule == RSVD_RANGE else max_pvto_pressure(pvto)
    limiting_rows = _refs("pvto", [row for row in population if row[col] == maximum])
    limit = profile_limit(maximum)
    if not math.isfinite(limit):
        return _Reference("nonfinite_comparison_limit", limiting_rows, len(population), maximum)
    return _Reference(rows=limiting_rows, count=len(population), maximum=maximum, limit=limit)


def _exclusive(version_id, system, rsvd, pbvd):
    refs = _refs("rsvd", rsvd) + _refs("pbvd", pbvd)
    invalid = _invalid_region("rsvd", rsvd, "eqlnum") + _invalid_region("pbvd", pbvd, "eqlnum")
    if invalid or not refs:
        return DepthOutcome(EXCLUSIVE, version_id, system, None, "unknown", "not_evaluated",
                            "invalid_eqlnum_evidence" if invalid else "both_profiles_empty", refs,
                            invalid_inputs=invalid)
    overlap = overlapping_eqlnums(rsvd, pbvd)
    offending = _refs("rsvd", [r for r in rsvd if r["eqlnum"] in overlap])
    offending += _refs("pbvd", [r for r in pbvd if r["eqlnum"] in overlap])
    return DepthOutcome(
        EXCLUSIVE, version_id, system, None, "applicable", "fail" if overlap else "pass",
        "overlapping_eqlnums" if overlap else "disjoint_eqlnums", refs, relevant_refs=offending,
        overlap_eqlnums=tuple(sorted(overlap)),
        rsvd_eqlnums=tuple(sorted({r["eqlnum"] for r in rsvd})),
        pbvd_eqlnums=tuple(sorted({r["eqlnum"] for r in pbvd})),
    )


def _range_outcomes(rule, version_id, system, profile, pvto):
    table = rule.table
    kw = {"relative_tolerance": LEGACY_RELATIVE_TOLERANCE,
          "depth_unit": _NUMERIC[table, "depth"].unit(system),
          "value_unit": _NUMERIC[table, rule.column].unit(system)}
    if not profile:
        yield DepthOutcome(rule, version_id, system, None, "unknown", "not_evaluated", "profile_empty", (), **kw)
        return
    invalid_regions = _invalid_region(table, profile, "eqlnum")
    if invalid_regions:
        yield DepthOutcome(rule, version_id, system, None, "unknown", "not_evaluated", "invalid_eqlnum_evidence",
                           _refs(table, profile), invalid_inputs=invalid_regions, **kw)
        return
    reference = _reference(rule, pvto)
    kw.update(reference_rows=reference.rows, reference_population_count=reference.count,
              reference_max=reference.maximum, comparison_limit=reference.limit)
    groups = defaultdict(list)
    for row in profile:
        groups[row["eqlnum"]].append(row)
    for eqlnum, group in sorted(groups.items()):
        invalid = _invalid_numeric(table, group, ("depth", rule.column))
        refs = _refs(table, group)
        if reference.reason or invalid:
            yield DepthOutcome(
                rule, version_id, system, eqlnum, "unknown", "not_evaluated",
                reference.reason or "invalid_profile_numeric_evidence", refs,
                invalid_inputs=reference.invalid + invalid, **kw,
            )
            continue
        points = tuple(
            DepthPoint(_ref(table, row), row["depth"], row[rule.column],
                       exceeds_profile_limit(row[rule.column], reference.maximum))
            for row in sorted(group, key=lambda row: row["depth"])
        )
        violations = tuple(point for point in points if point.exceeds_limit)
        yield DepthOutcome(
            rule, version_id, system, eqlnum, "applicable", "fail" if violations else "pass",
            "above_existing_limit" if violations else "within_existing_limit",
            tuple(point.row for point in points), relevant_refs=tuple(p.row for p in violations),
            points=points, violating_points=violations, **kw,
        )


def evaluate_depth_profiles(version_id: int, unit_system: str, tables: dict) -> tuple[DepthOutcome, ...]:
    """Explicit outcomes over one revision's three source populations.

    Empty profiles are not N/A or pass. A valid PBVD reference uses all PVTO
    pressures; it does not depend on the existence of saturated rows. The
    RSVD reference uses saturated rows only and is unavailable without them.
    Neither outcome implies a complete or accepted initialization.
    """
    if type(version_id) is not int or unit_system not in units.SYSTEMS:
        raise ValueError("depth evaluation requires a fluid version ID and known stored units")
    if set(tables) != set(TABLES):
        raise ValueError("depth evaluation requires three explicit table populations")
    for table, rows in tables.items():
        if not isinstance(rows, (tuple, list)):
            raise ValueError(f"{table} population must contain explicit source rows")
        seen, values = set(), set()
        for row in rows:
            if type(row["version_id"]) is not int or row["version_id"] != version_id:
                raise ValueError(f"{table} row belongs to another version")
            key = stored_row_key(table, row)
            raw = tuple(row[col] for col, _ in key)
            if key in seen or raw in values:
                raise ValueError(f"{table} duplicate composite row key")
            seen.add(key)
            values.add(raw)
            # Require full relevant source fields even if a later prerequisite
            # is unavailable. A missing column is not a NULL observation.
            for col in (("is_saturated",) if table == "pvto" else ("rs",) if table == "rsvd" else ("pb",)):
                row[col]
    pvto, rsvd, pbvd = (tables[t] for t in TABLES)
    return (_exclusive(version_id, unit_system, rsvd, pbvd),
            *_range_outcomes(RSVD_RANGE, version_id, unit_system, rsvd, pvto),
            *_range_outcomes(PBVD_RANGE, version_id, unit_system, pbvd, pvto))


def read_depth_profiles(con, version_id: int) -> tuple[DepthOutcome, ...]:
    """Read a coherent stored fluid snapshot without writing or owning caller transactions."""
    if type(version_id) is not int:
        raise ValueError("fluid version ID must be an integer")
    own = not con.in_transaction
    if own:
        con.execute("BEGIN")
    try:
        header = con.execute("SELECT id, unit_system FROM fluid_model_versions WHERE id = ?", (version_id,)).fetchone()
        if header is None:
            raise LookupError(f"fluid version {version_id} not found")
        tables = {table: con.execute(f"SELECT * FROM {table} WHERE version_id = ?", (version_id,)).fetchall()
                  for table in TABLES}
        result = evaluate_depth_profiles(header["id"], header["unit_system"], tables)
        if own:
            con.execute("COMMIT")
        return result
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise
