"""Offline prototype canonical engineer decision request contract (#655).

Stage B prototype-only, standard-library-only canonical UTF-8 JSON parser and
serializer for an engineer decision request envelope.

Explicit non-goals and boundaries:
- Prototype-only domain and schema; not a production wire format or API.
- Validates request structure, strict typing/bounds, canonical UTF-8 JSON
  encoding, and internal target/scope/warning/evidence associations ONLY.
- Cannot prove warning completeness, evidence authenticity, role, challenge
  freshness, engineer identity, or engineering eligibility.
- Accepts NO actor, principal, credential, token, or proof fields and produces
  NO authority, eligibility, or approval result.
- No proof verifier/issuer, cryptographic scheme selection, clock/replay store,
  database access, live integration, CLI/MCP route, or production import path.
- Existing ``acceptance_enabled=False`` and all draft blockers remain untouched.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import re
from typing import Any
import unicodedata


PROTOTYPE_DOMAIN = "arsnt.prototype.engineer_decision_request.v0"
PROTOTYPE_SCHEMA_VERSION = 1

DECISION_PURPOSES = ("accept", "reject")
COMPONENT_KINDS = ("fluid", "geo", "res", "well")

# Prototype serialization bounds only — NOT proposed production expiry or policy decisions.
MAX_REQUEST_BYTES = 262_144
MAX_JSON_DEPTH = 16
MAX_SELECTIONS = 64
MAX_SCOPES_PER_SELECTION = 32
MAX_WARNINGS_PER_SELECTION = 128
MAX_EVIDENCE_PER_WARNING = 64
MAX_OPAQUE_ID_LEN = 128
MAX_COMMENT_LEN = 4096
MAX_INT_VALUE = (1 << 53) - 1
MAX_PROTOTYPE_TTL_SECONDS = 86_400

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_OPAQUE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

_FORBIDDEN_BIDI_AND_SPECIAL = frozenset({
    "\u061c",  # Arabic letter mark
    "\u200e",  # Left-to-right mark
    "\u200f",  # Right-to-left mark
    "\u2028",  # Line separator
    "\u2029",  # Paragraph separator
    "\u202a",  # LRE
    "\u202b",  # RLE
    "\u202c",  # PDF
    "\u202d",  # LRO
    "\u202e",  # RLO
    "\u2066",  # LRI
    "\u2067",  # RLI
    "\u2068",  # FSI
    "\u2069",  # PDI
    "\ufeff",  # BOM / ZWNBSP
})

_REQUEST_KEYS = frozenset({
    "comment",
    "context",
    "domain",
    "purpose",
    "schema_version",
    "selections",
})
_CONTEXT_KEYS = frozenset({
    "audience",
    "authority_registry_epoch",
    "expires_at",
    "issued_at",
    "issuer",
    "request_id",
    "workspace_id",
})
_SELECTION_KEYS = frozenset({
    "component_kind",
    "dependency_manifest_sha256",
    "inventory_sha256",
    "model_id",
    "receipt_file_id",
    "receipt_file_sha256",
    "report_file_id",
    "report_sha256",
    "review_id",
    "revision_sha256",
    "scopes",
    "submission_id",
    "submitted_at",
    "version_id",
    "warning_acknowledgments",
})
_SCOPE_KEYS = frozenset({
    "evaluation_run_sha256",
    "policy_catalog_id",
    "policy_catalog_sha256",
    "policy_catalog_version",
    "policy_profile_id",
    "policy_profile_sha256",
    "policy_profile_version",
    "scope",
    "snapshot_sha256",
})
_WARNING_KEYS = frozenset({
    "acknowledged",
    "evaluation_run_sha256",
    "evidence",
    "finding_sha256",
    "justification",
    "rule_id",
    "rule_version",
    "scope",
    "snapshot_sha256",
})
_EVIDENCE_KEYS = frozenset({
    "evidence_id",
    "kind",
    "sha256",
})


class DecisionRequestError(ValueError):
    """Malformed, non-canonical, oversized, or inconsistent prototype request."""


def _check_positive_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 1 or value > MAX_INT_VALUE:
        raise DecisionRequestError(
            f"{label} must be an integer between 1 and {MAX_INT_VALUE}"
        )
    return value


def _check_sha256(value: Any, label: str) -> str:
    if type(value) is not str or not _SHA256_RE.fullmatch(value):
        raise DecisionRequestError(f"{label} must be a 64-character lowercase hex SHA-256")
    return value


def _check_opaque_id(value: Any, label: str) -> str:
    if type(value) is not str or len(value) > MAX_OPAQUE_ID_LEN or not _OPAQUE_ID_RE.fullmatch(value):
        raise DecisionRequestError(
            f"{label} must be an opaque ASCII identifier (1..{MAX_OPAQUE_ID_LEN} safe chars)"
        )
    if ".." in value:
        raise DecisionRequestError(f"{label} must not contain '..'")
    return value


def _check_utc_timestamp(value: Any, label: str) -> datetime:
    if type(value) is not str or not _UTC_ISO_RE.fullmatch(value):
        raise DecisionRequestError(f"{label} must be a UTC ISO-8601 timestamp (YYYY-MM-DDTHH:MM:SSZ)")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise DecisionRequestError(f"{label} is not a valid calendar UTC timestamp") from exc


def _check_unicode_text(value: Any, label: str, max_len: int = MAX_COMMENT_LEN) -> str:
    if type(value) is not str:
        raise DecisionRequestError(f"{label} must be a string")
    if not value or len(value) > max_len:
        raise DecisionRequestError(f"{label} must be 1..{max_len} characters")
    if value != value.strip():
        raise DecisionRequestError(f"{label} must not have leading or trailing whitespace")
    for ch in value:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            raise DecisionRequestError(f"{label} must not contain Unicode surrogate code points")
        if ch in _FORBIDDEN_BIDI_AND_SPECIAL:
            raise DecisionRequestError(f"{label} contains forbidden Unicode format/separator character")
        cat = unicodedata.category(ch)
        if cat == "Cc" and ch != "\n":
            raise DecisionRequestError(f"{label} must not contain control characters")
        if cat == "Cf":
            raise DecisionRequestError(f"{label} must not contain invisible Unicode format characters")
    if unicodedata.normalize("NFC", value) != value:
        raise DecisionRequestError(f"{label} must be Unicode NFC-normalized")
    return value


def _check_choice(value: Any, choices: tuple[str, ...], label: str) -> str:
    if type(value) is not str or value not in choices:
        raise DecisionRequestError(f"invalid {label}: {value!r}")
    return value


def _check_tuple(items: Any, kind: type, label: str, *, min_len: int = 0, max_len: int) -> None:
    if type(items) is not tuple or any(not isinstance(item, kind) for item in items):
        raise DecisionRequestError(f"{label} must be a tuple of {kind.__name__}")
    if len(items) < min_len or len(items) > max_len:
        raise DecisionRequestError(f"{label} length must be in {min_len}..{max_len}")


def _check_strictly_sorted(keys: list[Any], label: str) -> None:
    for idx in range(1, len(keys)):
        if keys[idx] == keys[idx - 1]:
            raise DecisionRequestError(f"duplicate {label}")
        if keys[idx] < keys[idx - 1]:
            raise DecisionRequestError(f"{label} must be in strict canonical sorted order")


@dataclass(frozen=True)
class EvidenceReference:
    evidence_id: str
    kind: str
    sha256: str

    def __post_init__(self) -> None:
        _check_opaque_id(self.evidence_id, "evidence_id")
        _check_opaque_id(self.kind, "evidence kind")
        _check_sha256(self.sha256, "evidence sha256")

    @property
    def sort_key(self) -> tuple[str, str, str]:
        return (self.evidence_id, self.kind, self.sha256)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "kind": self.kind,
            "sha256": self.sha256,
        }


@dataclass(frozen=True)
class ScopeEvaluationBinding:
    scope: str
    policy_catalog_id: str
    policy_catalog_version: int
    policy_catalog_sha256: str
    policy_profile_id: str
    policy_profile_version: int
    policy_profile_sha256: str
    evaluation_run_sha256: str
    snapshot_sha256: str

    def __post_init__(self) -> None:
        _check_opaque_id(self.scope, "scope")
        _check_opaque_id(self.policy_catalog_id, "policy_catalog_id")
        _check_positive_int(self.policy_catalog_version, "policy_catalog_version")
        _check_sha256(self.policy_catalog_sha256, "policy_catalog_sha256")
        _check_opaque_id(self.policy_profile_id, "policy_profile_id")
        _check_positive_int(self.policy_profile_version, "policy_profile_version")
        _check_sha256(self.policy_profile_sha256, "policy_profile_sha256")
        _check_sha256(self.evaluation_run_sha256, "evaluation_run_sha256")
        _check_sha256(self.snapshot_sha256, "snapshot_sha256")

    @property
    def sort_key(self) -> str:
        return self.scope

    def to_dict(self) -> dict[str, Any]:
        return {
            "evaluation_run_sha256": self.evaluation_run_sha256,
            "policy_catalog_id": self.policy_catalog_id,
            "policy_catalog_sha256": self.policy_catalog_sha256,
            "policy_catalog_version": self.policy_catalog_version,
            "policy_profile_id": self.policy_profile_id,
            "policy_profile_sha256": self.policy_profile_sha256,
            "policy_profile_version": self.policy_profile_version,
            "scope": self.scope,
            "snapshot_sha256": self.snapshot_sha256,
        }


@dataclass(frozen=True)
class WarningAcknowledgment:
    scope: str
    rule_id: str
    rule_version: int
    finding_sha256: str
    evaluation_run_sha256: str
    snapshot_sha256: str
    evidence: tuple[EvidenceReference, ...]
    justification: str
    acknowledged: bool

    def __post_init__(self) -> None:
        _check_opaque_id(self.scope, "warning scope")
        _check_opaque_id(self.rule_id, "warning rule_id")
        _check_positive_int(self.rule_version, "warning rule_version")
        _check_sha256(self.finding_sha256, "warning finding_sha256")
        _check_sha256(self.evaluation_run_sha256, "warning evaluation_run_sha256")
        _check_sha256(self.snapshot_sha256, "warning snapshot_sha256")
        _check_tuple(
            self.evidence,
            EvidenceReference,
            "warning evidence",
            min_len=1,
            max_len=MAX_EVIDENCE_PER_WARNING,
        )
        _check_strictly_sorted([item.sort_key for item in self.evidence], "warning evidence")
        seen_evidence_ids: dict[str, tuple[str, str]] = {}
        for item in self.evidence:
            prev = seen_evidence_ids.get(item.evidence_id)
            if prev is not None:
                raise DecisionRequestError(
                    f"duplicate or conflicting evidence_id {item.evidence_id!r} in warning"
                )
            seen_evidence_ids[item.evidence_id] = (item.kind, item.sha256)
        _check_unicode_text(self.justification, "warning justification")
        if self.acknowledged is not True:
            raise DecisionRequestError("warning acknowledgment must explicitly set acknowledged=True")

    @property
    def sort_key(self) -> tuple[str, str, int, str]:
        return (self.scope, self.rule_id, self.rule_version, self.finding_sha256)

    def to_dict(self) -> dict[str, Any]:
        return {
            "acknowledged": self.acknowledged,
            "evaluation_run_sha256": self.evaluation_run_sha256,
            "evidence": [item.to_dict() for item in self.evidence],
            "finding_sha256": self.finding_sha256,
            "justification": self.justification,
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "scope": self.scope,
            "snapshot_sha256": self.snapshot_sha256,
        }


@dataclass(frozen=True)
class DecisionSelection:
    component_kind: str
    model_id: int
    version_id: int
    revision_sha256: str
    submission_id: str
    submitted_at: str
    report_file_id: int
    report_sha256: str
    review_id: str
    receipt_file_id: int
    receipt_file_sha256: str
    inventory_sha256: str
    dependency_manifest_sha256: str
    scopes: tuple[ScopeEvaluationBinding, ...]
    warning_acknowledgments: tuple[WarningAcknowledgment, ...] = ()

    def __post_init__(self) -> None:
        _check_choice(self.component_kind, COMPONENT_KINDS, "component_kind")
        _check_positive_int(self.model_id, "model_id")
        _check_positive_int(self.version_id, "version_id")
        _check_sha256(self.revision_sha256, "revision_sha256")
        _check_opaque_id(self.submission_id, "submission_id")
        _check_utc_timestamp(self.submitted_at, "submitted_at")
        _check_positive_int(self.report_file_id, "report_file_id")
        _check_sha256(self.report_sha256, "report_sha256")
        _check_opaque_id(self.review_id, "review_id")
        _check_positive_int(self.receipt_file_id, "receipt_file_id")
        _check_sha256(self.receipt_file_sha256, "receipt_file_sha256")
        _check_sha256(self.inventory_sha256, "inventory_sha256")
        _check_sha256(self.dependency_manifest_sha256, "dependency_manifest_sha256")

        _check_tuple(
            self.scopes,
            ScopeEvaluationBinding,
            "selection scopes",
            min_len=1,
            max_len=MAX_SCOPES_PER_SELECTION,
        )
        _check_strictly_sorted([item.sort_key for item in self.scopes], "selection scope")
        scope_map = {item.scope: item for item in self.scopes}

        _check_tuple(
            self.warning_acknowledgments,
            WarningAcknowledgment,
            "warning_acknowledgments",
            min_len=0,
            max_len=MAX_WARNINGS_PER_SELECTION,
        )
        _check_strictly_sorted(
            [item.sort_key for item in self.warning_acknowledgments],
            "warning acknowledgment",
        )

        seen_findings: set[str] = set()
        target_evidence: dict[str, tuple[str, str]] = {}
        for ack in self.warning_acknowledgments:
            if ack.finding_sha256 in seen_findings:
                raise DecisionRequestError(
                    f"duplicate or conflicting finding_sha256 {ack.finding_sha256!r} in selection"
                )
            seen_findings.add(ack.finding_sha256)

            bound_scope = scope_map.get(ack.scope)
            if bound_scope is None:
                raise DecisionRequestError(
                    f"warning scope {ack.scope!r} is not bound in selection scopes"
                )
            if ack.evaluation_run_sha256 != bound_scope.evaluation_run_sha256:
                raise DecisionRequestError(
                    f"warning evaluation_run_sha256 does not match bound scope {ack.scope!r}"
                )
            if ack.snapshot_sha256 != bound_scope.snapshot_sha256:
                raise DecisionRequestError(
                    f"warning snapshot_sha256 does not match bound scope {ack.scope!r}"
                )
            for ev in ack.evidence:
                prev = target_evidence.get(ev.evidence_id)
                if prev is not None and prev != (ev.kind, ev.sha256):
                    raise DecisionRequestError(
                        f"conflicting evidence reference for evidence_id {ev.evidence_id!r}"
                    )
                target_evidence[ev.evidence_id] = (ev.kind, ev.sha256)

    @property
    def sort_key(self) -> tuple[str, int, int]:
        return (self.component_kind, self.model_id, self.version_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "component_kind": self.component_kind,
            "dependency_manifest_sha256": self.dependency_manifest_sha256,
            "inventory_sha256": self.inventory_sha256,
            "model_id": self.model_id,
            "receipt_file_id": self.receipt_file_id,
            "receipt_file_sha256": self.receipt_file_sha256,
            "report_file_id": self.report_file_id,
            "report_sha256": self.report_sha256,
            "review_id": self.review_id,
            "revision_sha256": self.revision_sha256,
            "scopes": [item.to_dict() for item in self.scopes],
            "submission_id": self.submission_id,
            "submitted_at": self.submitted_at,
            "version_id": self.version_id,
            "warning_acknowledgments": [item.to_dict() for item in self.warning_acknowledgments],
        }


@dataclass(frozen=True)
class DecisionContext:
    workspace_id: str
    audience: str
    issuer: str
    request_id: str
    issued_at: str
    expires_at: str
    authority_registry_epoch: int

    def __post_init__(self) -> None:
        _check_opaque_id(self.workspace_id, "workspace_id")
        _check_opaque_id(self.audience, "audience")
        _check_opaque_id(self.issuer, "issuer")
        _check_opaque_id(self.request_id, "request_id")
        issued = _check_utc_timestamp(self.issued_at, "issued_at")
        expires = _check_utc_timestamp(self.expires_at, "expires_at")
        delta = int((expires - issued).total_seconds())
        if delta <= 0:
            raise DecisionRequestError("expires_at must be strictly later than issued_at")
        if delta > MAX_PROTOTYPE_TTL_SECONDS:
            raise DecisionRequestError(
                f"expires_at - issued_at exceeds prototype serialization bound ({MAX_PROTOTYPE_TTL_SECONDS}s)"
            )
        _check_positive_int(self.authority_registry_epoch, "authority_registry_epoch")

    def to_dict(self) -> dict[str, Any]:
        return {
            "audience": self.audience,
            "authority_registry_epoch": self.authority_registry_epoch,
            "expires_at": self.expires_at,
            "issued_at": self.issued_at,
            "issuer": self.issuer,
            "request_id": self.request_id,
            "workspace_id": self.workspace_id,
        }


@dataclass(frozen=True)
class PrototypeDecisionRequest:
    """Validated prototype decision request structure.

    Structural validity does NOT imply authorization, identity verification,
    freshness, warning completeness, or engineering eligibility.
    """

    domain: str
    schema_version: int
    purpose: str
    context: DecisionContext
    selections: tuple[DecisionSelection, ...]
    comment: str | None = None

    def __post_init__(self) -> None:
        if type(self.domain) is not str or self.domain != PROTOTYPE_DOMAIN:
            raise DecisionRequestError(
                f"domain must equal prototype domain {PROTOTYPE_DOMAIN!r}"
            )
        if type(self.schema_version) is not int or self.schema_version != PROTOTYPE_SCHEMA_VERSION:
            raise DecisionRequestError(
                f"schema_version must equal {PROTOTYPE_SCHEMA_VERSION}"
            )
        _check_choice(self.purpose, DECISION_PURPOSES, "purpose")
        if not isinstance(self.context, DecisionContext):
            raise DecisionRequestError("context must be a DecisionContext")

        _check_tuple(
            self.selections,
            DecisionSelection,
            "selections",
            min_len=1,
            max_len=MAX_SELECTIONS,
        )
        _check_strictly_sorted([item.sort_key for item in self.selections], "selection")

        seen_models: set[tuple[str, int]] = set()
        seen_reviews: set[str] = set()
        seen_receipts: set[int] = set()
        seen_reports: set[int] = set()
        global_evidence: dict[str, tuple[str, str]] = {}
        for sel in self.selections:
            model_key = (sel.component_kind, sel.model_id)
            if model_key in seen_models:
                raise DecisionRequestError(
                    f"conflicting selections for {sel.component_kind} model_id={sel.model_id}"
                )
            seen_models.add(model_key)
            if sel.review_id in seen_reviews:
                raise DecisionRequestError(f"duplicate review_id {sel.review_id!r} across selections")
            seen_reviews.add(sel.review_id)
            if sel.receipt_file_id in seen_receipts:
                raise DecisionRequestError(
                    f"duplicate receipt_file_id {sel.receipt_file_id} across selections"
                )
            seen_receipts.add(sel.receipt_file_id)
            if sel.report_file_id in seen_reports:
                raise DecisionRequestError(
                    f"duplicate report_file_id {sel.report_file_id} across selections"
                )
            seen_reports.add(sel.report_file_id)
            for ack in sel.warning_acknowledgments:
                for ev in ack.evidence:
                    prev = global_evidence.get(ev.evidence_id)
                    if prev is not None and prev != (ev.kind, ev.sha256):
                        raise DecisionRequestError(
                            f"conflicting evidence reference for evidence_id {ev.evidence_id!r} across selections"
                        )
                    global_evidence[ev.evidence_id] = (ev.kind, ev.sha256)

        if self.purpose == "reject":
            if self.comment is None:
                raise DecisionRequestError("reject purpose requires a nonblank comment")
            _check_unicode_text(self.comment, "reject comment")
            if any(sel.warning_acknowledgments for sel in self.selections):
                raise DecisionRequestError(
                    "reject purpose must not carry warning_acknowledgments"
                )
        else:
            if self.comment is not None:
                _check_unicode_text(self.comment, "comment")

    def to_dict(self) -> dict[str, Any]:
        return {
            "comment": self.comment,
            "context": self.context.to_dict(),
            "domain": self.domain,
            "purpose": self.purpose,
            "schema_version": self.schema_version,
            "selections": [item.to_dict() for item in self.selections],
        }


def serialize_canonical_request(request: PrototypeDecisionRequest) -> bytes:
    """Serialize a validated prototype request into deterministic canonical UTF-8 JSON bytes."""
    if not isinstance(request, PrototypeDecisionRequest):
        raise DecisionRequestError("expected PrototypeDecisionRequest")
    encoded = json.dumps(
        request.to_dict(),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    if len(encoded) > MAX_REQUEST_BYTES:
        raise DecisionRequestError(
            f"serialized request exceeds MAX_REQUEST_BYTES ({MAX_REQUEST_BYTES})"
        )
    return encoded


def decision_request_digest(request: PrototypeDecisionRequest) -> str:
    """Return the deterministic SHA-256 hex digest of the canonical UTF-8 JSON bytes.

    A digest identifies canonical request bytes and domain only; it is never
    a credential, proof, or authorization token.
    """
    return hashlib.sha256(serialize_canonical_request(request)).hexdigest()


def _strict_object_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise DecisionRequestError(f"duplicate JSON object key: {key!r}")
        obj[key] = value
    return obj


def _parse_bounded_int(token: str) -> int:
    if len(token) > 17:
        raise DecisionRequestError("integer literal exceeds prototype bounds")
    value = int(token)
    if value < -MAX_INT_VALUE or value > MAX_INT_VALUE:
        raise DecisionRequestError("integer literal exceeds prototype bounds")
    return value


def _reject_float(token: str) -> Any:
    raise DecisionRequestError(f"floating-point numbers are forbidden in decision requests: {token!r}")


def _reject_constant(token: str) -> Any:
    raise DecisionRequestError(f"non-finite JSON constant forbidden: {token!r}")


def _check_depth(obj: Any, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise DecisionRequestError(f"JSON nesting depth exceeds {MAX_JSON_DEPTH}")
    if isinstance(obj, dict):
        for val in obj.values():
            _check_depth(val, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _check_depth(item, depth + 1)


def _expect_object(obj: Any, expected_keys: frozenset[str], label: str) -> dict[str, Any]:
    if type(obj) is not dict:
        raise DecisionRequestError(f"{label} must be a JSON object")
    actual = set(obj.keys())
    missing = sorted(expected_keys - actual)
    unknown = sorted(actual - expected_keys)
    if missing:
        raise DecisionRequestError(f"{label} missing required keys: {', '.join(missing)}")
    if unknown:
        raise DecisionRequestError(f"{label} contains unknown keys: {', '.join(unknown)}")
    return obj


def _expect_list(obj: Any, label: str) -> list[Any]:
    if type(obj) is not list:
        raise DecisionRequestError(f"{label} must be a JSON array")
    return obj


def _parse_evidence(raw: Any) -> EvidenceReference:
    obj = _expect_object(raw, _EVIDENCE_KEYS, "evidence")
    return EvidenceReference(
        evidence_id=obj["evidence_id"],
        kind=obj["kind"],
        sha256=obj["sha256"],
    )


def _parse_scope(raw: Any) -> ScopeEvaluationBinding:
    obj = _expect_object(raw, _SCOPE_KEYS, "scope")
    return ScopeEvaluationBinding(
        scope=obj["scope"],
        policy_catalog_id=obj["policy_catalog_id"],
        policy_catalog_version=obj["policy_catalog_version"],
        policy_catalog_sha256=obj["policy_catalog_sha256"],
        policy_profile_id=obj["policy_profile_id"],
        policy_profile_version=obj["policy_profile_version"],
        policy_profile_sha256=obj["policy_profile_sha256"],
        evaluation_run_sha256=obj["evaluation_run_sha256"],
        snapshot_sha256=obj["snapshot_sha256"],
    )


def _parse_warning(raw: Any) -> WarningAcknowledgment:
    obj = _expect_object(raw, _WARNING_KEYS, "warning_acknowledgment")
    evidence_list = _expect_list(obj["evidence"], "warning evidence")
    return WarningAcknowledgment(
        scope=obj["scope"],
        rule_id=obj["rule_id"],
        rule_version=obj["rule_version"],
        finding_sha256=obj["finding_sha256"],
        evaluation_run_sha256=obj["evaluation_run_sha256"],
        snapshot_sha256=obj["snapshot_sha256"],
        evidence=tuple(_parse_evidence(item) for item in evidence_list),
        justification=obj["justification"],
        acknowledged=obj["acknowledged"],
    )


def _parse_selection(raw: Any) -> DecisionSelection:
    obj = _expect_object(raw, _SELECTION_KEYS, "selection")
    scopes_list = _expect_list(obj["scopes"], "selection scopes")
    warnings_list = _expect_list(obj["warning_acknowledgments"], "warning_acknowledgments")
    return DecisionSelection(
        component_kind=obj["component_kind"],
        model_id=obj["model_id"],
        version_id=obj["version_id"],
        revision_sha256=obj["revision_sha256"],
        submission_id=obj["submission_id"],
        submitted_at=obj["submitted_at"],
        report_file_id=obj["report_file_id"],
        report_sha256=obj["report_sha256"],
        review_id=obj["review_id"],
        receipt_file_id=obj["receipt_file_id"],
        receipt_file_sha256=obj["receipt_file_sha256"],
        inventory_sha256=obj["inventory_sha256"],
        dependency_manifest_sha256=obj["dependency_manifest_sha256"],
        scopes=tuple(_parse_scope(item) for item in scopes_list),
        warning_acknowledgments=tuple(_parse_warning(item) for item in warnings_list),
    )


def _parse_context(raw: Any) -> DecisionContext:
    obj = _expect_object(raw, _CONTEXT_KEYS, "context")
    return DecisionContext(
        workspace_id=obj["workspace_id"],
        audience=obj["audience"],
        issuer=obj["issuer"],
        request_id=obj["request_id"],
        issued_at=obj["issued_at"],
        expires_at=obj["expires_at"],
        authority_registry_epoch=obj["authority_registry_epoch"],
    )


def parse_canonical_decision_request(raw: bytes) -> PrototypeDecisionRequest:
    """Strictly parse canonical UTF-8 JSON bytes into a PrototypeDecisionRequest.

    Fails closed on non-bytes input, oversized payloads, UTF-8 BOM or invalid
    UTF-8, duplicate or unknown keys, floats/non-finite numbers, invalid
    Unicode/identifiers/digests/timestamps, unsorted or conflicting selections,
    scopes, warnings, or evidence, and any deviation from canonical byte form.
    """
    if type(raw) is not bytes:
        raise DecisionRequestError("raw decision request must be bytes")
    if not raw or len(raw) > MAX_REQUEST_BYTES:
        raise DecisionRequestError(
            f"raw decision request length must be in 1..{MAX_REQUEST_BYTES} bytes"
        )
    if raw.startswith(b"\xef\xbb\xbf"):
        raise DecisionRequestError("UTF-8 BOM is forbidden in canonical decision requests")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise DecisionRequestError("raw decision request is not valid UTF-8") from exc

    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_strict_object_pairs_hook,
            parse_int=_parse_bounded_int,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except DecisionRequestError:
        raise
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise DecisionRequestError(f"invalid JSON payload: {exc}") from exc

    _check_depth(parsed)
    obj = _expect_object(parsed, _REQUEST_KEYS, "decision_request")
    selections_list = _expect_list(obj["selections"], "selections")

    request = PrototypeDecisionRequest(
        domain=obj["domain"],
        schema_version=obj["schema_version"],
        purpose=obj["purpose"],
        context=_parse_context(obj["context"]),
        selections=tuple(_parse_selection(item) for item in selections_list),
        comment=obj["comment"],
    )

    canonical = serialize_canonical_request(request)
    if raw != canonical:
        raise DecisionRequestError(
            "input bytes are not in exact canonical UTF-8 JSON form"
        )
    return request
