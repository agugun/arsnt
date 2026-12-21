"""Existing PVTW/DENSITY plausibility warnings as read-only source evidence (#461).

The ranges are indicative legacy screening ranges, not universal physical
limits or acceptance policy. Evaluate in the stored deck unit system.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..deck import units
from .fluid_numeric import RULES as NUMERIC_RULES, StoredValue, stored_row_key, stored_value

BW_RANGE = (0.9, 1.2)
MU_W_RANGE = (0.1, 2.0)
# Keep the original rounded FIELD limits, not converted METRIC endpoints.
DENSITY_RANGE = {
    "METRIC": {"oil": (600, 1100), "water": (950, 1250), "gas": (0.5, 5.0)},
    "FIELD": {"oil": (37, 69), "water": (59, 78), "gas": (0.03, 0.31)},
}


def outside_range(value, bounds):
    """Exactly the legacy inclusive comparison (including malformed input behavior)."""
    lo, hi = bounds
    return not lo <= value <= hi


@dataclass(frozen=True)
class PlausibilityRule:
    table: str
    column: str
    legacy_key: str

    version: int = 1
    legacy_severity: str = "warning"

    @property
    def rule_id(self):
        return f"fluid.plausibility.{self.table}.{self.column}"

    def bounds(self, system):
        if system not in units.SYSTEMS:
            raise ValueError(f"unknown stored unit system {system!r}")
        if self.table == "density":
            return DENSITY_RANGE[system][self.column]
        return {"bw": BW_RANGE, "mu_w": MU_W_RANGE}[self.column]


RULES = (
    PlausibilityRule("pvtw", "bw", "pvtw_bw"),
    PlausibilityRule("pvtw", "mu_w", "pvtw_mu"),
    *(PlausibilityRule("density", ph, "density_range") for ph in ("oil", "water", "gas")),
)
TABLES = ("pvtw", "density")
_NUMERIC = {(rule.table, rule.column): rule for rule in NUMERIC_RULES}


@dataclass(frozen=True)
class PlausibilityOutcome:
    rule: PlausibilityRule
    version_id: int
    unit_system: str
    unit: str
    lower: int | float
    upper: int | float
    applicability: str
    result: str
    reason: str
    row_key: tuple[tuple[str, StoredValue], ...] | None = None
    pvtnum: int | None = None
    observed: StoredValue | None = None
    numeric_value: int | float | None = None
    violation_direction: str | None = None
    numeric_failure: str | None = None


def evaluate_plausibility(version_id: int, unit_system: str, tables: dict) -> tuple[PlausibilityOutcome, ...]:
    """Evaluate each property independently for every row of the revision.

    Empty tables and invalid inputs are explicit not-evaluated observations;
    phase applicability and numerical validity are separate projections.
    A failure in this projection retains its legacy warning severity.
    """
    if type(version_id) is not int or unit_system not in units.SYSTEMS:
        raise ValueError("plausibility evaluation requires a fluid version ID and known stored units")
    if set(tables) != set(TABLES):
        raise ValueError("plausibility evaluation requires two explicit table populations")
    keyed = {}
    for table in TABLES:
        rows = tables[table]
        if not isinstance(rows, (tuple, list)):
            raise ValueError(f"{table} population must contain explicit source rows")
        seen, raw_keys = set(), set()
        pairs = []
        for row in rows:
            if type(row["version_id"]) is not int or row["version_id"] != version_id:
                raise ValueError(f"{table} row belongs to another version")
            key = stored_row_key(table, row)
            raw = tuple(row[column] for column, _ in key)
            if key in seen or raw in raw_keys:
                raise ValueError(f"{table} duplicate composite row key")
            seen.add(key)
            raw_keys.add(raw)
            pairs.append((key, row))
            for rule in RULES:
                if rule.table == table:
                    row[rule.column]  # missing column is a source error, not NULL evidence
        # Valid regions in numerical order; malformed keys in deterministic typed order.
        keyed[table] = sorted(pairs, key=lambda pair: (
            (0, pair[1]["pvtnum"]) if type(pair[1]["pvtnum"]) is int and pair[1]["pvtnum"] >= 1
            else (1, pair[0])
        ))
    results = []
    for rule in RULES:
        numeric = _NUMERIC[rule.table, rule.column]
        lower, upper = rule.bounds(unit_system)
        head = (rule, version_id, unit_system, numeric.unit(unit_system), lower, upper)
        if not keyed[rule.table]:
            results.append(PlausibilityOutcome(*head, "unknown", "not_evaluated", "table_empty"))
            continue
        for key, row in keyed[rule.table]:
            region = row["pvtnum"]
            region_valid = type(region) is int and region >= 1
            value = row[rule.column]
            failure = numeric.failure(value)
            observed = stored_value(value)
            info = dict(row_key=key, pvtnum=region if region_valid else None,
                        observed=observed, numeric_failure=failure)
            if not region_valid or failure:
                reason = "invalid_pvtnum_evidence" if not region_valid else "invalid_numeric_evidence"
                results.append(PlausibilityOutcome(*head, "unknown", "not_evaluated", reason, **info))
                continue
            outside = outside_range(value, (lower, upper))
            direction = ("below" if value < lower else "above") if outside else None
            results.append(PlausibilityOutcome(
                *head, "applicable", "fail" if outside else "pass",
                "outside_existing_range" if outside else "within_existing_range",
                numeric_value=value, violation_direction=direction, **info,
            ))
    return tuple(results)


def read_plausibility(con, version_id: int) -> tuple[PlausibilityOutcome, ...]:
    """Read one coherent stored fluid snapshot; never write or end a caller's transaction."""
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
        result = evaluate_plausibility(header["id"], header["unit_system"], tables)
        if own:
            con.execute("COMMIT")
        return result
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise
