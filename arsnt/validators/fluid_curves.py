"""PVT curve, branch and region mapping (#457), not an acceptance gate.

The legacy validator and structured projection share grouping/comparators.
Structured evidence additionally refuses ambiguous/invalid prerequisites and
vacuous monotonic comparisons. Legacy issue behavior is not changed.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from ..deck import units
from ._util import contiguous_regions, non_decreasing, non_increasing, strictly_increasing


def group_regions(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["pvtnum"]].append(row)
    return groups


def group_pvto(rows):
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[row["pvtnum"]][row["rs"]].append(row)
    return groups


def present_region_sets(tables):
    return {table: {row["pvtnum"] for row in rows} for table, rows in tables.items() if rows}


def monotonic_values(values, relation):
    """Reuse the exact legacy zero-tolerance comparators, including equality."""
    if relation == "strict_increasing":
        return strictly_increasing(values)
    if relation == "non_decreasing":
        return non_decreasing(values)
    if relation == "non_increasing":
        return non_increasing(values)
    if relation == "strict_decreasing":
        return strictly_increasing(list(reversed(values)))
    raise ValueError(f"unknown monotonic relation {relation!r}")


@dataclass(frozen=True)
class CurveRule:
    rule_id: str
    table: str
    legacy_key: str
    legacy_severity: str
    criterion: str
    axis: str | None = None
    column: str | None = None
    relation: str | None = None

    version = 1


def _rule(table, key, legacy, criterion, *, severity="error", axis=None, column=None, relation=None):
    return CurveRule(f"fluid.curve.{table}.{key}", table, legacy, severity, criterion, axis, column, relation)


SAT_COUNT = _rule("pvto", "saturated_count", "pvto_block", "exactly one saturated row")
SAT_FIRST = _rule("pvto", "saturated_lowest_pressure", "pvto_block", "saturated row at lowest pressure",
                  column="pressure")
UNDER_BO = _rule("pvto", "undersaturated_bo", "pvto_under_bo", "Bo nonincreasing above Pb",
                 axis="pressure", column="bo", relation="non_increasing")
UNDER_MU = _rule("pvto", "undersaturated_mu", "pvto_under_mu", "viscosity nondecreasing above Pb",
                 severity="warning", axis="pressure", column="mu_o", relation="non_decreasing")
SAT_P = _rule("pvto", "saturated_pressure", "pvto_sat_p", "saturated pressure strictly increasing with Rs",
              axis="rs", column="pressure", relation="strict_increasing")
SAT_BO = _rule("pvto", "saturated_bo", "pvto_sat_bo", "saturated Bo nondecreasing with Rs",
               axis="rs", column="bo", relation="non_decreasing")
TOP_ROWS = _rule("pvto", "highest_rs_rows", "pvto_undersat_top", "highest Rs block has at least two rows")
PVTO_RULES = (SAT_COUNT, SAT_FIRST, UNDER_BO, UNDER_MU, SAT_P, SAT_BO, TOP_ROWS)


def _simple_rules(table, fvf, mu):
    return (
        _rule(table, "minimum_rows", "table_size", "at least two rows"),
        _rule(table, "fvf_decreasing", "fvf_decreasing", "FVF strictly decreasing with pressure",
              axis="pressure", column=fvf, relation="strict_decreasing"),
        _rule(table, "viscosity_increasing", "visc_increasing", "viscosity nondecreasing with pressure",
              severity="warning", axis="pressure", column=mu, relation="non_decreasing"),
    )


SIMPLE_RULES = {"pvdo": _simple_rules("pvdo", "bo", "mu_o"), "pvdg": _simple_rules("pvdg", "bg", "mu_g")}
KEYS = {
    "pvto": ("version_id", "pvtnum", "rs", "pressure"),
    "pvdo": ("version_id", "pvtnum", "pressure"),
    "pvdg": ("version_id", "pvtnum", "pressure"),
    "pvtg": ("version_id", "pvtnum", "pressure", "rv"),
    "pvtw": ("version_id", "pvtnum"),
    "density": ("version_id", "pvtnum"),
}
REGION_UNION = CurveRule("fluid.region.contiguous", "all", "regions", "error", "present region union is 1..N")
REGION_RULES = {
    table: CurveRule(f"fluid.region.{table}.coverage", table, "regions", "error",
                     "present table covers the full present-region union") for table in KEYS
}
RULES = PVTO_RULES + tuple(r for rr in SIMPLE_RULES.values() for r in rr) + (REGION_UNION,) + tuple(REGION_RULES.values())


def _number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _region(value):
    return type(value) is int and value >= 1


def _tag(value):
    """Round-trip type-tagged SQLite scalar; never JSON nonfinite numbers."""
    if value is None:
        return "null:NULL"
    typ = type(value)
    if typ is int:
        return f"integer:{value}"
    if typ is float:
        return f"real:{value!r}"
    if typ is str:
        return f"text:{value}"
    if typ is bytes:
        return f"blob:{value.hex()}"
    if typ is bool:
        return f"boolean:{value}"
    raise ValueError("source key has unsupported scalar type")


@dataclass(frozen=True, order=True)
class RowRef:
    table: str
    key: tuple[tuple[str, str], ...]


def _ref(table, row):
    return RowRef(table, tuple((name, _tag(row[name])) for name in KEYS[table]))


@dataclass(frozen=True)
class CurvePoint:
    row: RowRef
    axis: int | float
    value: int | float


@dataclass(frozen=True)
class InvalidInput:
    row: RowRef
    column: str
    observed: str


@dataclass(frozen=True)
class CurveOutcome:
    rule: CurveRule
    version_id: int
    unit_system: str
    region: int | None
    branch_rs: int | float | None
    applicability: str
    result: str
    reason: str
    row_refs: tuple[RowRef, ...]
    reference_rows: tuple[RowRef, ...] = ()
    points: tuple[CurvePoint, ...] = ()
    violating_pairs: tuple[tuple[CurvePoint, CurvePoint], ...] = ()
    observed: int | float | tuple[int, ...] | None = None
    expected: int | float | tuple[int, ...] | None = None
    axis_unit: str | None = None
    value_unit: str | None = None
    invalid_inputs: tuple[InvalidInput, ...] = ()


_LABELS = {
    "pressure": ("bar", "psia"), "rs": ("sm3/sm3", "Mscf/stb"),
    "bo": ("rm3/sm3", "rb/stb"), "bg": ("rm3/sm3", "rb/Mscf"),
    "mu_o": ("cP", "cP"), "mu_g": ("cP", "cP"),
}


def _invalid(table, rows, predicates):
    return tuple(sorted(
        (InvalidInput(_ref(table, row), column, _tag(row[column]))
         for row in rows for column, predicate in predicates.items() if not predicate(row[column])),
        key=lambda item: (item.row, item.column),
    ))


def _flag(value):
    return type(value) is int and value in (0, 1)


class _Projection:
    def __init__(self, version_id, unit_system):
        self.vid, self.system = version_id, unit_system
        self.out = []

    def add(self, rule, refs, ok=None, reason=None, *, region=None, rs=None, observed=None, expected=None,
            points=(), pairs=(), reference=(), invalid=()):
        label = lambda column: _LABELS[column][units.SYSTEMS.index(self.system)] if column else None
        self.out.append(CurveOutcome(
            rule, self.vid, self.system, region, rs,
            "unknown" if ok is None else "applicable",
            "not_evaluated" if ok is None else "pass" if ok else "fail",
            reason or ("criterion_met" if ok else "criterion_failed"), tuple(refs),
            tuple(reference), tuple(points), tuple(pairs), observed, expected,
            label(rule.axis), label(rule.column), tuple(invalid),
        ))

    def skip(self, rules, refs, reason, *, region=None, rs=None, invalid=()):
        for rule in rules:
            self.add(rule, refs, reason=reason, region=region, rs=rs, invalid=invalid)

    def trend(self, rule, rows, *, region, rs=None):
        refs = tuple(_ref(rule.table, row) for row in rows)
        if len(rows) < 2:
            self.add(rule, refs, reason="insufficient_pairs", region=region, rs=rs)
            return
        invalid = _invalid(rule.table, rows, {rule.axis: _number, rule.column: _number})
        if invalid:
            self.add(rule, refs, reason="invalid_numeric_evidence", region=region, rs=rs, invalid=invalid)
            return
        points = tuple(CurvePoint(ref, row[rule.axis], row[rule.column]) for ref, row in zip(refs, rows))
        pairs = tuple((a, b) for a, b in zip(points, points[1:])
                      if not monotonic_values([a.value, b.value], rule.relation))
        self.add(rule, refs, not pairs, region=region, rs=rs, points=points, pairs=pairs)

    def pvto(self, rows):
        refs = tuple(sorted(_ref("pvto", row) for row in rows))
        if not rows:
            self.skip(PVTO_RULES, refs, "table_empty")
            return
        # If the grouping/ordering fields or saturation flag are not reliable,
        # no branch grouping can be certain. Leave region coverage separate.
        invalid = _invalid("pvto", rows, {"pvtnum": _region, "rs": _number,
                                         "pressure": _number, "is_saturated": _flag})
        if invalid:
            self.skip(PVTO_RULES, refs, "invalid_grouping_or_saturation_evidence", invalid=invalid)
            return
        for reg, branches in sorted(group_pvto(rows).items()):
            sat_line, top_valid = [], False
            ordered_rs = sorted(branches)
            region_rows = [r for rs in ordered_rs for r in sorted(branches[rs], key=lambda r: r["pressure"])]
            for rs in ordered_rs:
                block = sorted(branches[rs], key=lambda r: r["pressure"])
                br = tuple(_ref("pvto", row) for row in block)
                sats = [row for row in block if row["is_saturated"]]
                self.add(SAT_COUNT, br, len(sats) == 1, region=reg, rs=rs, observed=len(sats), expected=1)
                if len(sats) != 1:
                    self.skip((SAT_FIRST, UNDER_BO, UNDER_MU), br, "saturated_count_failed", region=reg, rs=rs)
                    continue
                # The original legacy check compares object identity of the
                # first row and the saturated row; do not sort/filter it away.
                first = block[0] is sats[0]
                self.add(SAT_FIRST, br, first, region=reg, rs=rs,
                         observed=sats[0]["pressure"], expected=block[0]["pressure"])
                if not first:
                    self.skip((UNDER_BO, UNDER_MU), br, "saturated_position_failed", region=reg, rs=rs)
                    continue
                sat_line.append(sats[0])
                self.trend(UNDER_BO, block, region=reg, rs=rs)
                self.trend(UNDER_MU, block, region=reg, rs=rs)
                if rs == ordered_rs[-1]:
                    top_valid = True
            region_refs = tuple(_ref("pvto", row) for row in region_rows)
            if len(sat_line) != len(ordered_rs):
                self.skip((SAT_P, SAT_BO), region_refs, "incomplete_saturated_line", region=reg)
            else:
                self.trend(SAT_P, sat_line, region=reg)
                self.trend(SAT_BO, sat_line, region=reg)
            top_rs = ordered_rs[-1]
            top = sorted(branches[top_rs], key=lambda r: r["pressure"])
            top_refs = tuple(_ref("pvto", row) for row in top)
            if top_valid:
                self.add(TOP_ROWS, top_refs, len(top) >= 2, region=reg, rs=top_rs, observed=len(top), expected=2)
            else:
                self.add(TOP_ROWS, top_refs, reason="invalid_highest_rs_branch", region=reg, rs=top_rs)

    def simple(self, table, rows):
        rules = SIMPLE_RULES[table]
        refs = tuple(sorted(_ref(table, row) for row in rows))
        if not rows:
            self.skip(rules, refs, "table_empty")
            return
        invalid = _invalid(table, rows, {"pvtnum": _region, "pressure": _number})
        if invalid:
            self.skip(rules, refs, "invalid_grouping_or_pressure_evidence", invalid=invalid)
            return
        for reg, group in sorted(group_regions(rows).items()):
            ordered = sorted(group, key=lambda row: row["pressure"])
            self.add(rules[0], (_ref(table, row) for row in ordered), len(ordered) >= 2,
                     region=reg, observed=len(ordered), expected=2)
            for rule in rules[1:]:
                self.trend(rule, ordered, region=reg)

    def regions(self, tables):
        all_refs = tuple(sorted(_ref(t, r) for t, rows in tables.items() for r in rows))
        if not all_refs:
            self.skip((REGION_UNION, *REGION_RULES.values()), (), "all_tables_empty")
            return
        invalid = tuple(item for table in KEYS for item in _invalid(table, tables[table], {"pvtnum": _region}))
        if invalid:
            self.add(REGION_UNION, all_refs, reason="invalid_region_evidence", invalid=invalid)
            for table, rule in REGION_RULES.items():
                refs = tuple(sorted(_ref(table, r) for r in tables[table]))
                self.add(rule, refs, reason="invalid_region_union" if refs else "table_empty",
                         reference=all_refs if refs else (), invalid=invalid if refs else ())
            return
        sets = present_region_sets(tables)
        union = set().union(*sets.values())
        regions = tuple(sorted(union))
        self.add(REGION_UNION, all_refs, contiguous_regions(union), observed=regions,
                 expected=tuple(range(1, len(union) + 1)))
        for table, rule in REGION_RULES.items():
            refs = tuple(sorted(_ref(table, r) for r in tables[table]))
            if not refs:
                self.add(rule, refs, reason="table_empty")
            else:
                self.add(rule, refs, sets[table] == union, observed=tuple(sorted(sets[table])),
                         expected=regions, reference=all_refs)


def evaluate_curves(version_id: int, unit_system: str, tables: dict) -> tuple[CurveOutcome, ...]:
    """Explicit outcomes for stored rows, not phase applicability or eligibility.

    Group by region and (PVTO) Rs; compare adjacent ordered rows only. Empty
    tables and insufficient comparator populations are visibly not evaluated.
    Never infer a pass from omitted evidence. Full version/evidence identity
    and a complete engineering catalog are required separately.
    """
    if type(version_id) is not int or unit_system not in units.SYSTEMS:
        raise ValueError("curve evaluation requires a fluid version ID and known stored units")
    if set(tables) != set(KEYS):
        raise ValueError("curve evaluation requires the six explicit table populations")
    for table, rows in tables.items():
        if not isinstance(rows, (list, tuple)):
            raise ValueError(f"{table} population must contain explicit source rows")
        seen = set()
        seen_values = set()
        for row in rows:
            if type(row["version_id"]) is not int or row["version_id"] != version_id:
                raise ValueError(f"{table} row belongs to another version")
            ref = _ref(table, row)
            key_values = tuple(row[name] for name in KEYS[table])
            if ref in seen or key_values in seen_values:
                raise ValueError(f"{table} duplicate composite row key")
            seen.add(ref)
            seen_values.add(key_values)
            # A missing field is not an unavailable observation; it is malformed
            # source input. Check it even if a prerequisite would skip its rule.
            for column in (("bo", "mu_o", "is_saturated") if table == "pvto" else
                           ("bo", "mu_o") if table == "pvdo" else
                           ("bg", "mu_g") if table == "pvdg" else ()):
                row[column]
    p = _Projection(version_id, unit_system)
    p.pvto(tables["pvto"])
    for table in SIMPLE_RULES:
        p.simple(table, tables[table])
    p.regions(tables)
    return tuple(p.out)


def read_curves(con, version_id: int) -> tuple[CurveOutcome, ...]:
    """Read one consistent SQLite snapshot; leave caller transactions alone."""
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
                  for table in KEYS}
        result = evaluate_curves(header["id"], header["unit_system"], tables)
        if own:
            con.execute("COMMIT")
        return result
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise
