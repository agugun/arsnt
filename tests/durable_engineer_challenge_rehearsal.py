"""Test-only durable rehearsal of the synthetic lifecycle (#771).

A separate SQLite fixture with a single snapshot, not Core's workspace,
a protected store or a provider. No authority or decision writes.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import json
import sqlite3

from arsnt.core.decision_request_prototype import (
    DecisionRequestError, _check_opaque_id, _check_positive_int,
    _check_sha256, _check_utc_timestamp,
)
from tests.engineer_challenge_prototype import (
    PrototypeChallenge, SyntheticChallengeLifecycle, SyntheticEnrollment,
)

APPLICATION_ID = 0x41525343  # synthetic fixture only
VERSION = 1


def _snapshot(state):
    return {
        "epoch": state._epoch,
        "last_time": (None if state._last_time is None else
                      state._last_time.isoformat(timespec="seconds") + "Z"),
        "enrollments": [[e.principal_id, [list(action) for action in sorted(e.allowed_actions)]]
                        for e in sorted(state._enrollments.values(), key=lambda e: e.principal_id)],
        "challenges": [asdict(c) for c in sorted(state._challenges.values(), key=lambda c: c.challenge_id)],
        "used_requests": sorted(state._used_requests),
        "consumed": sorted(state._consumed),
    }


def _restore(config, payload):
    """Restore the test state without pickle or trusting malformed row shape."""
    state = SyntheticChallengeLifecycle(**config)
    if type(payload) is not dict or set(payload) != set(_snapshot(state)):
        raise DecisionRequestError("invalid synthetic snapshot shape")
    state._epoch = _check_positive_int(payload["epoch"], "synthetic epoch")
    if payload["last_time"] is not None:
        state._last_time = _check_utc_timestamp(payload["last_time"], "persisted synthetic clock")
    for principal, actions in payload["enrollments"]:
        enrollment = SyntheticEnrollment(principal, frozenset(tuple(action) for action in actions))
        if principal in state._enrollments:
            raise DecisionRequestError("duplicate enrolled principal")
        state._enrollments[principal] = enrollment
    for row in payload["challenges"]:
        challenge = PrototypeChallenge(**row)
        _check_opaque_id(challenge.challenge_id, "challenge")
        _check_opaque_id(challenge.principal_id, "principal")
        _check_opaque_id(challenge.request_id, "request")
        _check_sha256(challenge.request_sha256, "request digest")
        _check_utc_timestamp(challenge.expires_at, "expires_at")
        epoch = _check_positive_int(challenge.registry_epoch, "challenge epoch")
        if (challenge.workspace_id != config["workspace_id"] or epoch > state._epoch
                or challenge.challenge_id in state._challenges):
            raise DecisionRequestError("invalid stored challenge identity")
        state._challenges[challenge.challenge_id] = challenge
    state._used_requests = set(payload["used_requests"])
    state._consumed = set(payload["consumed"])
    if (state._used_requests != {c.request_id for c in state._challenges.values()}
            or len(state._used_requests) != len(state._challenges)
            or not state._consumed <= state._challenges.keys()
            or (state._challenges and state._last_time is None)
            or _snapshot(state) != payload):
        raise DecisionRequestError("inconsistent synthetic snapshot")
    return state


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class DurableSyntheticLifecycle:
    """Separate connections, BEGIN IMMEDIATE, explicit config, no implicit initialization.

    The caller controls the path and clock; the store is not protected against
    tampering, deletion, rollback of the entire file, or hostile callers.
    SQLite transaction/restart behavior is exercised, not power-loss qualified.
    """

    def __init__(self, path, *, workspace_id, audience, issuer, ttl_seconds):
        self.path = Path(path).resolve()
        self.config = dict(workspace_id=workspace_id, audience=audience, issuer=issuer,
                           ttl_seconds=ttl_seconds)
        SyntheticChallengeLifecycle(**self.config)  # validate config
        # Opening never creates a missing store or resets mismatched state.
        self._execute(lambda state: None, write=False)

    @classmethod
    def create(cls, path, **config):
        state = SyntheticChallengeLifecycle(**config)
        path = Path(path)
        # Exclusive creation only; refuse existing paths including workspace DBs.
        with path.open("xb"):
            pass
        con = sqlite3.connect(path)
        try:
            con.execute("PRAGMA synchronous=FULL")
            con.execute("BEGIN IMMEDIATE")
            con.execute(f"PRAGMA application_id={APPLICATION_ID}")
            con.execute(f"PRAGMA user_version={VERSION}")
            con.execute("""CREATE TABLE synthetic_lifecycle (
                id INTEGER PRIMARY KEY CHECK (id=1),
                config TEXT NOT NULL, snapshot TEXT NOT NULL)""")
            con.execute("INSERT INTO synthetic_lifecycle VALUES (1, ?, ?)",
                        (_encode(config), _encode(_snapshot(state))))
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()
        return cls(path, **config)

    def _connect(self):
        con = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=10)
        try:
            if (con.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID or
                    con.execute("PRAGMA user_version").fetchone()[0] != VERSION):
                raise DecisionRequestError("not a recognized synthetic fixture")
            con.execute("PRAGMA synchronous=FULL")
            return con
        except BaseException:
            con.close()
            raise

    def _read(self, con):
        row = con.execute("SELECT config, snapshot FROM synthetic_lifecycle WHERE id=1").fetchone()
        if row is None or row[0] != _encode(self.config):
            raise DecisionRequestError("synthetic fixture context mismatch")
        try:
            return _restore(self.config, json.loads(row[1]))
        except (TypeError, ValueError, KeyError) as exc:
            raise DecisionRequestError("invalid synthetic fixture state") from exc

    def _write(self, con, state):
        con.execute("UPDATE synthetic_lifecycle SET snapshot=? WHERE id=1", (_encode(_snapshot(state)),))

    def _execute(self, action, *, write=True):
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            state = self._read(con)
            before = _snapshot(state)
            try:
                result = action(state)
            except DecisionRequestError:
                # The original lifecycle advances the clock on well-formed
                # rejected requests. Retain that high-water mark, otherwise
                # reopening after expiry could permit clock rewind.
                after = _snapshot(state)
                if write and after != before:
                    if {**before, "last_time": after["last_time"]} != after:
                        raise RuntimeError("rejected action mutated non-clock state")
                    self._write(con, state)
                    con.commit()
                else:
                    con.rollback()
                raise
            if write:
                self._write(con, state)
            con.commit()
            return result
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    @property
    def epoch(self):
        return self._execute(lambda state: state.epoch, write=False)

    def enroll_synthetic(self, enrollment):
        self._execute(lambda state: state.enroll_synthetic(enrollment))

    def revoke_synthetic(self, principal_id):
        self._execute(lambda state: state.revoke_synthetic(principal_id))

    def issue_synthetic(self, raw, *, principal_id, now):
        return self._execute(lambda state: state.issue_synthetic(raw, principal_id=principal_id, now=now))

    def consume_synthetic(self, challenge_id, raw, *, principal_id, now):
        self._execute(lambda state: state.consume_synthetic(challenge_id, raw, principal_id=principal_id, now=now))
