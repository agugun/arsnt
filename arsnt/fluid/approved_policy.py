"""Core-pinned approved fluid policy artifact and pure deterministic evaluator (#667).

Implements Step 2 of #650 Section 5 after owner approval of P1–P4 (recorded on
#650 against Core main 5742691).

Explicit boundaries:
- Pure deterministic policy evaluation ONLY; no database access, no filesystem
  reads, no network calls, and no authority or identity verification.
- The approved policy artifact and its canonical SHA-256 digest are pinned in
  Core; no caller-supplied or draft/preview profile can masquerade as approved.
- Existing `acceptance_enabled=False`, `engineering_acceptance="not_evaluated"`,
  draft preflight blockers, and legacy review behavior remain untouched.
  Production activation requires Stage C trusted engineer authority and
  separate owner approval.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import re
from typing import Any


POLICY_SCHEMA = "arsnt.fluid.approved_policy.v1"
EVALUATION_SCHEMA = "arsnt.fluid.approved_policy_evaluation.v1"

APPROVED_POLICY_ID = "fluid.direct_import_blackoil.approved"
APPROVED_POLICY_VERSION = 1
OWNER_DECISION_REF = "#650 P1-P4 (recorded 2026-12-29 on Core main 5742691)"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_VALID_SEVERITIES = frozenset({"mandatory", "material", "advisory"})
_VALID_APPLICABILITY = frozenset({"applicable", "not_applicable", "unknown"})
_VALID_RESULTS = frozenset({"pass", "fail", "not_evaluated"})

# P1 approved narrow direct-import black-oil profile
APPROVED_DIRECT_IMPORT_ROUTE = {
    "origin": "imported",
    "allowed_units": ("METRIC", "FIELD"),
    "model_type": "black_oil",
    "required_phases": ("OIL", "GAS"),
    "optional_phases": ("WATER",),
    "has_disgas": 1,
    "has_vapoil": 0,
    "required_tables": ("pvto", "pvdg", "density"),
    "water_required_table": "pvtw",
    "forbidden_tables": ("pvdo", "pvtg"),
    "require_immutable_source_capture": True,
}

# P3 owner-approved D4 dispositions for the later lab-generated profile (kept inactive here)
APPROVED_D4_LAB_DISPOSITIONS = {
    "lab_route_enabled": False,
    "checks": {
        "psat": "mandatory",
        "bo": "material",
        "rs": "material",
        "gor": "material",
        "bo_fb": "material",
        "mu_o": "material",
    },
}


class ApprovedPolicyError(ValueError):
    """Unrecognized, unapproved, tampered, or malformed policy artifact or input."""


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def _is_sha256(value: Any) -> bool:
    return type(value) is str and bool(_SHA256_RE.fullmatch(value))


@dataclass(frozen=True)
class ApprovedRuleDefinition:
    scope: str
    rule_id: str
    version: int
    severity: str
    na_reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.scope, str) or not self.scope:
            raise ApprovedPolicyError("rule scope must be nonblank")
        if not isinstance(self.rule_id, str) or not self.rule_id:
            raise ApprovedPolicyError("rule_id must be nonblank")
        if type(self.version) is not int or self.version < 1:
            raise ApprovedPolicyError("rule version must be a positive integer")
        if self.severity not in _VALID_SEVERITIES:
            raise ApprovedPolicyError(f"invalid severity: {self.severity!r}")
        if type(self.na_reasons) is not tuple or any(not isinstance(r, str) or not r for r in self.na_reasons):
            raise ApprovedPolicyError("na_reasons must be a tuple of nonblank strings")


@dataclass(frozen=True)
class ApprovedFluidPolicy:
    schema: str
    policy_id: str
    version: int
    owner_decision_ref: str
    route_profile: dict[str, Any]
    d4_lab_dispositions: dict[str, Any]
    rules: tuple[ApprovedRuleDefinition, ...]

    @property
    def sha256(self) -> str:
        payload = {
            "schema": self.schema,
            "policy_id": self.policy_id,
            "version": self.version,
            "owner_decision_ref": self.owner_decision_ref,
            "route_profile": self.route_profile,
            "d4_lab_dispositions": self.d4_lab_dispositions,
            "rules": [asdict(r) for r in self.rules],
        }
        return _canonical_sha256(payload)

    def rule_map(self) -> dict[tuple[str, str], ApprovedRuleDefinition]:
        return {(r.scope, r.rule_id): r for r in self.rules}


# Exact 73 base definitions approved under #650 P2 (59 mandatory, 9 material, 5 advisory)
_APPROVED_RULE_SPECS_V1: tuple[tuple[str, str, int, str, tuple[str, ...]], ...] = (
    ("fluid.stored_presence_numeric.preview", "fluid.table_presence.pvto", 1, "mandatory", ("alternate_pvt_family", "phase_absent")),
    ("fluid.stored_presence_numeric.preview", "fluid.table_presence.pvdo", 1, "mandatory", ("alternate_pvt_family", "phase_absent")),
    ("fluid.stored_presence_numeric.preview", "fluid.table_presence.pvtg", 1, "mandatory", ("alternate_pvt_family", "phase_absent")),
    ("fluid.stored_presence_numeric.preview", "fluid.table_presence.pvdg", 1, "mandatory", ("alternate_pvt_family", "phase_absent")),
    ("fluid.stored_presence_numeric.preview", "fluid.table_presence.pvtw", 1, "mandatory", ("phase_absent",)),
    ("fluid.stored_presence_numeric.preview", "fluid.table_presence.density", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvto.rs", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvto.pressure", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvto.bo", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvto.mu_o", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvdo.pressure", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvdo.bo", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvdo.mu_o", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvdg.pressure", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvdg.bg", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvdg.mu_g", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtg.pressure", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtg.rv", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtg.bg", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtg.mu_g", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtw.p_ref", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtw.bw", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtw.cw", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtw.mu_w", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pvtw.viscosibility", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.density.oil", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.density.water", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.density.gas", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.rsvd.depth", 1, "mandatory", ("no_stored_optional_rows",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.rsvd.rs", 1, "mandatory", ("no_stored_optional_rows",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pbvd.depth", 1, "mandatory", ("no_stored_optional_rows",)),
    ("fluid.stored_presence_numeric.preview", "fluid.numeric.pbvd.pb", 1, "mandatory", ("no_stored_optional_rows",)),
    ("fluid.stored_presence_numeric.preview", "fluid.header.phase_declaration", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.header.phase_switches", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.header.model_type", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.header.pvt_family", 1, "mandatory", ()),
    ("fluid.stored_presence_numeric.preview", "fluid.header.candidate_usage", 1, "mandatory", ()),
    ("fluid.stored_curves.preview", "fluid.curve.pvto.saturated_count", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvto.saturated_lowest_pressure", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvto.undersaturated_bo", 2, "mandatory", ("no_undersaturated_interval_in_valid_nonhighest_branch", "table_not_required")),
    ("fluid.stored_curves.preview", "fluid.curve.pvto.undersaturated_mu", 2, "material", ("no_undersaturated_interval_in_valid_nonhighest_branch", "table_not_required")),
    ("fluid.stored_curves.preview", "fluid.curve.pvto.saturated_pressure", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvto.saturated_bo", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvto.highest_rs_rows", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvdo.minimum_rows", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvdo.fvf_decreasing", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvdo.viscosity_increasing", 1, "material", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvdg.minimum_rows", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvdg.fvf_decreasing", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_curves.preview", "fluid.curve.pvdg.viscosity_increasing", 1, "material", ("table_not_required",)),
    ("fluid.stored_region_depth.preview", "fluid.region.contiguous", 1, "mandatory", ()),
    ("fluid.stored_region_depth.preview", "fluid.region.pvto.coverage", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_region_depth.preview", "fluid.region.pvdo.coverage", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_region_depth.preview", "fluid.region.pvdg.coverage", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_region_depth.preview", "fluid.region.pvtg.coverage", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_region_depth.preview", "fluid.region.pvtw.coverage", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_region_depth.preview", "fluid.region.density.coverage", 1, "mandatory", ()),
    ("fluid.stored_region_depth.preview", "fluid.depth.rsvd_pbvd_exclusive", 1, "mandatory", ("both_optional_profiles_absent",)),
    ("fluid.stored_region_depth.preview", "fluid.depth.rsvd_range", 1, "material", ("optional_profile_absent",)),
    ("fluid.stored_region_depth.preview", "fluid.depth.pbvd_range", 1, "mandatory", ("optional_profile_absent",)),
    ("fluid.stored_pvtg_structure.preview", "fluid.pvtg.saturated_count", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_pvtg_structure.preview", "fluid.pvtg.saturated_max_rv", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_pvtg_structure.preview", "fluid.pvtg.minimum_pressure_groups", 1, "mandatory", ("table_not_required",)),
    ("fluid.stored_plausibility.preview", "fluid.plausibility.pvtw.bw", 1, "material", ("table_not_required",)),
    ("fluid.stored_plausibility.preview", "fluid.plausibility.pvtw.mu_w", 1, "material", ("table_not_required",)),
    ("fluid.stored_plausibility.preview", "fluid.plausibility.density.oil", 1, "material", ()),
    ("fluid.stored_plausibility.preview", "fluid.plausibility.density.water", 1, "material", ()),
    ("fluid.stored_plausibility.preview", "fluid.plausibility.density.gas", 1, "material", ()),
    ("fluid.captured_lab_fit_diagnostic.preview", "fluid.lab_match.cce.relative_volume", 1, "advisory", ()),
    ("fluid.captured_lab_fit_diagnostic.preview", "fluid.lab_match.dl.bo", 1, "advisory", ()),
    ("fluid.captured_lab_fit_diagnostic.preview", "fluid.lab_match.dl.rs", 1, "advisory", ()),
    ("fluid.captured_lab_fit_diagnostic.preview", "fluid.lab_match.dl.oil_density", 1, "advisory", ()),
    ("fluid.captured_lab_fit_diagnostic.preview", "fluid.lab_match.viscosity.mu_o", 1, "advisory", ()),
)

APPROVED_FLUID_POLICY_V1 = ApprovedFluidPolicy(
    schema=POLICY_SCHEMA,
    policy_id=APPROVED_POLICY_ID,
    version=APPROVED_POLICY_VERSION,
    owner_decision_ref=OWNER_DECISION_REF,
    route_profile=APPROVED_DIRECT_IMPORT_ROUTE,
    d4_lab_dispositions=APPROVED_D4_LAB_DISPOSITIONS,
    rules=tuple(ApprovedRuleDefinition(*spec) for spec in _APPROVED_RULE_SPECS_V1),
)

# Pinned canonical SHA-256 of APPROVED_FLUID_POLICY_V1 (updated only under explicit owner policy revision)
APPROVED_POLICY_V1_SHA256 = "50ab20ede72cf2b281020881e86f1856075567701ef2c0f70c823336de71ae8a"

_PINNED_REGISTRY: dict[tuple[str, int], tuple[ApprovedFluidPolicy, str]] = {
    (APPROVED_POLICY_ID, APPROVED_POLICY_VERSION): (APPROVED_FLUID_POLICY_V1, APPROVED_POLICY_V1_SHA256),
}


def get_approved_policy(
    policy_id: str,
    version: int,
    *,
    expected_sha256: str | None = None,
) -> ApprovedFluidPolicy:
    """Return a Core-pinned approved policy artifact; refuse draft, unknown, or tampered policies."""
    if not isinstance(policy_id, str) or type(version) is not int:
        raise ApprovedPolicyError("policy_id must be str and version must be int")
    entry = _PINNED_REGISTRY.get((policy_id, version))
    if entry is None:
        raise ApprovedPolicyError(f"unapproved or unknown fluid policy: {policy_id!r} v{version}")
    policy, pinned_sha = entry
    actual_sha = policy.sha256
    if actual_sha != pinned_sha:
        raise ApprovedPolicyError("pinned approved fluid policy digest mismatch")
    if expected_sha256 is not None:
        if not _is_sha256(expected_sha256) or expected_sha256 != pinned_sha:
            raise ApprovedPolicyError("caller expected_sha256 does not match pinned approved policy")
    return policy


def _verify_pinned_policy(policy: ApprovedFluidPolicy) -> str:
    if not isinstance(policy, ApprovedFluidPolicy):
        raise ApprovedPolicyError("expected an ApprovedFluidPolicy instance")
    entry = _PINNED_REGISTRY.get((policy.policy_id, policy.version))
    if entry is None:
        raise ApprovedPolicyError(f"policy {policy.policy_id!r} v{policy.version} is not an approved policy")
    pinned_policy, pinned_sha = entry
    if policy.sha256 != pinned_sha or pinned_policy.sha256 != pinned_sha:
        raise ApprovedPolicyError("policy artifact does not match Core-pinned approved digest")
    return pinned_sha


@dataclass(frozen=True)
class RouteContext:
    origin: str
    unit_system: str
    model_type: str
    phases: tuple[str, ...]
    has_disgas: int
    has_vapoil: int
    populated_tables: tuple[str, ...]
    immutable_source_captured: bool


@dataclass(frozen=True)
class ExpectedRuleInstance:
    scope: str
    base_rule_id: str
    instance_id: str

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.scope, self.base_rule_id, self.instance_id)


@dataclass(frozen=True)
class ObservedRuleEvaluation:
    scope: str
    base_rule_id: str
    instance_id: str
    rule_version: int
    applicability: str
    result: str
    finding_sha256: str
    evidence_sha256s: tuple[str, ...] = ()
    na_reason: str | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.scope, self.base_rule_id, self.instance_id)


@dataclass(frozen=True)
class MaterialWarningAck:
    scope: str
    base_rule_id: str
    instance_id: str
    finding_sha256: str
    justification: str
    acknowledged: bool

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.scope, self.base_rule_id, self.instance_id)


@dataclass(frozen=True)
class PolicyBlocker:
    code: str
    scope: str | None = None
    base_rule_id: str | None = None
    instance_id: str | None = None
    detail: str | None = None

    @property
    def sort_key(self) -> tuple[str, str, str, str, str]:
        return (
            self.code,
            self.scope or "",
            self.base_rule_id or "",
            self.instance_id or "",
            self.detail or "",
        )


@dataclass(frozen=True)
class PolicyEvaluationResult:
    schema: str
    policy_id: str
    policy_version: int
    policy_sha256: str
    policy_satisfied: bool
    blockers: tuple[PolicyBlocker, ...]
    acknowledged_material_warnings: tuple[str, ...]
    advisory_findings: tuple[str, ...]
    evaluation_sha256: str
    # Pure policy satisfaction NEVER authorizes engineering acceptance on its own.
    acceptance_enabled: bool = field(default=False, init=False)
    engineering_acceptance: str = field(default="not_evaluated", init=False)


def _check_route(policy: ApprovedFluidPolicy, route: RouteContext) -> list[PolicyBlocker]:
    if not isinstance(route, RouteContext):
        raise ApprovedPolicyError("route must be a RouteContext")
    cfg = policy.route_profile
    blockers: list[PolicyBlocker] = []
    if route.origin != cfg["origin"]:
        blockers.append(PolicyBlocker("route:origin_not_approved", detail=str(route.origin)))
    if route.unit_system not in cfg["allowed_units"]:
        blockers.append(PolicyBlocker("route:unsupported_unit_system", detail=str(route.unit_system)))
    if route.model_type != cfg["model_type"]:
        blockers.append(PolicyBlocker("route:unsupported_model_type", detail=str(route.model_type)))
    phase_set = {p.upper() for p in route.phases}
    if not (set(cfg["required_phases"]) <= phase_set):
        blockers.append(PolicyBlocker("route:missing_required_phases"))
    allowed_phases = set(cfg["required_phases"]) | set(cfg["optional_phases"])
    if phase_set - allowed_phases:
        blockers.append(PolicyBlocker("route:unsupported_phases"))
    if route.has_disgas != cfg["has_disgas"]:
        blockers.append(PolicyBlocker("route:disgas_not_enabled"))
    if route.has_vapoil != cfg["has_vapoil"]:
        blockers.append(PolicyBlocker("route:vapoil_not_supported"))

    pop = {t.lower() for t in route.populated_tables}
    has_water = "WATER" in phase_set
    for forbidden in cfg["forbidden_tables"]:
        if forbidden in pop:
            blockers.append(PolicyBlocker("route:forbidden_table_populated", detail=forbidden))
    water_tbl = cfg["water_required_table"]
    if has_water and water_tbl not in pop:
        blockers.append(PolicyBlocker("route:missing_required_table", detail=water_tbl))
    if not has_water and water_tbl in pop:
        blockers.append(PolicyBlocker("route:undeclared_phase_table_populated", detail=water_tbl))
    for req in cfg["required_tables"]:
        if req not in pop:
            blockers.append(PolicyBlocker("route:missing_required_table", detail=req))
    if cfg["require_immutable_source_capture"] and route.immutable_source_captured is not True:
        blockers.append(PolicyBlocker("route:immutable_source_not_captured"))
    return blockers


def evaluate_approved_fluid_policy(
    policy: ApprovedFluidPolicy,
    route: RouteContext,
    expected_instances: tuple[ExpectedRuleInstance, ...],
    observations: tuple[ObservedRuleEvaluation, ...],
    acknowledgments: tuple[MaterialWarningAck, ...] = (),
) -> PolicyEvaluationResult:
    """Pure, deterministic evaluation against a Core-pinned approved fluid policy.

    Fails closed on unapproved/tampered policy, out-of-profile route, missing,
    extra, duplicate, or version-mismatched instances, invalid N/A proofs,
    missing/malformed evidence, mandatory failures (never waivable), and
    missing, mismatched, or extraneous material-warning acknowledgments.
    """
    pinned_sha = _verify_pinned_policy(policy)
    if type(expected_instances) is not tuple or any(not isinstance(x, ExpectedRuleInstance) for x in expected_instances):
        raise ApprovedPolicyError("expected_instances must be a tuple of ExpectedRuleInstance")
    if type(observations) is not tuple or any(not isinstance(x, ObservedRuleEvaluation) for x in observations):
        raise ApprovedPolicyError("observations must be a tuple of ObservedRuleEvaluation")
    if type(acknowledgments) is not tuple or any(not isinstance(x, MaterialWarningAck) for x in acknowledgments):
        raise ApprovedPolicyError("acknowledgments must be a tuple of MaterialWarningAck")

    rule_map = policy.rule_map()
    blockers: list[PolicyBlocker] = _check_route(policy, route)
    acknowledged_findings: list[str] = []
    advisory_findings: list[str] = []

    if not expected_instances:
        blockers.append(PolicyBlocker("empty_expected_population"))

    expected_keys: set[tuple[str, str, str]] = set()
    for exp in expected_instances:
        if (exp.scope, exp.base_rule_id) not in rule_map:
            blockers.append(PolicyBlocker("unknown_expected_rule", exp.scope, exp.base_rule_id, exp.instance_id))
            continue
        if exp.key in expected_keys:
            blockers.append(PolicyBlocker("duplicate_expected_instance", exp.scope, exp.base_rule_id, exp.instance_id))
        expected_keys.add(exp.key)

    obs_by_key: dict[tuple[str, str, str], ObservedRuleEvaluation] = {}
    for obs in observations:
        if (obs.scope, obs.base_rule_id) not in rule_map:
            blockers.append(PolicyBlocker("unknown_observed_rule", obs.scope, obs.base_rule_id, obs.instance_id))
            continue
        if obs.key in obs_by_key:
            blockers.append(PolicyBlocker("duplicate_observed_instance", obs.scope, obs.base_rule_id, obs.instance_id))
            continue
        obs_by_key[obs.key] = obs

    ack_by_key: dict[tuple[str, str, str], MaterialWarningAck] = {}
    for ack in acknowledgments:
        if ack.key in ack_by_key:
            blockers.append(PolicyBlocker("duplicate_acknowledgment", ack.scope, ack.base_rule_id, ack.instance_id))
            continue
        ack_by_key[ack.key] = ack

    for missing in sorted(expected_keys - set(obs_by_key)):
        blockers.append(PolicyBlocker("missing_instance", *missing))
    for extra in sorted(set(obs_by_key) - expected_keys):
        blockers.append(PolicyBlocker("extra_instance", *extra))

    consumed_ack_keys: set[tuple[str, str, str]] = set()

    for key in sorted(expected_keys & set(obs_by_key)):
        obs = obs_by_key[key]
        spec = rule_map[(obs.scope, obs.base_rule_id)]

        if type(obs.rule_version) is not int or obs.rule_version != spec.version:
            blockers.append(
                PolicyBlocker("rule_version_mismatch", obs.scope, obs.base_rule_id, obs.instance_id,
                              f"expected v{spec.version}, got {obs.rule_version!r}")
            )
            continue

        if obs.applicability not in _VALID_APPLICABILITY:
            blockers.append(PolicyBlocker("invalid_applicability", obs.scope, obs.base_rule_id, obs.instance_id))
            continue
        if obs.result not in _VALID_RESULTS:
            blockers.append(PolicyBlocker("invalid_result", obs.scope, obs.base_rule_id, obs.instance_id))
            continue
        if not _is_sha256(obs.finding_sha256):
            blockers.append(PolicyBlocker("invalid_finding_sha256", obs.scope, obs.base_rule_id, obs.instance_id))
            continue

        if obs.applicability == "unknown":
            if spec.severity in ("mandatory", "material"):
                blockers.append(PolicyBlocker("unknown_applicability", obs.scope, obs.base_rule_id, obs.instance_id))
            continue

        if obs.applicability == "not_applicable":
            if obs.na_reason is None or obs.na_reason not in spec.na_reasons:
                blockers.append(
                    PolicyBlocker("invalid_na_reason", obs.scope, obs.base_rule_id, obs.instance_id,
                                  str(obs.na_reason))
                )
            if obs.result != "not_evaluated":
                blockers.append(PolicyBlocker("inconsistent_na_result", obs.scope, obs.base_rule_id, obs.instance_id))
            continue

        # obs.applicability == "applicable"
        if obs.result in ("pass", "fail"):
            if (
                type(obs.evidence_sha256s) is not tuple
                or not obs.evidence_sha256s
                or any(not _is_sha256(h) for h in obs.evidence_sha256s)
            ):
                blockers.append(PolicyBlocker("missing_or_invalid_evidence", obs.scope, obs.base_rule_id, obs.instance_id))
                continue

        if spec.severity == "mandatory":
            if obs.result == "fail":
                blockers.append(PolicyBlocker("mandatory_failure", obs.scope, obs.base_rule_id, obs.instance_id))
            elif obs.result == "not_evaluated":
                blockers.append(PolicyBlocker("mandatory_not_evaluated", obs.scope, obs.base_rule_id, obs.instance_id))
        elif spec.severity == "material":
            if obs.result == "not_evaluated":
                blockers.append(PolicyBlocker("material_not_evaluated", obs.scope, obs.base_rule_id, obs.instance_id))
            elif obs.result == "fail":
                ack = ack_by_key.get(key)
                if ack is None:
                    blockers.append(
                        PolicyBlocker("material_warning_unacknowledged", obs.scope, obs.base_rule_id, obs.instance_id)
                    )
                else:
                    consumed_ack_keys.add(key)
                    if ack.finding_sha256 != obs.finding_sha256:
                        blockers.append(
                            PolicyBlocker("acknowledgment_finding_mismatch", obs.scope, obs.base_rule_id, obs.instance_id)
                        )
                    elif ack.acknowledged is not True or not isinstance(ack.justification, str) or not ack.justification.strip():
                        blockers.append(
                            PolicyBlocker("invalid_acknowledgment", obs.scope, obs.base_rule_id, obs.instance_id)
                        )
                    else:
                        acknowledged_findings.append(obs.finding_sha256)
        else:  # advisory
            advisory_findings.append(obs.finding_sha256)

    for unused_key in sorted(set(ack_by_key) - consumed_ack_keys):
        blockers.append(PolicyBlocker("unexpected_acknowledgment", *unused_key))

    sorted_blockers = tuple(sorted(blockers, key=lambda b: b.sort_key))
    sorted_acks = tuple(sorted(acknowledged_findings))
    sorted_advisories = tuple(sorted(advisory_findings))
    policy_satisfied = len(sorted_blockers) == 0

    eval_payload = {
        "schema": EVALUATION_SCHEMA,
        "policy_id": policy.policy_id,
        "policy_version": policy.version,
        "policy_sha256": pinned_sha,
        "policy_satisfied": policy_satisfied,
        "blockers": [asdict(b) for b in sorted_blockers],
        "acknowledged_material_warnings": list(sorted_acks),
        "advisory_findings": list(sorted_advisories),
    }

    return PolicyEvaluationResult(
        schema=EVALUATION_SCHEMA,
        policy_id=policy.policy_id,
        policy_version=policy.version,
        policy_sha256=pinned_sha,
        policy_satisfied=policy_satisfied,
        blockers=sorted_blockers,
        acknowledged_material_warnings=sorted_acks,
        advisory_findings=sorted_advisories,
        evaluation_sha256=_canonical_sha256(eval_payload),
    )
