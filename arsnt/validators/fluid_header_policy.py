"""Draft header/usage checks on the very same captured fluid source.

A declaration in the candidate boundary is not a solver-validated configuration.
Unknown combinations block rather than being silently exempted.
"""
from ..core import qc_policy as qc
from .fluid_presence import PHASES
from .fluid_qc_dataset import TABLES

RULES = (
    ("phase_declaration", "Nonempty unique OIL/WATER/GAS tokens"),
    ("phase_switches", "DISGAS and VAPOIL are binary integers; enabled switches require OIL and GAS"),
    ("model_type", "Model type matches the importer classification for declared phases and switches"),
    ("pvt_family", "No populated undeclared-phase or alternate PVT family without verified rendering semantics"),
    ("candidate_usage", "Built/imported METRIC/FIELD black oil with OIL and GAS, DISGAS=1 and VAPOIL=0; declaration only"),
)


def specs():
    return tuple(qc.RuleSpec(f"fluid.header.{name}", 1, "structural", "mandatory",
                             criterion, "fluid_header_policy.evaluate",
                             "Every stored fluid revision; unresolved scope blocks", ())
                 for name, criterion in RULES)


def evaluate(revision, tables):
    counts = {}
    for table in tables:
        name = table["table"]
        if name in counts or table["row_count"] != len(table["rows"]):
            raise qc.PolicyError("duplicate or incomplete fluid header table evidence")
        counts[name] = len(table["rows"])
    if set(counts) != set(TABLES):
        raise qc.PolicyError("incomplete fluid header table population")

    phases = [p.strip().upper() for p in revision["phases"].split(",")]
    declared = set(phases)
    phases_valid = bool(declared) and declared <= PHASES and len(phases) == len(declared)
    flags = [revision["has_disgas"], revision["has_vapoil"]]
    flags_valid = all(f in ({"kind": "integer", "value": "0"},
                            {"kind": "integer", "value": "1"}) for f in flags)
    disgas, vapoil = (f == {"kind": "integer", "value": "1"} for f in flags)
    switch_compatible = flags_valid and phases_valid and (
        not (disgas or vapoil) or {"OIL", "GAS"} <= declared)
    expected_model = None
    expected_tables = None
    if switch_compatible:
        if "OIL" in declared or "GAS" in declared:
            expected_model = ("black_oil" if disgas else "wet_gas" if vapoil
                              else "dead_oil" if "OIL" in declared else "dry_gas")
        expected_tables = {"density"}
        if "OIL" in declared:
            expected_tables.add("pvto" if disgas else "pvdo")
        if "GAS" in declared:
            expected_tables.add("pvtg" if vapoil else "pvdg")
        if "WATER" in declared:
            expected_tables.add("pvtw")
    extra = (sorted(t for t in ("pvto", "pvdo", "pvtg", "pvdg", "pvtw")
                    if counts[t] and t not in expected_tables)
             if expected_tables is not None else None)
    outcomes = []

    def observation(name, result, reason, evidence):
        outcomes.append({
            "rule_id": f"fluid.header.{name}", "rule_version": 1, "family": "header_policy",
            "scope": {"table": "header"}, "applicability": "applicable" if result != "not_evaluated" else "unknown",
            "result": result, "reason": reason, "evidence": evidence,
        })

    observation("phase_declaration", "pass" if phases_valid else "fail",
                "known_unique_phases" if phases_valid else "invalid_phase_declaration",
                {"raw": revision["phases"], "normalized": phases})
    if not flags_valid:
        switch_result, switch_reason = "fail", "nonbinary_phase_switch"
    elif not phases_valid:
        switch_result, switch_reason = "not_evaluated", "invalid_phase_prerequisite"
    elif not switch_compatible:
        switch_result, switch_reason = "fail", "enabled_switch_requires_oil_and_gas"
    else:
        switch_result, switch_reason = "pass", "compatible_binary_switches"
    observation("phase_switches", switch_result, switch_reason,
                {"normalized_phases": phases, "has_disgas": flags[0], "has_vapoil": flags[1]})
    model_matches = expected_model is not None and revision["model_type"] == expected_model
    observation("model_type", "not_evaluated" if expected_model is None else "pass" if model_matches else "fail",
                "model_classification_unresolved" if expected_model is None else
                "importer_classification_matches" if model_matches else "model_type_mismatch",
                {"declared_model_type": revision["model_type"], "expected_model_type": expected_model})
    observation("pvt_family", "pass" if extra == [] else "not_evaluated",
                "no_extra_pvt_families" if extra == [] else "populated_family_semantics_unverified"
                if extra else "header_prerequisite_unresolved",
                {"row_counts": counts, "expected_pvt_tables": sorted(expected_tables)
                 if expected_tables is not None else None, "extra_populated_tables": extra})
    candidate = (model_matches and expected_model == "black_oil" and not vapoil
                 and revision["origin"] in ("built", "imported")
                 and revision["unit_system"] in ("METRIC", "FIELD"))
    observation("candidate_usage", "pass" if candidate else "not_evaluated",
                "within_declared_candidate_boundary" if candidate else "usage_not_verified_for_candidate",
                {"model_type": revision["model_type"], "phases": phases, "has_disgas": flags[0],
                 "has_vapoil": flags[1], "origin": revision["origin"], "unit_system": revision["unit_system"],
                 "solver_validated": False})
    return outcomes
