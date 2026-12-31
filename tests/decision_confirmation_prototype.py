"""Offline exact-action review presentation binding (#782).

Test-only candidate, excluded from the installed arsnt package.
This is NOT a protected display, credential, provider protocol or decision
route. The caller must independently obtain the challenge and request.
A matching transcript establishes byte equality only, never human intent.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json

from arsnt.core.decision_request_prototype import (
    DecisionRequestError, _check_opaque_id, _check_positive_int,
    _check_sha256, _check_utc_timestamp, decision_request_digest,
    parse_canonical_decision_request,
)

PRESENTATION_DOMAIN = "arsnt.prototype.engineer_review_presentation.v1"
TRANSCRIPT_DOMAIN = "arsnt.prototype.engineer_confirmation_transcript.v1"
MAX_PRESENTATION_BYTES = 2 * 1024 * 1024
MAX_TRANSCRIPT_BYTES = 8192


@dataclass(frozen=True)
class ReviewChallengeBinding:
    """Independently retained synthetic challenge identity, not a credential."""

    challenge_id: str
    principal_id: str
    request_id: str
    request_sha256: str
    workspace_id: str
    registry_epoch: int
    expires_at: str

    def __post_init__(self):
        for field in ("challenge_id", "principal_id", "request_id", "workspace_id"):
            _check_opaque_id(getattr(self, field), field)
        _check_sha256(self.request_sha256, "request_sha256")
        _check_positive_int(self.registry_epoch, "registry_epoch")
        _check_utc_timestamp(self.expires_at, "expires_at")


@dataclass(frozen=True)
class ReviewPresentation:
    presentation: bytes
    transcript: bytes


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(value, *, pretty=False):
    # ASCII escapes protect the demonstration text against control/bidi
    # rendering and newline injection. No text is evaluated as markup.
    # A real independently protected UI must render Unicode safely and prove
    # that the engineer saw the full substantive action before confirmation.
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      indent=2 if pretty else None,
                      separators=None if pretty else (",", ":")).encode("ascii")


def build_review_presentation(raw: bytes, expected: ReviewChallengeBinding, *,
                              now: str) -> ReviewPresentation:
    """Render complete canonical intent and bind it to one retained challenge.

    The ASCII demonstration is reversible, not an end-user display contract.
    The timestamp is caller-supplied (not a trusted clock); replay and current
    registry checks belong to the independent challenge lifecycle.
    """
    if type(expected) is not ReviewChallengeBinding:
        raise DecisionRequestError("independent challenge binding required")
    request = parse_canonical_decision_request(raw)
    context = request.context
    current = _check_utc_timestamp(now, "review clock")
    if not (_check_utc_timestamp(context.issued_at, "issued_at") <= current
            < _check_utc_timestamp(context.expires_at, "expires_at")):
        raise DecisionRequestError("review challenge not fresh")
    if (expected.request_id != context.request_id
            or expected.request_sha256 != decision_request_digest(request)
            or expected.workspace_id != context.workspace_id
            or expected.registry_epoch != context.authority_registry_epoch
            or expected.expires_at != context.expires_at):
        raise DecisionRequestError("review challenge differs from exact request")

    # Every field of the parsed canonical request is represented, including
    # complete warning text, comment and all evidence hashes. Do not select
    # a subset based on a caller-supplied label or silently drop long fields.
    presentation = _json({
        "domain": PRESENTATION_DOMAIN,
        "notice": "PROTOTYPE ONLY - NO AUTHORIZATION OR ENGINEERING ACCEPTANCE",
        "action": request.purpose.upper(),
        "principal_id": expected.principal_id,
        "challenge_id": expected.challenge_id,
        "request_sha256": expected.request_sha256,
        "target_count": len(request.selections),
        "warning_acknowledgment_count": sum(len(s.warning_acknowledgments)
                                            for s in request.selections),
        "request": request.to_dict(),
    }, pretty=True) + b"\n"
    if len(presentation) > MAX_PRESENTATION_BYTES:
        raise DecisionRequestError("review presentation exceeds bound; no truncation")
    transcript = _json({
        "domain": TRANSCRIPT_DOMAIN,
        "presentation_domain": PRESENTATION_DOMAIN,
        "presentation_sha256": _digest(presentation),
        "purpose": request.purpose,
        "challenge_id": expected.challenge_id,
        "principal_id": expected.principal_id,
        "request_id": context.request_id,
        "request_sha256": expected.request_sha256,
        "workspace_id": context.workspace_id,
        "audience": context.audience,
        "issuer": context.issuer,
        "registry_epoch": context.authority_registry_epoch,
        "issued_at": context.issued_at,
        "expires_at": context.expires_at,
    })
    if len(transcript) > MAX_TRANSCRIPT_BYTES:
        raise DecisionRequestError("review transcript exceeds bound")
    return ReviewPresentation(presentation, transcript)


def check_review_transcript(raw: bytes, expected: ReviewChallengeBinding, *,
                            presentation: bytes, transcript: bytes, now: str) -> None:
    """Check exact byte binding only; returns no credential or authority.

    Reject wrong encodings, alternate serializations, or substituted bytes.
    No proof verification or one-time consumption occurs here. A future
    protected verifier must authenticate the full bound transcript with an
    approved provider and current enrollment before an atomic decision.
    """
    if (type(presentation) is not bytes or not 1 <= len(presentation) <= MAX_PRESENTATION_BYTES
            or type(transcript) is not bytes or not 1 <= len(transcript) <= MAX_TRANSCRIPT_BYTES):
        raise DecisionRequestError("review presentation or transcript byte bound")
    canonical = build_review_presentation(raw, expected, now=now)
    if (not hmac.compare_digest(presentation, canonical.presentation)
            or not hmac.compare_digest(transcript, canonical.transcript)):
        raise DecisionRequestError("review presentation or transcript differs from exact binding")
