"""Versioned engineering QA/QC eligibility primitives (#451).

Pure Core domain logic, deliberately not an approval API. A trusted Core producer
must supply the applicable catalog, current run identity and observed results;
an authorized future decision service must authenticate any acknowledger.
Digests bind supplied identities but do not verify the underlying files or
establish engineering truth. No production catalog or numeric criterion is
defined here, and existing validator/reviewer behavior is untouched.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass


CATEGORIES = ("physical", "structural", "engineering_comparison", "diagnostic")
SEVERITIES = ("mandatory", "material", "advisory")
EXECUTION = ("pending", "running", "complete", "interrupted", "error")
APPLICABILITY = ("applicable", "not_applicable", "unknown")
RESULTS = ("pass", "fail", "not_evaluated")


class PolicyError(ValueError):
    """Malformed, stale or inconsistent policy evidence: never an eligible result."""


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise PolicyError(f"{label} must be nonblank text")


def _choice(value, choices, label):
    if value not in choices:
        raise PolicyError(f"invalid {label}: {value!r}")


def _version(value, label):
    if type(value) is not int or value < 1:
        raise PolicyError(f"{label} must be a positive integer")


def _sha(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise PolicyError(f"{label} must be a lowercase SHA-256")


def _items(items, kind, label):
    # Do not retain mutable lists in frozen records or silently normalize invalid data.
    if type(items) is not tuple or any(not isinstance(item, kind) for item in items):
        raise PolicyError(f"{label} must be a tuple of {kind.__name__}")


def _unique(items, label):
    if len(set(items)) != len(items):
        raise PolicyError(f"duplicate {label}")


def _digest(domain: str, record) -> str:
    """Domain-separated canonical JSON, schema 1; incompatible encoding changes need a new schema."""
    payload = json.dumps({"domain": domain, "schema": 1, "record": asdict(record)},
                         ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class RuleSpec:
    rule_id: str
    version: int
    category: str
    severity: str
    description: str
    source: str
    applicability_description: str
    na_reasons: tuple[str, ...] = ()
    materiality_configurable: bool = False

    def __post_init__(self):
        for field in ("rule_id", "description", "source", "applicability_description"):
            _text(getattr(self, field), field)
        _version(self.version, "rule version")
        _choice(self.category, CATEGORIES, "category")
        _choice(self.severity, SEVERITIES, "severity")
        _items(self.na_reasons, str, "N/A reasons")
        for reason in self.na_reasons:
            _text(reason, "N/A reason")
        _unique(self.na_reasons, "N/A reason")
        if type(self.materiality_configurable) is not bool:
            raise PolicyError("materiality_configurable must be a boolean")
        if self.severity == "mandatory" and self.materiality_configurable:
            raise PolicyError("mandatory rules cannot have configurable materiality")
        object.__setattr__(self, "na_reasons", tuple(sorted(self.na_reasons)))


@dataclass(frozen=True)
class RuleCatalog:
    catalog_id: str
    version: int
    scope: str
    rules: tuple[RuleSpec, ...]

    def __post_init__(self):
        _text(self.catalog_id, "catalog ID")
        _version(self.version, "catalog version")
        _text(self.scope, "scope")
        _items(self.rules, RuleSpec, "rules")
        if not self.rules:
            raise PolicyError("a catalog must enumerate its expected rules")
        _unique([rule.rule_id for rule in self.rules], "rule ID")
        object.__setattr__(self, "rules", tuple(sorted(self.rules, key=lambda rule: rule.rule_id)))

    @property
    def sha256(self) -> str:
        return _digest("arsnt.qc.catalog", self)


@dataclass(frozen=True)
class MaterialityOverride:
    rule_id: str
    severity: str
    justification: str

    def __post_init__(self):
        _text(self.rule_id, "override rule ID")
        _choice(self.severity, ("material", "advisory"), "override severity")
        _text(self.justification, "override justification")


@dataclass(frozen=True)
class RuleProfile:
    profile_id: str
    version: int
    catalog_sha256: str
    author: str
    rationale: str
    overrides: tuple[MaterialityOverride, ...] = ()

    def __post_init__(self):
        for field in ("profile_id", "author", "rationale"):
            _text(getattr(self, field), field)
        _version(self.version, "profile version")
        _sha(self.catalog_sha256, "catalog identity")
        _items(self.overrides, MaterialityOverride, "overrides")
        _unique([override.rule_id for override in self.overrides], "profile override")
        object.__setattr__(self, "overrides", tuple(sorted(self.overrides, key=lambda override: override.rule_id)))

    @property
    def sha256(self) -> str:
        return _digest("arsnt.qc.profile", self)


def effective_severities(catalog: RuleCatalog, profile: RuleProfile) -> dict[str, str]:
    if profile.catalog_sha256 != catalog.sha256:
        raise PolicyError("profile does not reference this exact catalog")
    rules = {rule.rule_id: rule for rule in catalog.rules}
    result = {rule.rule_id: rule.severity for rule in catalog.rules}
    for override in profile.overrides:
        rule = rules.get(override.rule_id)
        if rule is None:
            raise PolicyError(f"unknown profile rule {override.rule_id}")
        if rule.severity == "mandatory" or not rule.materiality_configurable:
            raise PolicyError(f"rule {rule.rule_id} does not permit a materiality override")
        result[rule.rule_id] = override.severity
    return result


@dataclass(frozen=True)
class EvidenceRef:
    source: str           # stable Core-assigned record/manifest identity
    sha256: str           # content digest verified by the producer, not by this evaluator
    anchor: str           # exact row / property / cell / curve / applicability record

    def __post_init__(self):
        _text(self.source, "evidence source")
        _sha(self.sha256, "evidence content digest")
        _text(self.anchor, "evidence anchor")


@dataclass(frozen=True)
class RunIdentity:
    run_id: str
    scope: str
    subject_id: str
    revision_sha256: str
    dependencies_sha256: str
    profile_sha256: str

    def __post_init__(self):
        for field in ("run_id", "scope", "subject_id"):
            _text(getattr(self, field), field)
        for field in ("revision_sha256", "dependencies_sha256", "profile_sha256"):
            _sha(getattr(self, field), field)

    @property
    def sha256(self) -> str:
        return _digest("arsnt.qc.run", self)


@dataclass(frozen=True)
class RuleObservation:
    run_sha256: str
    rule_id: str
    rule_version: int
    applicability: str
    execution: str
    result: str
    reason: str = ""
    evidence: tuple[EvidenceRef, ...] = ()

    def __post_init__(self):
        _sha(self.run_sha256, "run identity")
        _text(self.rule_id, "rule ID")
        _version(self.rule_version, "rule version")
        _choice(self.applicability, APPLICABILITY, "applicability")
        _choice(self.execution, EXECUTION, "execution state")
        _choice(self.result, RESULTS, "result")
        if not isinstance(self.reason, str):
            raise PolicyError("reason must be text")
        _items(self.evidence, EvidenceRef, "evidence")
        _unique([(ref.source, ref.anchor) for ref in self.evidence], "evidence anchor within source")
        object.__setattr__(self, "evidence",
                           tuple(sorted(self.evidence, key=lambda ref: (ref.source, ref.anchor, ref.sha256))))
        if self.result != "not_evaluated":
            if self.applicability != "applicable" or self.execution != "complete":
                raise PolicyError("a pass/fail must be applicable and complete")
            if not self.evidence:
                raise PolicyError("a pass/fail needs evidence")
        else:
            _text(self.reason, "not evaluated reason")
        if self.applicability == "not_applicable":
            if self.execution != "complete" or not self.evidence:
                raise PolicyError("N/A needs a completed applicability determination and evidence")

    @property
    def sha256(self) -> str:
        # The observation's run binds the exact profile and hence the effective severity.
        return _digest("arsnt.qc.finding", self)


@dataclass(frozen=True)
class QCRun:
    identity: RunIdentity
    execution: str
    observations: tuple[RuleObservation, ...]

    def __post_init__(self):
        if not isinstance(self.identity, RunIdentity):
            raise PolicyError("run needs a RunIdentity")
        _choice(self.execution, EXECUTION, "run execution state")
        _items(self.observations, RuleObservation, "observations")
        _unique([obs.rule_id for obs in self.observations], "observed rule ID")
        object.__setattr__(self, "observations", tuple(sorted(self.observations, key=lambda obs: obs.rule_id)))

    @property
    def sha256(self) -> str:
        """Digest of the whole recorded snapshot, including execution and all observations."""
        return _digest("arsnt.qc.run_snapshot", self)


@dataclass(frozen=True)
class WarningAcknowledgment:
    finding_sha256: str
    reviewer: str
    justification: str
    acknowledged: bool

    def __post_init__(self):
        _sha(self.finding_sha256, "acknowledged finding")
        _text(self.reviewer, "reviewer")
        _text(self.justification, "warning justification")
        if self.acknowledged is not True:
            raise PolicyError("warning requires explicit acknowledgment")

    @property
    def sha256(self) -> str:
        return _digest("arsnt.qc.warning_acknowledgment", self)


@dataclass(frozen=True)
class Assessment:
    rule_id: str
    rule_version: int
    category: str
    severity: str
    applicability: str | None
    execution: str | None
    result: str | None
    outcome: str
    reason: str
    finding_sha256: str | None
    acknowledged: bool
    acknowledgment_sha256: str | None
    blocker: str | None


@dataclass(frozen=True)
class Eligibility:
    run_sha256: str
    snapshot_sha256: str
    run_execution: str
    findings: tuple[Assessment, ...]
    run_blocker: str | None

    @property
    def eligible(self) -> bool:
        return self.run_blocker is None and all(f.blocker is None for f in self.findings)


def evaluate(catalog: RuleCatalog, profile: RuleProfile, expected: RunIdentity, run: QCRun,
             acknowledgments: tuple[WarningAcknowledgment, ...] = ()) -> Eligibility:
    """Evaluate an exact trusted Core snapshot against the current expected identity.

    PolicyError is a refusal, not a successful or partially evaluated verdict.
    A missing observation is an incomplete record even for an optional rule; a
    producer must explicitly record optional unavailability with a reason.
    This function does not authenticate actors, persist, or approve anything.
    """
    severities = effective_severities(catalog, profile)
    if expected.scope != catalog.scope or expected.profile_sha256 != profile.sha256:
        raise PolicyError("expected run scope/profile doesn't match the policy")
    if run.identity != expected:
        raise PolicyError("stale or different QC run identity")
    run_sha = expected.sha256
    rules = {rule.rule_id: rule for rule in catalog.rules}
    observations = {obs.rule_id: obs for obs in run.observations}
    sources = {}
    for obs in run.observations:
        rule = rules.get(obs.rule_id)
        if rule is None or obs.rule_version != rule.version or obs.run_sha256 != run_sha:
            raise PolicyError(f"unknown or stale observation for {obs.rule_id}")
        if obs.applicability == "not_applicable" and obs.reason not in rule.na_reasons:
            raise PolicyError(f"undeclared N/A reason for {obs.rule_id}")
        if run.execution == "complete" and obs.execution in ("pending", "running"):
            raise PolicyError(f"completed run has unfinished observation {obs.rule_id}")
        for ref in obs.evidence:
            if sources.setdefault(ref.source, ref.sha256) != ref.sha256:
                raise PolicyError(f"conflicting content identity for evidence source {ref.source}")

    _items(acknowledgments, WarningAcknowledgment, "acknowledgments")
    _unique([ack.finding_sha256 for ack in acknowledgments], "warning acknowledgment")
    material = {obs.sha256 for obs in run.observations
                if obs.result == "fail" and severities[obs.rule_id] == "material"}
    acknowledged = {ack.finding_sha256: ack for ack in acknowledgments}
    if not acknowledged.keys() <= material:
        raise PolicyError("acknowledgment is stale or does not refer to a material warning in this run")

    assessments = []
    for rule in catalog.rules:
        severity = severities[rule.rule_id]
        obs = observations.get(rule.rule_id)
        if obs is None:
            assessments.append(Assessment(rule.rule_id, rule.version, rule.category, severity, None, None, None,
                                          "not_evaluated", "expected rule record missing",
                                          None, False, None, "missing_rule_record"))
            continue
        digest = obs.sha256
        acked = digest in acknowledged
        blocker = None
        if obs.applicability == "not_applicable":
            outcome = "not_applicable"
        elif obs.result == "not_evaluated":
            outcome = "not_evaluated"
            if severity == "mandatory":
                blocker = "mandatory_not_evaluated"
        elif obs.result == "pass":
            outcome = "pass"
        elif severity == "mandatory":
            outcome, blocker = "fail", "mandatory_failed"
        elif severity == "material":
            outcome = "material_warning"
            if not acked:
                blocker = "material_warning_unacknowledged"
        else:
            outcome = "advisory"
        assessments.append(Assessment(rule.rule_id, rule.version, rule.category, severity, obs.applicability,
                                      obs.execution, obs.result, outcome, obs.reason, digest, acked,
                                      acknowledged[digest].sha256 if acked else None, blocker))
    return Eligibility(run_sha, run.sha256, run.execution, tuple(assessments),
                       None if run.execution == "complete" else "qc_run_not_complete")
