"""Explicit table-presence outcomes shared with the existing fluid validator.

This is a partial structural rule mapping, not a QC policy catalog or approval
gate. Inputs are the header and counts of the six tables read by Core. The
caller still needs to bind the actual revision, dependencies and source content
to a trusted QC run before using these outcomes as engineering evidence.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class PresenceRule:
    table: str
    phase: str | None
    switch: str | None
    switch_on: bool | None
    legacy_message: str

    @property
    def rule_id(self) -> str:
        return f"fluid.table_presence.{self.table}"

    version = 1
    category = "structural"
    minimum_rows = 1  # Existing nonempty-table requirement, not a new tolerance.


# Preserve the legacy ordering and exact issue messages. The new IDs describe
# individual structural checks, not the reused legacy issue key "required".
RULES = (
    PresenceRule("pvto", "OIL", "has_disgas", True, "DISGAS is on but PVTO is empty"),
    PresenceRule("pvdo", "OIL", "has_disgas", False, "dead oil needs PVDO"),
    PresenceRule("pvtg", "GAS", "has_vapoil", True, "gas phase needs PVTG"),
    PresenceRule("pvdg", "GAS", "has_vapoil", False, "gas phase needs PVDG"),
    PresenceRule("pvtw", "WATER", None, None, "water phase needs PVTW"),
    PresenceRule("density", None, None, None, "DENSITY is empty"),
)
TABLES = frozenset(rule.table for rule in RULES)
PHASES = frozenset(("OIL", "GAS", "WATER"))


@dataclass(frozen=True)
class PresenceOutcome:
    rule: PresenceRule
    version_id: int
    phases: str
    has_disgas: object
    has_vapoil: object
    row_count: int
    applicability: str  # applicable | not_applicable | unknown
    result: str          # pass | fail | not_evaluated
    reason: str          # stable reason code, including an explicit N/A reason
    legacy_required: bool

    @property
    def legacy_error(self) -> str | None:
        """Compatibility only, including historical truthiness of phase flags."""
        if self.legacy_required and self.row_count < self.rule.minimum_rows:
            return self.rule.legacy_message
        return None


def evaluate_presence(header: Mapping, counts: Mapping[str, int]) -> tuple[PresenceOutcome, ...]:
    """Evaluate every mapped requirement from explicitly supplied source counts.

    Counts must come from completed reads for the same version. Missing or
    invalid counts are refused, never interpreted as an empty table or N/A.
    A malformed phase declaration or relevant nonbinary flag is unknown for
    structured outcomes; the compatibility projection still uses the original
    validator predicates. DENSITY is independent of the phase declaration.
    No database reads/writes, authorization or numeric PVT checks occur here.
    """
    if set(counts) != TABLES:
        raise ValueError("presence evaluation requires exactly the six table counts")
    if any(type(count) is not int or count < 0 for count in counts.values()):
        raise ValueError("presence counts must be nonnegative integers")
    version_id = header["id"]
    declaration = header["phases"]
    disgas = header["has_disgas"]
    vapoil = header["has_vapoil"]
    if type(version_id) is not int or not isinstance(declaration, str):
        raise ValueError("presence evaluation requires a fluid version ID and phase declaration")

    phases = {p.strip().upper() for p in declaration.split(",")}
    # The legacy validator ignores unfamiliar tokens. Do not use that behavior
    # to prove N/A in future policy evidence.
    phases_known = bool(phases) and phases <= PHASES
    flags = {"has_disgas": disgas, "has_vapoil": vapoil}
    outcomes = []
    for rule in RULES:
        flag = flags[rule.switch] if rule.switch else None
        legacy_required = (
            (rule.phase is None or rule.phase in phases)
            and (rule.switch is None or bool(flag) == rule.switch_on)
        )
        count = counts[rule.table]
        if rule.phase is not None and not phases_known:
            applicability, result, reason = "unknown", "not_evaluated", "unsupported_phase_declaration"
        elif rule.phase is not None and rule.phase not in phases:
            applicability, result, reason = "not_applicable", "not_evaluated", "phase_absent"
        elif rule.switch is not None and (type(flag) is not int or flag not in (0, 1)):
            applicability, result, reason = "unknown", "not_evaluated", "invalid_phase_switch"
        elif rule.switch is not None and bool(flag) != rule.switch_on:
            applicability, result, reason = "not_applicable", "not_evaluated", "alternate_pvt_family"
        else:
            present = count >= rule.minimum_rows
            applicability, result, reason = (
                "applicable", "pass" if present else "fail",
                "table_present" if present else "required_table_empty",
            )
        outcomes.append(PresenceOutcome(
            rule, version_id, declaration, disgas, vapoil, count,
            applicability, result, reason, legacy_required,
        ))
    return tuple(outcomes)


def read_presence(con, version_id: int) -> tuple[PresenceOutcome, ...]:
    """Read one fluid version's header and six counts in one SQLite statement.

    An absent version raises LookupError; an unavailable query raises the
    database error. This is a read-only source projection, not an immutable
    evidence snapshot: the future run publisher must verify the revision and
    persist the associated identities.
    """
    # Table names are fixed internal declarations, not caller input. One SQL
    # statement gives the header and all six counts a consistent read snapshot.
    count_columns = ", ".join(
        f"(SELECT COUNT(*) FROM {rule.table} WHERE version_id = v.id) AS {rule.table}"
        for rule in RULES
    )
    record = con.execute(
        f"SELECT v.id, v.phases, v.has_disgas, v.has_vapoil, {count_columns} "
        "FROM fluid_model_versions v WHERE v.id = ?", (version_id,),
    ).fetchone()
    if record is None:
        raise LookupError(f"fluid version {version_id} not found")
    return evaluate_presence(record, {rule.table: record[rule.table] for rule in RULES})
