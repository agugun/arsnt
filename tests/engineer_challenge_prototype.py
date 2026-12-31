"""In-memory, non-authorizing engineer challenge lifecycle experiment (#760).

No provider, credential, persistence, Core operation or acceptance integration.
The caller, clock and enrollment operations are synthetic test inputs, not a
trusted boundary. Consuming a challenge demonstrates state transitions only.
Kept under tests/ and excluded from the installed arsnt package.
"""
from __future__ import annotations

from dataclasses import dataclass
from secrets import token_hex
from threading import RLock

from arsnt.core.decision_request_prototype import (
    COMPONENT_KINDS, DECISION_PURPOSES, MAX_PROTOTYPE_TTL_SECONDS,
    DecisionRequestError, _check_opaque_id, _check_utc_timestamp,
    decision_request_digest, parse_canonical_decision_request,
)


@dataclass(frozen=True)
class SyntheticEnrollment:
    principal_id: str
    allowed_actions: frozenset[tuple[str, str]]

    def __post_init__(self):
        _check_opaque_id(self.principal_id, "synthetic principal")
        if type(self.allowed_actions) is not frozenset or not self.allowed_actions:
            raise DecisionRequestError("explicit nonempty action scope required")
        for action in self.allowed_actions:
            if (type(action) is not tuple or len(action) != 2
                    or action[0] not in DECISION_PURPOSES
                    or action[1] not in COMPONENT_KINDS):
                raise DecisionRequestError("invalid action scope")


@dataclass(frozen=True)
class PrototypeChallenge:
    challenge_id: str
    principal_id: str
    request_id: str
    request_sha256: str
    workspace_id: str
    registry_epoch: int
    expires_at: str


class SyntheticChallengeLifecycle:
    """One workspace, one process, one lock; no authority is conveyed.

    Explicit TTL is a test policy, not an approved production default. All
    registry changes invalidate outstanding requests, including unrelated
    grants. Retain request IDs even after consumption/revocation for replay
    tests. Restart loses all state; never use this class as a replay store.
    """

    def __init__(self, *, workspace_id, audience, issuer, ttl_seconds):
        self._workspace = _check_opaque_id(workspace_id, "workspace")
        self._audience = _check_opaque_id(audience, "audience")
        self._issuer = _check_opaque_id(issuer, "issuer")
        if type(ttl_seconds) is not int or not 0 < ttl_seconds <= MAX_PROTOTYPE_TTL_SECONDS:
            raise DecisionRequestError("explicit TTL outside prototype bounds")
        self._ttl = ttl_seconds
        self._epoch = 1
        self._enrollments = {}
        self._challenges = {}
        self._used_requests = set()
        self._consumed = set()
        self._last_time = None
        self._lock = RLock()

    @property
    def epoch(self):
        with self._lock:
            return self._epoch

    def enroll_synthetic(self, enrollment: SyntheticEnrollment):
        if type(enrollment) is not SyntheticEnrollment:
            raise DecisionRequestError("synthetic enrollment required")
        with self._lock:
            if enrollment.principal_id in self._enrollments:
                raise DecisionRequestError("principal already enrolled; revoke first")
            self._enrollments[enrollment.principal_id] = enrollment
            self._epoch += 1

    def revoke_synthetic(self, principal_id):
        _check_opaque_id(principal_id, "synthetic principal")
        with self._lock:
            if principal_id not in self._enrollments:
                raise DecisionRequestError("principal not enrolled")
            del self._enrollments[principal_id]
            self._epoch += 1

    def _check(self, raw, principal_id, now, *, issuing):
        _check_opaque_id(principal_id, "synthetic principal")
        request = parse_canonical_decision_request(raw)
        context = request.context
        current = _check_utc_timestamp(now, "synthetic clock")
        if self._last_time is not None and current < self._last_time:
            raise DecisionRequestError("synthetic clock moved backward")
        self._last_time = current
        if (context.workspace_id, context.audience, context.issuer) != (
                self._workspace, self._audience, self._issuer):
            raise DecisionRequestError("workspace/audience/issuer mismatch")
        if context.authority_registry_epoch != self._epoch:
            raise DecisionRequestError("registry epoch mismatch")
        issued = _check_utc_timestamp(context.issued_at, "issued_at")
        expires = _check_utc_timestamp(context.expires_at, "expires_at")
        if not issued <= current < expires or (issuing and issued != current):
            raise DecisionRequestError("request not fresh")
        if (expires - issued).total_seconds() > self._ttl:
            raise DecisionRequestError("request exceeds explicit TTL")
        enrollment = self._enrollments.get(principal_id)
        if enrollment is None or any(
                (request.purpose, selection.component_kind) not in enrollment.allowed_actions
                for selection in request.selections):
            raise DecisionRequestError("principal not enrolled for every requested action")
        return request

    def issue_synthetic(self, raw: bytes, *, principal_id: str, now: str) -> PrototypeChallenge:
        with self._lock:
            request = self._check(raw, principal_id, now, issuing=True)
            context = request.context
            if context.request_id in self._used_requests:
                raise DecisionRequestError("request ID already issued")
            challenge = PrototypeChallenge(token_hex(32), principal_id, context.request_id,
                                           decision_request_digest(request), self._workspace,
                                           self._epoch, context.expires_at)
            if challenge.challenge_id in self._challenges:
                raise DecisionRequestError("challenge ID collision")
            self._challenges[challenge.challenge_id] = challenge
            self._used_requests.add(context.request_id)
            return challenge

    def consume_synthetic(self, challenge_id: str, raw: bytes, *,
                          principal_id: str, now: str) -> None:
        """Simulate exact-match consumption, NOT verification or authorization."""
        _check_opaque_id(challenge_id, "synthetic challenge")
        with self._lock:
            challenge = self._challenges.get(challenge_id)
            if challenge is None or challenge_id in self._consumed:
                raise DecisionRequestError("unknown or consumed challenge")
            request = self._check(raw, principal_id, now, issuing=False)
            if (challenge.principal_id != principal_id
                    or challenge.registry_epoch != self._epoch
                    or challenge.request_id != request.context.request_id
                    or challenge.request_sha256 != decision_request_digest(request)):
                raise DecisionRequestError("challenge does not match exact request and principal")
            self._consumed.add(challenge_id)
