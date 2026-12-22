"""Versioned read-only rock (SCAL) QA/QC source dataset (#469, #471).

One SQLite snapshot of a res version's stored saturation functions (SWOF,
SGOF, SWFN, SGFN, SOF3) and ROCK, with exact typed row references, stored unit
labels, the SATNUM/ROCKNUM source registrations and the existing deterministic
rules of ``validators.res`` as explicit per-scope outcomes. A source
projection, not a complete rule catalog, persisted QC run, acceptance decision
or public transport endpoint. ``validators.res.validate`` is unchanged and stays
the production check; this module reproduces its comparators, it adds none.
#471 adds the SATNUM/ROCKNUM array rules and SATNUM table coverage
(``rock_regions``) and the existing QC notebook end points and diagnostics
(``rock_diagnostics``). #477 and #479 add OPM Flow's unscaled table endpoints (``rock_endpoints``), #481 OPM
Flow's ROCK pore-volume formula and coefficients (``rock_pore_volume``), #487 the stored ROCK record selector, #490 the ROCK record selection QA/QC evidence
(``rock_record_selection_qc``), #489 each SATNUM's table origin (``rock_table_origin``).
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass

from ..deck import units
from . import rock_diagnostics as diagnostics
from . import rock_endpoints as endpoints_mod
from . import rock_pore_volume as pore_volume_mod
from . import rock_regions as regions_mod
from . import rock_selection as selection_mod
from . import rock_table_origin as origin_mod
from .fluid_numeric import StoredValue, stored_value
from .rock_qc_schema import SCHEMA_NAME, SCHEMA_VERSION  # noqa: F401  (re-exported)

SOURCE_FORMAT = "arsnt.rock_qc_source.v2"   # v2 (#487): the header adds rock_selector
TABLES = ("swof", "sgof", "swfn", "sgfn", "sof3", "rock")
FAMILY_1 = ("swof", "sgof")
FAMILY_2 = ("swfn", "sgfn", "sof3")
REGION_KEYWORDS = ("SATNUM", "ROCKNUM")
# Revision fields hashed with the six tables and the region registrations; not
# review status, model name, report files or spec/assumption JSON.
FINGERPRINT_HEADER = ("id", "res_model_id", "version", "unit_system", "geo_version_id", "origin", "rock_selector")
# The tolerance validators.res uses for kro at connate water (|difference| > 1e-6 warns).
KRO_TOLERANCE = 1e-6
SCOPE_GAPS = (
    "rocknum_rock_correspondence_has_no_rule",       # evidence only (rocknum_rock_evidence), no outcome (#471)
    "notebook_static_view_region_checks_not_mapped",  # res_qc_lib region checks use Flow's active cells
    "laboratory_scal_not_persisted",
    "unsupported_keyword_families_not_stored",      # SLGOF, SOF2, ROCKTAB, ENDSCALE, STONE, EHYSTR/IMBNUM
    "region_contact_aquifer_rules_not_mapped",
    "deck_tolcrit_and_endpoint_scaling_not_read",    # simulator_endpoints: TOLCRIT default, unscaled (#477)
    "deck_rockopts_rockcomp_not_read",               # rock_pore_volume: STORE, selector, ROCKTAB/ROCKCOMP (#481)
    "deck_rockopts_may_override_stored_selector",    # a rebuilt import's own ROCKOPTS wins (#487)
    "immutable_run_binding_not_implemented",          # `res qc-data` transport exists (#475); no QC-run binding
    "engineering_policy_and_acceptance_not_evaluated",
)

_KEYS = {
    "swof": ("version_id", "satnum", "sw"), "sgof": ("version_id", "satnum", "sg"),
    "swfn": ("version_id", "satnum", "sw"), "sgfn": ("version_id", "satnum", "sg"),
    "sof3": ("version_id", "satnum", "so"), "rock": ("version_id", "region"),
}
_SATURATION = {"swof": "sw", "sgof": "sg", "swfn": "sw", "sgfn": "sg", "sof3": "so"}
# Source: core/schema.sql CHECK constraints. Saturation and kr: BETWEEN 0 AND 1;
# ROCK p_ref > 0, cr >= 0. No sign constraint exists for Pc: do not invent one.
_FIELDS = {
    "swof": (("sw", "unit_interval"), ("krw", "unit_interval"), ("krow", "unit_interval"), ("pcow", "finite_only")),
    "sgof": (("sg", "unit_interval"), ("krg", "unit_interval"), ("krog", "unit_interval"), ("pcog", "finite_only")),
    "swfn": (("sw", "unit_interval"), ("krw", "unit_interval"), ("pcow", "finite_only")),
    "sgfn": (("sg", "unit_interval"), ("krg", "unit_interval"), ("pcog", "finite_only")),
    "sof3": (("so", "unit_interval"), ("krow", "unit_interval"), ("krog", "unit_interval")),
    "rock": (("p_ref", "positive"), ("cr", "nonnegative")),
}
_QUANTITY = {"sw": "saturation", "sg": "saturation", "so": "saturation", "krw": "relperm", "krow": "relperm",
             "krg": "relperm", "krog": "relperm", "pcow": "capillary_pressure", "pcog": "capillary_pressure",
             "p_ref": "pressure", "cr": "compressibility"}
# Stored deck units, METRIC then FIELD (deck.units.SYSTEMS), as OPM documents the
# keywords: Pc is a pressure difference (psi), ROCK's reference pressure absolute (psia).
_UNIT_LABELS = {
    "saturation": ("fraction", "fraction"), "relperm": ("dimensionless", "dimensionless"),
    "capillary_pressure": ("bar", "psi"), "pressure": ("bar", "psia"), "compressibility": ("1/bar", "1/psi"),
}
_CRITERIA = {
    "unit_interval": "finite numeric value in [0, 1]",
    "positive": "finite numeric value > 0",
    "nonnegative": "finite numeric value >= 0",
    "finite_only": "finite numeric value",
    "region_key": "integer value >= 1",
}


def unit_label(column: str, system: str) -> str | None:
    if system not in units.SYSTEMS:
        raise ValueError(f"unknown stored unit system {system!r}")
    quantity = _QUANTITY.get(column)
    return None if quantity is None else _UNIT_LABELS[quantity][units.SYSTEMS.index(system)]


@dataclass(frozen=True)
class Rule:
    rule_id: str
    family: str          # presence | numeric | region_key | table
    table: str | None
    criterion: str
    legacy_key: str | None = None
    legacy_severity: str | None = None
    column: str | None = None
    kind: str | None = None          # table predicate kind
    columns: tuple[str, ...] = ()
    version: int = 1


def _presence_rules():
    return (
        Rule("rock.presence.single_saturation_family", "presence", None,
             "not both SWOF/SGOF and SWFN/SGFN/SOF3 rows", "sat_family", "error"),
        Rule("rock.presence.saturation_functions", "presence", "swof",
             "SWOF rows when no SWFN/SGFN/SOF3 rows", "required", "error"),
        Rule("rock.presence.family2_swfn", "presence", "swfn",
             "SWFN rows in the SWFN/SGFN/SOF3 family", "required", "error"),
        Rule("rock.presence.family2_sof3", "presence", "sof3",
             "SOF3 rows in the SWFN/SGFN/SOF3 family", "required", "error"),
        Rule("rock.presence.rock", "presence", "rock", "at least one ROCK row", "required", "error"),
    )


# (table, name, kind, columns, legacy key, legacy severity, criterion): validators/res.py, in its order.
_TABLE_SPECS = (
    ("swof", "min_rows", "min_rows", (), "table_size", "error", "at least 2 rows per SATNUM"),
    ("swof", "sw_increasing", "increasing", ("sw",), "swof_sw", "error", "Sw strictly increases"),
    ("swof", "krw_nondecreasing", "nondecreasing", ("krw",), "swof_krw", "error", "krw does not fall as Sw rises"),
    ("swof", "krow_nonincreasing", "nonincreasing", ("krow",), "swof_krow", "error", "krow does not rise as Sw rises"),
    ("swof", "krw_first_zero", "first_zero", ("krw",), "swof_end", "error", "krw = 0 at the first row"),
    ("swof", "krow_last_zero", "last_zero", ("krow",), "swof_end", "error", "krow = 0 at the last row"),
    ("swof", "pcow_nonincreasing", "nonincreasing", ("pcow",), "swof_pc", "warning", "Pcow does not rise as Sw rises"),
    ("sgof", "min_rows", "min_rows", (), "table_size", "error", "at least 2 rows per SATNUM"),
    ("sgof", "sg_first_zero", "first_zero", ("sg",), "sgof_sg", "error", "first Sg = 0"),
    ("sgof", "sg_increasing", "increasing", ("sg",), "sgof_sg", "error", "Sg strictly increases"),
    ("sgof", "krg_nondecreasing", "nondecreasing", ("krg",), "sgof_krg", "error", "krg does not fall as Sg rises"),
    ("sgof", "krog_nonincreasing", "nonincreasing", ("krog",), "sgof_krog", "error", "krog does not rise as Sg rises"),
    ("sgof", "krg_first_zero", "first_zero", ("krg",), "sgof_end", "error", "krg = 0 at the first row"),
    ("sgof", "krog_last_zero", "last_zero", ("krog",), "sgof_end", "error", "krog = 0 at the last row"),
    ("sgof", "kro_connate_swof", "swof_sgof_kro", ("krog",), "endpoint_consistency", "warning",
     "|first SWOF krow - first SGOF krog| <= 1e-6 for the same SATNUM"),
    ("swfn", "min_rows", "min_rows", (), "table_size", "error", "at least 2 rows per SATNUM"),
    ("swfn", "sw_increasing", "increasing", ("sw",), "swfn_sw", "error", "Sw strictly increases"),
    ("swfn", "krw_nondecreasing", "nondecreasing", ("krw",), "swfn_krw", "error", "krw does not fall as Sw rises"),
    ("swfn", "krw_first_zero", "first_zero", ("krw",), "swfn_end", "error", "krw = 0 at the first row"),
    ("swfn", "pcow_nonincreasing", "nonincreasing", ("pcow",), "swfn_pc", "warning", "Pcow does not rise as Sw rises"),
    ("sgfn", "min_rows", "min_rows", (), "table_size", "error", "at least 2 rows per SATNUM"),
    ("sgfn", "sg_increasing", "increasing", ("sg",), "sgfn_sg", "error", "Sg strictly increases"),
    ("sgfn", "krg_nondecreasing", "nondecreasing", ("krg",), "sgfn_krg", "error", "krg does not fall as Sg rises"),
    ("sgfn", "krg_first_zero", "first_zero", ("krg",), "sgfn_end", "error", "krg = 0 at the first row"),
    ("sgfn", "pcog_nondecreasing", "nondecreasing", ("pcog",), "sgfn_pc", "warning", "Pcog does not fall as Sg rises"),
    ("sof3", "min_rows", "min_rows", (), "table_size", "error", "at least 2 rows per SATNUM"),
    ("sof3", "so_increasing", "increasing", ("so",), "sof3_so", "error", "So strictly increases"),
    ("sof3", "krow_nondecreasing", "nondecreasing", ("krow",), "sof3_krow", "error", "krow does not fall as So rises"),
    ("sof3", "krow_first_zero", "first_zero", ("krow",), "sof3_end", "error", "krow = 0 at the first row"),
    ("sof3", "krog_nondecreasing", "nondecreasing", ("krog",), "sof3_krog", "error", "krog does not fall as So rises"),
    ("sof3", "krog_first_zero", "first_zero", ("krog",), "sof3_end", "error", "krog = 0 at the first row"),
    ("sof3", "kro_last_equal", "last_equal", ("krow", "krog"), "endpoint_consistency", "warning",
     "|krow - krog| <= 1e-6 at the highest So"),
)

PRESENCE_RULES = _presence_rules()
NUMERIC_RULES = tuple(Rule(f"rock.numeric.{t}.{c}", "numeric", t, _CRITERIA[b], column=c, kind=b)
                      for t, fields in _FIELDS.items() for c, b in fields)
REGION_KEY_RULES = tuple(Rule(f"rock.region_key.{t}.{_KEYS[t][1]}", "region_key", t, _CRITERIA["region_key"],
                              column=_KEYS[t][1], kind="region_key") for t in TABLES)
TABLE_RULES = tuple(Rule(f"rock.table.{t}.{n}", "table", t, crit, key, sev, kind=k, columns=cols)
                    for t, n, k, cols, key, sev, crit in _TABLE_SPECS)
RULES = (*PRESENCE_RULES, *NUMERIC_RULES, *REGION_KEY_RULES, *TABLE_RULES)
ALL_RULES = (*RULES, *regions_mod.RULES, *diagnostics.RULES)


# ------------------------------------------------------------------ values and references
def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _typed(value):
    v = value if isinstance(value, StoredValue) else stored_value(value)
    return {"kind": v.kind, "value": v.value}


def _finite(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _cell(value):
    # Finite number for native plotting, exact typed scalar for provenance. A
    # number can still violate a rule; invalid cells have a null number.
    return {**_typed(value), "number": value if _finite(value) else None}


def row_key(table, row):
    return tuple((column, stored_value(row[column])) for column in _KEYS[table])


def _ref(table, row):
    return {"table": table, "key": [{"column": c, **_typed(v)} for c, v in row_key(table, row)]}


def _numeric_failure(value, bound):
    if value is None:
        return "missing"
    if type(value) not in (int, float):
        return "nonnumeric"
    if not math.isfinite(value):
        return "nonfinite"
    if (bound == "unit_interval" and not 0 <= value <= 1) or (bound == "positive" and value <= 0) \
            or (bound == "nonnegative" and value < 0):
        return "bound_violation"
    return None


def _region_failure(value):
    if value is None:
        return "missing"
    if type(value) is not int:
        return "not_integer"
    return "bound_violation" if value < 1 else None


def _tag(value):
    v = stored_value(value)
    return v.kind, v.value


def _order(value):
    # numerical order for valid values, exact typed order for invalid ones
    return (0, value) if _finite(value) else (1, *_tag(value))


def _ordered_rows(table, rows, version_id):
    seen, raw_keys, captured = set(), set(), []
    for row in rows:
        if type(row["version_id"]) is not int or row["version_id"] != version_id:
            raise ValueError(f"{table} row belongs to another version")
        key = row_key(table, row)
        raw = tuple(row[c] for c in _KEYS[table])
        if key in seen or raw in raw_keys:
            raise ValueError(f"{table} duplicate composite key")
        seen.add(key)
        raw_keys.add(raw)
        captured.append((tuple(_order(row[c]) for c in _KEYS[table]), row))
    return tuple(row for _, row in sorted(captured, key=lambda pair: pair[0]))


def _columns(table):
    return tuple(dict.fromkeys((*_KEYS[table], *(c for c, _ in _FIELDS[table]))))


# ------------------------------------------------------------------ outcomes
def _outcome(rule, scope, applicability, result, reason, evidence):
    return {"family": rule.family, "rule_id": rule.rule_id, "rule_version": rule.version,
            "legacy_key": rule.legacy_key, "legacy_severity": rule.legacy_severity,
            "scope": {"table": rule.table, **({"column": rule.column} if rule.column else {}), **scope},
            "applicability": applicability, "result": result, "reason": reason, "evidence": evidence}


def _tuple_outcome(rule, scope, applicability, result, reason, evidence, legacy):
    """Outcomes of the region (#471) and notebook families, in the same shape as the others."""
    out = {"family": rule.family, "rule_id": rule.rule_id, "rule_version": rule.version,
           "legacy_key": getattr(rule, "legacy_key", None) or getattr(rule, "check", None),
           "legacy_severity": getattr(rule, "legacy_severity", None) or getattr(rule, "status_on_violation", None),
           "scope": {"table": scope.get("table", rule.table),
                     **({"keyword": rule.keyword} if rule.family == "region" else {}),
                     **{k: v for k, v in scope.items() if k != "table"}},
           "applicability": applicability, "result": result, "reason": reason, "evidence": evidence}
    # copy: an evidence dict can be shared by two outcomes (SATNUM coverage)
    out["evidence"] = {**evidence, ("legacy_message" if rule.family == "region" else "legacy_status"): legacy}
    return out


def _family(tables):
    one = any(tables[t] for t in FAMILY_1)
    two = any(tables[t] for t in FAMILY_2)
    return "mixed" if one and two else "SWFN" if two else "SWOF" if one else "none"


def _presence(tables, family):
    counts = {t: len(tables[t]) for t in TABLES}
    evidence = {"row_counts": counts, "saturation_family": family}
    by_id = {r.rule_id: r for r in PRESENCE_RULES}
    out = []

    def add(rule_id, fail, message, *, applicable=True, reason=None):
        rule = by_id[rule_id]
        if not applicable:
            out.append(_outcome(rule, {}, *reason, {**evidence, "legacy_message": None}))
            return
        out.append(_outcome(rule, {}, "applicable", "fail" if fail else "pass",
                            "required_rows_absent" if fail and rule.legacy_key == "required" else
                            "both_families_present" if fail else "condition_met",
                            {**evidence, "legacy_message": message if fail else None}))

    mixed = family == "mixed"
    add("rock.presence.single_saturation_family", mixed,
        "both SWOF/SGOF and SWFN/SGFN/SOF3 are given: a deck uses one family or the other")
    mixed_state = ("unknown", "not_evaluated", "mixed_saturation_family")
    if mixed:
        add("rock.presence.saturation_functions", False, None, applicable=False, reason=mixed_state)
    elif family == "SWFN":
        add("rock.presence.saturation_functions", False, None, applicable=False,
            reason=("not_applicable", "not_applicable", "swfn_family_selected"))
    else:
        add("rock.presence.saturation_functions", not tables["swof"],
            "no saturation functions: give SWOF (and SGOF), or SWFN, SGFN and SOF3")
    for name in ("swfn", "sof3"):
        rule_id = f"rock.presence.family2_{name}"
        if mixed:
            add(rule_id, False, None, applicable=False, reason=mixed_state)
        elif family != "SWFN":
            add(rule_id, False, None, applicable=False, reason=("not_applicable", "not_applicable",
                                                                  "swfn_family_not_selected"))
        else:
            add(rule_id, not tables[name], f"{name.upper()} is empty: the SWFN/SGFN/SOF3 family needs SWFN and SOF3")
    add("rock.presence.rock", not tables["rock"], "ROCK is empty")
    return out


def _numeric(tables, system):
    out = []
    for rule in NUMERIC_RULES:
        rows = tables[rule.table]
        issues, finite, counts = [], [], Counter()
        for row in rows:
            value = row[rule.column]
            reason = _numeric_failure(value, rule.kind)
            if reason is not None:
                counts[reason] += 1
                issues.append({"row": _ref(rule.table, row), "observed": _typed(value), "reason": reason})
            if _finite(value):
                finite.append(value)
        n = len(rows)
        out.append(_outcome(
            rule, {}, "applicable" if n else "unknown",
            ("fail" if issues else "pass") if n else "not_evaluated",
            ("invalid_cells" if issues else "all_values_valid") if n else "table_empty",
            {"unit": unit_label(rule.column, system), "row_count": n, "valid_count": n - len(issues),
             "finite_count": len(finite), "missing_count": counts["missing"],
             "nonnumeric_count": counts["nonnumeric"], "nonfinite_count": counts["nonfinite"],
             "bound_violation_count": counts["bound_violation"],
             "finite_min": min(finite) if finite else None, "finite_max": max(finite) if finite else None,
             "issues": issues}))
    return out


def _region_keys(tables):
    out = []
    for rule in REGION_KEY_RULES:
        rows = tables[rule.table]
        issues = [{"row": _ref(rule.table, r), "observed": _typed(r[rule.column]),
                   "reason": _region_failure(r[rule.column])} for r in rows if _region_failure(r[rule.column])]
        n = len(rows)
        out.append(_outcome(
            rule, {}, "applicable" if n else "unknown",
            ("fail" if issues else "pass") if n else "not_evaluated",
            ("invalid_keys" if issues else "all_keys_valid") if n else "table_empty",
            {"row_count": n, "issues": issues}))
    return out


def _groups(rows):
    """SATNUM groups in saturation order; a group with an invalid SATNUM key is kept apart."""
    groups: dict = {}
    for row in rows:
        s = row["satnum"]
        key = (0, s) if type(s) is int and s >= 1 else (1, *_tag(s))
        groups.setdefault(key, []).append(row)
    return sorted(groups.items(), key=lambda item: item[0])


def _invalid_cells(table, rows, columns):
    return [{"row": _ref(table, r), "column": c, "observed": _typed(r[c])}
            for r in rows for c in columns if not _finite(r[c])]


def _pairs(table, rows, column, ok):
    return [{"lower": _ref(table, a), "upper": _ref(table, b), "values": [a[column], b[column]]}
            for a, b in zip(rows, rows[1:]) if not ok(a[column], b[column])]


_MONOTONIC = {"increasing": lambda a, b: b > a, "nondecreasing": lambda a, b: b >= a,
              "nonincreasing": lambda a, b: b <= a}


def _evaluate_table_rule(rule, table, rows, swof_groups):
    sat = _SATURATION[table]
    refs = [_ref(table, r) for r in rows]
    if rule.kind == "min_rows":
        ok = len(rows) >= 2
        return "pass" if ok else "fail", "condition_met" if ok else "fewer_than_two_rows", \
            {"row_count": len(rows), "rows": refs}
    if len(rows) < 2:
        return "not_evaluated", "fewer_than_two_rows", {"row_count": len(rows), "rows": refs}
    needed = tuple(dict.fromkeys((sat, *rule.columns)))
    invalid = _invalid_cells(table, rows, needed)
    swof_rows = None
    if rule.kind == "swof_sgof_kro":
        swof_rows = swof_groups.get(rows[0]["satnum"])
        if swof_rows is None:
            return "not_applicable", "no_swof_table_for_satnum", {"rows": refs}
        invalid += _invalid_cells("swof", swof_rows, ("sw", "krow"))
    if invalid:
        return "not_evaluated", "invalid_input", {"invalid_cells": invalid, "rows": refs}
    if rule.kind in _MONOTONIC:
        column = rule.columns[0]
        violations = _pairs(table, rows, column, _MONOTONIC[rule.kind])
        return ("fail" if violations else "pass"), ("violation" if violations else "condition_met"), \
            {"rows": refs, "violations": violations}
    if rule.kind in ("first_zero", "last_zero"):
        row = rows[0] if rule.kind == "first_zero" else rows[-1]
        value = row[rule.columns[0]]
        return ("fail" if value != 0 else "pass"), ("violation" if value != 0 else "condition_met"), \
            {"row": _ref(table, row), "observed": value, "expected": 0}
    if rule.kind == "swof_sgof_kro":
        a, b = swof_rows[0]["krow"], rows[0]["krog"]
        d = abs(a - b)
        bad = d > KRO_TOLERANCE
        return ("fail" if bad else "pass"), ("violation" if bad else "condition_met"), \
            {"swof_row": _ref("swof", swof_rows[0]), "sgof_row": _ref(table, rows[0]), "swof_krow": a,
             "sgof_krog": b, "absolute_difference": d, "tolerance": KRO_TOLERANCE}
    if rule.kind == "last_equal":
        row = rows[-1]
        a, b = row[rule.columns[0]], row[rule.columns[1]]
        d = abs(a - b)
        bad = d > KRO_TOLERANCE
        return ("fail" if bad else "pass"), ("violation" if bad else "condition_met"), \
            {"row": _ref(table, row), "krow": a, "krog": b, "absolute_difference": d, "tolerance": KRO_TOLERANCE}
    raise ValueError(f"unknown table rule kind {rule.kind}")


def _table_rules(tables, family):
    out = []
    swof_groups = {k[1]: rr for k, rr in _groups(tables["swof"]) if k[0] == 0}
    for rule in TABLE_RULES:
        for key, rows in _groups(tables[rule.table]):
            scope = {"satnum": _typed(rows[0]["satnum"])}
            if family == "mixed" and rule.table in FAMILY_2:
                # validators.res runs the SWFN/SGFN/SOF3 table rules only when that family is alone.
                out.append(_outcome(rule, scope, "unknown", "not_evaluated", "mixed_saturation_family",
                                    {"rows": [_ref(rule.table, r) for r in rows]}))
                continue
            if key[0] != 0:
                out.append(_outcome(rule, scope, "unknown", "not_evaluated", "invalid_region_key",
                                    {"rows": [_ref(rule.table, r) for r in rows]}))
                continue
            result, reason, evidence = _evaluate_table_rule(rule, rule.table, rows, swof_groups)
            applicability = "not_applicable" if result == "not_applicable" else "applicable"
            out.append(_outcome(rule, scope, applicability, result, reason, evidence))
    return out


# ------------------------------------------------------------------ catalog, sources, fingerprint
def _catalog(system):
    out = []
    for r in regions_mod.RULES:
        out.append({"rule_id": r.rule_id, "rule_version": r.version, "family": r.family, "legacy_key": r.legacy_key,
                    "legacy_severity": r.legacy_severity, "legacy_source": "arsnt/validators/res.py",
                    "definition": {"table": r.table, "keyword": r.keyword, "check": r.check,
                                   "criterion": r.criterion, "population": "every geo grid cell"}})
    for r in diagnostics.RULES:
        out.append({"rule_id": r.rule_id, "rule_version": r.version, "family": r.family, "legacy_key": r.check,
                    "legacy_severity": r.status_on_violation, "legacy_source": diagnostics.SOURCE,
                    "definition": {"table": r.table, "criterion": r.criterion, "role": "qc_report_diagnostic",
                                   "constants": [{"name": n, "value": v} for n, v in r.constants]}})
    for r in RULES:
        definition = {"table": r.table, "criterion": r.criterion}
        if r.family == "numeric":
            definition.update(column=r.column, unit=unit_label(r.column, system))
        elif r.family == "region_key":
            definition["column"] = r.column
        elif r.family == "table":
            definition.update(predicate=r.kind, columns=list(r.columns), saturation=_SATURATION[r.table])
            if r.kind in ("swof_sgof_kro", "last_equal"):
                definition["tolerance"] = KRO_TOLERANCE
        out.append({"rule_id": r.rule_id, "rule_version": r.version, "family": r.family,
                    "legacy_key": r.legacy_key, "legacy_severity": r.legacy_severity,
                    "legacy_source": "arsnt/validators/res.py" if r.legacy_key else None,
                    "definition": definition})
    order = {r.rule_id: i for i, r in enumerate(ALL_RULES)}
    return sorted(out, key=lambda e: order[e["rule_id"]])


def _table_data(table, rows, system):
    columns = [{"name": c, "is_key": c in _KEYS[table], "unit": unit_label(c, system),
                "role": "revision" if c == "version_id" else "region" if c in ("satnum", "region") else
                "saturation" if c == _SATURATION.get(table) else "quantity"} for c in _columns(table)]
    return {"table": table, "key_columns": list(_KEYS[table]), "columns": columns, "row_count": len(rows),
            "rows": [{"ref": _ref(table, r), "values": {c["name"]: _cell(r[c["name"]]) for c in columns}}
                     for r in rows]}


def _region_sources(props, reads, ncell):
    out = []
    for kw in REGION_KEYWORDS:
        p = props.get(kw)
        if p is None:
            out.append({"keyword": kw, "source": "absent", "const_value": None, "file_id": None,
                        "file_kind": None, "registered_sha256": None, "registered_size_bytes": None,
                        "recorded_min": None, "recorded_max": None, "values_read": False,
                        "array": {"state": "not_applicable", "reason": "absent_source_default_1",
                                  "read_size_bytes": None},
                        "distinct_values": None})
            continue
        source = "constant" if p["file_id"] is None else "file"
        read = reads.get(kw)
        if source == "constant":
            array = {"state": "not_applicable", "reason": "constant_source", "read_size_bytes": None}
            const = p["const_value"]
            values = (float(const),) if type(const) in (int, float) else None
        else:
            read = read or regions_mod.ArrayRead("not_read", "not_read")
            array = {"state": read.state, "reason": read.reason, "read_size_bytes": read.read_size_bytes}
            values = read.values
        out.append({"keyword": kw, "source": source,
                    "const_value": _typed(p["const_value"]) if source == "constant" else None,
                    "file_id": p["file_id"], "file_kind": p["file_kind"],
                    "registered_sha256": p["sha256"], "registered_size_bytes": p["size_bytes"],
                    "recorded_min": _typed(p["min_value"]), "recorded_max": _typed(p["max_value"]),
                    "values_read": source == "file" and read.state == "verified",
                    "array": array,
                    "distinct_values": regions_mod.distinct(values, ncell if source == "constant" else None)})
    return out


def _rocknum_raw(props, reads):
    """ROCKNUM's constant, or its verified array's values; None when absent or not read."""
    p = props.get("ROCKNUM")
    if p is None:
        return None
    if p["file_id"] is None:
        return p["const_value"]
    read = reads.get("ROCKNUM")
    return read.values if read is not None and read.state == "verified" else None


def _rocknum_rock(regions, tables, selector):
    """ROCKNUM values beside the ROCK regions and the stored selector: evidence only, no outcome (#471, #487)."""
    src = next(r for r in regions if r["keyword"] == "ROCKNUM")
    return {"rocknum_source": src["source"], "rocknum_array_state": src["array"]["state"],
            "rocknum_values": src["distinct_values"] if src["source"] != "absent" else None,
            "rocknum_basis": "absent_source_default_1" if src["source"] == "absent" else src["source"] + "_source",
            "rock_regions": [_typed(r["region"]) for r in tables["rock"]],
            "rock_selector": selector,
            "rule": None,
            "note": "no existing rule ties ROCK rows to ROCKNUM values; shown side by side only" if selector == "PVTNUM"
            else "the deck build refuses a ROCKNUM value without a ROCK record (#485); the dataset has no outcome "
                 "for it; shown side by side only"}


def _fingerprint(header, source, regions):
    canonical = {
        "format": SOURCE_FORMAT,
        "header": {f: _typed(header[f]) for f in FINGERPRINT_HEADER},
        "regions": [{k: r[k] for k in ("keyword", "source", "const_value", "file_id", "registered_sha256")}
                    for r in regions],
        "tables": [{"table": t["table"], "rows": [{k: {"kind": v["kind"], "value": v["value"]}
                                                    for k, v in row["values"].items()} for row in t["rows"]]}
                   for t in source],
    }
    return {"format": SOURCE_FORMAT, "algorithm": "sha256",
            "sha256": hashlib.sha256(_canonical(canonical).encode("utf-8")).hexdigest()}


def _counts(outcomes, field, values):
    observed = Counter(o[field] for o in outcomes)
    return {v: observed[v] for v in values}


def build(header: dict, props: dict, tables: dict, reads: dict | None = None) -> dict:
    """Project captured rows and region arrays already read; no database or file access.

    ``reads`` maps SATNUM/ROCKNUM to ``rock_regions.ArrayRead`` (read_rock_qc_dataset reads them); a
    registered array not supplied is ``not_read`` and its rules are not evaluated. Raise on malformed source.
    """
    reads = reads or {}
    vid, system = header["id"], header["unit_system"]
    for name in ("id", "res_model_id", "version", "geo_version_id"):
        if type(header[name]) is not int or header[name] < 0 or (name != "version" and header[name] < 1):
            raise ValueError(f"invalid revision {name}")
    if system not in units.SYSTEMS:
        raise ValueError(f"unknown stored unit system {system!r}")
    for name in ("model_name", "origin", "status"):
        if not isinstance(header[name], str):
            raise ValueError(f"invalid revision {name}")
    if header["rock_selector"] not in pore_volume_mod.SELECTORS:
        raise ValueError(f"unknown stored rock_selector {header['rock_selector']!r}")
    if set(tables) != set(TABLES):
        raise ValueError("dataset requires all six stored source populations")
    ncell = header["grid_cells"]
    if type(ncell) is not int or ncell < 1:
        raise ValueError("invalid geo grid cell count")
    tables = {t: _ordered_rows(t, tables[t], vid) for t in TABLES}
    family = _family(tables)
    regions = _region_sources(props, reads, ncell)
    sources = {r["keyword"]: {"source": r["source"],
                              "const_raw": props[r["keyword"]]["const_value"] if r["source"] == "constant" else None}
               for r in regions}
    end_points, notebook = diagnostics.evaluate(tables, family, system, _ref, _typed)
    outcomes = [*_presence(tables, family), *_numeric(tables, system), *_region_keys(tables),
                *_table_rules(tables, family),
                *(_tuple_outcome(*o) for o in regions_mod.evaluate(sources, reads, ncell, tables)),
                *(_tuple_outcome(*o) for o in notebook)]
    source = [_table_data(t, tables[t], system) for t in TABLES]
    result = {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "revision": {k: header[k] for k in ("id", "res_model_id", "version", "model_name", "unit_system",
                                            "geo_version_id", "origin", "status", "rock_selector")},
        "saturation_family": family,
        "grid_cells": ncell,
        "region_sources": regions,
        "rocknum_rock_evidence": _rocknum_rock(regions, tables, header["rock_selector"]),
        "derived_end_points": end_points,
        "simulator_endpoints": endpoints_mod.evaluate(tables, family, _ref, _typed, _cell,
                                                      lambda column: unit_label(column, system)),
        "rock_pore_volume": pore_volume_mod.evaluate(tables["rock"], _ref, _typed, _cell,
                                                     lambda column: unit_label(column, system), _numeric_failure,
                                                     header["rock_selector"]),
        "rock_record_selection_qc": selection_mod.evaluate(header, tables["rock"],
                                                           next(r for r in regions if r["keyword"] == "ROCKNUM"),
                                                           _rocknum_raw(props, reads), _typed),
        "rock_table_origin": origin_mod.evaluate(header, tables, _ref, _typed),
        "stored_source_fingerprint": _fingerprint(header, source, regions),
        "tables": source,
        "rule_catalog": _catalog(system),
        "outcomes": outcomes,
        "counts": {
            "outcome_instances": len(outcomes),
            "by_result": _counts(outcomes, "result", ("pass", "fail", "not_applicable", "not_evaluated")),
            "by_applicability": _counts(outcomes, "applicability", ("applicable", "not_applicable", "unknown")),
        },
        "scope_gaps": list(SCOPE_GAPS),
        "engineering_eligibility": "not_evaluated",
    }
    _canonical(result)  # strict JSON at the boundary: never a NaN/Infinity literal
    return result


# ------------------------------------------------------------------ read boundary
def _capture(con, version_id):
    if type(version_id) is not int or version_id < 1:
        raise ValueError("res version ID must be a positive integer")
    own = not con.in_transaction
    if own:
        con.execute("BEGIN")
    try:
        header = con.execute(
            "SELECT v.id, v.res_model_id, v.version, v.unit_system, v.geo_version_id, v.origin, v.status, "
            "v.rock_selector, v.spec_json, "
            "m.name AS model_name, g.nx * g.ny * g.nz AS grid_cells FROM res_model_versions v "
            "JOIN res_models m ON m.id = v.res_model_id JOIN geo_model_versions g ON g.id = v.geo_version_id "
            "WHERE v.id = ?", (version_id,)).fetchone()
        if header is None:
            raise LookupError(f"res version {version_id} not found")
        header = dict(header)
        props = {r["keyword"]: dict(r) for r in con.execute(
            "SELECT p.keyword, p.const_value, p.file_id, p.min_value, p.max_value, f.kind AS file_kind, "
            "f.sha256, f.size_bytes, f.path FROM res_properties p LEFT JOIN files f ON f.id = p.file_id "
            "WHERE p.version_id = ? AND p.keyword IN ('SATNUM', 'ROCKNUM')", (version_id,)).fetchall()}
        tables = {t: tuple(dict(r) for r in con.execute(
            f"SELECT {', '.join(_columns(t))} FROM {t} WHERE version_id = ?", (version_id,)).fetchall())
            for t in TABLES}
        if own:
            con.execute("COMMIT")
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise
    return header, props, tables


def read_rock_qc_dataset(con, version_id: int) -> dict:
    """One read snapshot of a res version, projected without DB writes.

    Opens and releases its own read transaction only when the caller has none;
    a caller transaction (an uncommitted draft too) is left open. Unknown
    version or malformed source structure raises; no partial dataset.
    """
    header, props, tables = _capture(con, version_id)
    return build(header, props, tables, read_arrays(props))


def read_arrays(props: dict) -> dict:
    """Read registered SATNUM/ROCKNUM arrays after the read transaction, against the registry record captured
    in it: only the registered path, and only bytes that match its digest."""
    return {kw: regions_mod.read_registered_array(p["path"], p["sha256"], p["size_bytes"], p["file_kind"])
            for kw, p in props.items() if p["file_id"] is not None}
