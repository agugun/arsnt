"""Read-only consolidation of draft fluid policy previews (#570).

Association checks are not source authentication, engineering verification or
acceptance. Missing scopes are not N/A; even all six recorded scopes are not a
complete approved engineering catalog. No acknowledgments or approval API.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re

from ..core import qc_policy as qc
from .fluid_policy_preview import FluidPolicyPreview, _bytes, _sha


@dataclass(frozen=True)
class ScopeSpec:
    scope: str
    schema: str
    source_prefix: str


# Version 1 producer contracts. Declare pending producers without importing
# their modules so that missing captures remain explicit during rollout.
SCOPES = (
    ScopeSpec("fluid.stored_presence_numeric.preview", "arsnt.fluid_stored_policy_preview.v1",
              "fluid-preview:"),
    ScopeSpec("fluid.stored_curves.preview", "arsnt.fluid_curve_policy_preview.v1",
              "fluid-curve-preview:"),
    ScopeSpec("fluid.stored_region_depth.preview", "arsnt.fluid_region_depth_policy_preview.v1",
              "fluid-region-depth-preview:"),
    ScopeSpec("fluid.stored_pvtg_structure.preview", "arsnt.fluid_pvtg_policy_preview.v1",
              "fluid-pvtg-preview:"),
    ScopeSpec("fluid.stored_plausibility.preview", "arsnt.fluid_plausibility_policy_preview.v1",
              "fluid-plausibility-preview:"),
    ScopeSpec("fluid.captured_lab_fit_diagnostic.preview", "arsnt.fluid_lab_policy_preview.v1",
              "fluid-lab-preview:"),
)


@dataclass(frozen=True)
class ReviewFinding:
    rule: qc.RuleSpec
    assessment: qc.Assessment
    evidence: tuple[qc.EvidenceRef, ...]


@dataclass(frozen=True)
class ScopeReview:
    scope: str
    capture_state: str
    run_sha256: str | None = None
    snapshot_sha256: str | None = None
    catalog_sha256: str | None = None
    profile_sha256: str | None = None
    evidence_sha256: str | None = None
    dependencies_sha256: str | None = None
    run_execution: str | None = None
    run_blocker: str | None = None
    findings: tuple[ReviewFinding, ...] = ()


@dataclass(frozen=True)
class ReviewInventory:
    version_id: int
    review_id: str
    revision_sha256: str
    scopes: tuple[ScopeReview, ...]
    schema: str = field(default="arsnt.fluid_review_inventory.v1", init=False)
    engineering_acceptance: str = field(default="not_evaluated", init=False)

    @property
    def sha256(self) -> str:
        return _sha(_bytes(asdict(self)))


def _resolve_anchor(document, anchor: str) -> None:
    """Validate non-root JSON Pointers; array indices must be canonical."""
    if not anchor.startswith("/"):
        raise qc.PolicyError("evidence anchor is not a JSON Pointer")
    value = document
    for token in anchor[1:].split("/"):
        if re.search(r"~(?![01])", token):
            raise qc.PolicyError("invalid evidence pointer escape")
        key = token.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(value, dict):
                value = value[key]
            elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", key):
                value = value[int(key)]
            else:
                raise qc.PolicyError("unresolved evidence anchor")
        except (KeyError, IndexError, ValueError) as exc:
            raise qc.PolicyError("unresolved evidence anchor") from exc


def _scope_review(spec, preview, version_id, review_id, revision_sha256):
    snapshot = preview.snapshot
    run = snapshot.run
    identity = run.identity
    if (identity.subject_id != f"fluid:{version_id}" or identity.run_id != review_id
            or identity.revision_sha256 != revision_sha256):
        raise qc.PolicyError("preview subject, review ID or revision does not match")
    if type(preview.evidence_bytes) is not bytes or _sha(preview.evidence_bytes) != preview.evidence_sha256:
        raise qc.PolicyError("preview evidence digest mismatch")
    try:
        doc = json.loads(preview.evidence_bytes)
        if not isinstance(doc, dict) or _bytes(doc) != preview.evidence_bytes:
            raise qc.PolicyError("noncanonical preview evidence")
        if doc["schema"] != spec.schema:
            raise qc.PolicyError("unexpected preview evidence schema")
        if (type(doc["revision"]["id"]) is not int or doc["revision"]["id"] != version_id
                or doc["stored_source_fingerprint"]["sha256"] != revision_sha256):
            raise qc.PolicyError("preview evidence revision mismatch")
        manifest = doc["dependencies"]
        if (manifest["scope"] != spec.scope or
                _sha(_bytes(manifest)) != identity.dependencies_sha256):
            raise qc.PolicyError("preview dependency manifest mismatch")
    except qc.PolicyError:
        raise
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise qc.PolicyError("malformed preview evidence") from exc
    for obs in run.observations:
        for ref in obs.evidence:
            if ref.source != f"{spec.source_prefix}{version_id}" or ref.sha256 != preview.evidence_sha256:
                raise qc.PolicyError("preview evidence reference mismatch")
            _resolve_anchor(doc, ref.anchor)
    # Intentionally never expose the scoped eligibility verdict as acceptance.
    evaluation = qc.evaluate(snapshot.catalog, snapshot.profile, identity, run)
    rules = {rule.rule_id: rule for rule in snapshot.catalog.rules}
    observations = {obs.rule_id: obs for obs in run.observations}
    findings = tuple(ReviewFinding(rules[f.rule_id], f,
                                   observations[f.rule_id].evidence if f.rule_id in observations else ())
                     for f in evaluation.findings)
    incomplete = evaluation.run_blocker or any(f.assessment.blocker == "missing_rule_record" for f in findings)
    return ScopeReview(spec.scope, "incomplete" if incomplete else "recorded",
                       identity.sha256, run.sha256, snapshot.catalog.sha256, snapshot.profile.sha256,
                       preview.evidence_sha256, identity.dependencies_sha256, run.execution,
                       evaluation.run_blocker, findings)


def build_review_inventory(version_id: int, review_id: str, expected_revision_sha256: str,
                           previews: tuple[FluidPolicyPreview, ...]) -> ReviewInventory:
    """Aggregate explicitly captured previews in stable scope order.

    The caller provides the expected revision fingerprint and review ID; this
    function does not recapture or check freshness of any underlying source.
    Recorded means a complete rule record, not successful engineering QC.
    """
    qc._version(version_id, "fluid revision ID")
    qc._text(review_id, "review ID")
    qc._sha(expected_revision_sha256, "expected revision fingerprint")
    qc._items(previews, FluidPolicyPreview, "previews")
    expected = {spec.scope: spec for spec in SCOPES}
    supplied = {}
    for preview in previews:
        scope = preview.snapshot.run.identity.scope
        if scope not in expected or scope in supplied:
            raise qc.PolicyError("unknown or duplicate preview scope")
        supplied[scope] = _scope_review(expected[scope], preview, version_id, review_id,
                                        expected_revision_sha256)
    scopes = tuple(supplied.get(spec.scope, ScopeReview(spec.scope, "missing")) for spec in SCOPES)
    return ReviewInventory(version_id, review_id, expected_revision_sha256, scopes)
