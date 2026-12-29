"""Test-only persistence experiment; never a workspace writer or an authority provider.

All requests and actor/credential labels are synthetic. The ledger is created
only by this test suite in a temporary directory. Production code must not
import this module or treat a recorded simulation as an approval.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from arsnt.core import db
from arsnt.core.decision_request_prototype import parse_canonical_decision_request

_FIXTURES = Path(__file__).parent / "fixtures" / "prototype-decision-request-vectors-v1.json"
_SANDBOX_ID = 0x41525054  # ARPT test ledger, never an ARSNT workspace identifier
_ACTOR = "synthetic-engineer-A"
_CREDENTIAL = "synthetic-credential-A"

_SCHEMA = """
CREATE TABLE simulated_challenge (
    request_id TEXT PRIMARY KEY,
    request_sha256 TEXT NOT NULL,
    actor_label TEXT NOT NULL,
    credential_label TEXT NOT NULL,
    epoch INTEGER NOT NULL
);
CREATE TABLE simulated_batch (
    request_id TEXT PRIMARY KEY REFERENCES simulated_challenge(request_id),
    request_sha256 TEXT NOT NULL,
    request_bytes BLOB NOT NULL,
    actor_label TEXT NOT NULL,
    credential_label TEXT NOT NULL,
    epoch INTEGER NOT NULL,
    purpose TEXT NOT NULL CHECK(purpose IN ('accept','reject'))
);
CREATE TABLE simulated_target (
    request_id TEXT NOT NULL REFERENCES simulated_batch(request_id),
    position INTEGER NOT NULL,
    component_kind TEXT NOT NULL,
    model_id INTEGER NOT NULL,
    revision_id INTEGER NOT NULL,
    target_bytes BLOB NOT NULL,
    PRIMARY KEY(request_id, position),
    UNIQUE(request_id, component_kind, model_id)
);
CREATE TABLE simulated_warning (
    request_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    scope TEXT NOT NULL,
    finding_sha256 TEXT NOT NULL,
    warning_bytes BLOB NOT NULL,
    PRIMARY KEY(request_id, position, scope, finding_sha256),
    FOREIGN KEY(request_id, position) REFERENCES simulated_target(request_id, position)
);
CREATE TABLE simulated_consumption (
    request_id TEXT PRIMARY KEY REFERENCES simulated_batch(request_id),
    request_sha256 TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class SimulatedReceipt:
    request_id: str
    request_sha256: str
    targets: tuple[tuple, ...]
    warnings: tuple[tuple, ...]


class SimulatedRefusal(ValueError):
    pass


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _connect(path):
    con = sqlite3.connect(path, isolation_level=None, timeout=10)
    con.execute("PRAGMA foreign_keys=ON")
    return con


def _create_test_ledger(path):
    # Never initialize an existing file or modify any workspace schema.
    path.touch(exist_ok=False)
    with closing(_connect(path)) as con:
        con.execute(f"PRAGMA application_id={_SANDBOX_ID}")
        con.executescript(_SCHEMA)


def _assert_sandbox(con):
    if con.execute("PRAGMA application_id").fetchone()[0] != _SANDBOX_ID:
        raise SimulatedRefusal("not a synthetic persistence ledger")
    if con.in_transaction:
        raise SimulatedRefusal("sandbox must own its transaction")


def _seed_challenge(path, raw):
    """Fixture setup only: no credential verification or actual issuance."""
    request = parse_canonical_decision_request(raw)
    with closing(_connect(path)) as con:
        _assert_sandbox(con)
        con.execute("INSERT INTO simulated_challenge VALUES (?,?,?,?,?)",
                    (request.context.request_id, _digest(raw), _ACTOR, _CREDENTIAL,
                     request.context.authority_registry_epoch))


def _target_rows(request):
    return tuple((i, s.component_kind, s.model_id, s.version_id, _canonical(s.to_dict()))
                 for i, s in enumerate(request.selections))


def _warning_rows(request):
    return tuple(sorted((i, w.scope, w.finding_sha256, _canonical(w.to_dict()))
                        for i, s in enumerate(request.selections)
                        for w in s.warning_acknowledgments))


def _read_receipt(con, request, raw, actor, credential):
    """Check complete stored projections for an exact same-request retry."""
    rid = request.context.request_id
    digest = _digest(raw)
    expected_batch = (digest, raw, actor, credential,
                      request.context.authority_registry_epoch, request.purpose)
    batch = con.execute(
        "SELECT request_sha256,request_bytes,actor_label,credential_label,epoch,purpose "
        "FROM simulated_batch WHERE request_id=?", (rid,)).fetchone()
    used = con.execute("SELECT request_sha256 FROM simulated_consumption WHERE request_id=?",
                       (rid,)).fetchone()
    targets = tuple(con.execute(
        "SELECT position,component_kind,model_id,revision_id,target_bytes "
        "FROM simulated_target WHERE request_id=? ORDER BY position", (rid,)))
    warnings = tuple(con.execute(
        "SELECT position,scope,finding_sha256,warning_bytes FROM simulated_warning "
        "WHERE request_id=? ORDER BY position,scope,finding_sha256", (rid,)))
    if (batch != expected_batch or used != (digest,) or targets != _target_rows(request)
            or warnings != _warning_rows(request)):
        raise SimulatedRefusal("simulated receipt is incomplete or inconsistent")
    return SimulatedReceipt(rid, digest, targets, warnings)


def _record_simulated(con, raw, actor=_ACTOR, credential=_CREDENTIAL):
    """Exercise SQL atomicity only; no actual human proof or eligibility check.

    Fixture challenge equality stands in for an already verified synthetic
    request. Neither the labels nor successful persistence authenticate an
    engineer; no policy, trusted clock, replay recovery or model is evaluated.
    """
    _assert_sandbox(con)
    request = parse_canonical_decision_request(raw)
    rid = request.context.request_id
    digest = _digest(raw)
    expected = (digest, actor, credential, request.context.authority_registry_epoch)
    con.execute("BEGIN IMMEDIATE")
    try:
        stored = con.execute(
            "SELECT request_sha256,actor_label,credential_label,epoch FROM simulated_challenge "
            "WHERE request_id=?", (rid,)).fetchone()
        if stored != expected:
            raise SimulatedRefusal("simulated challenge binding mismatch")
        used = con.execute("SELECT 1 FROM simulated_consumption WHERE request_id=?", (rid,)).fetchone()
        if not used:
            con.execute("INSERT INTO simulated_batch VALUES (?,?,?,?,?,?,?)",
                        (rid, digest, raw, actor, credential, expected[-1], request.purpose))
            for row in _target_rows(request):
                con.execute("INSERT INTO simulated_target VALUES (?,?,?,?,?,?)", (rid, *row))
            for row in _warning_rows(request):
                con.execute("INSERT INTO simulated_warning VALUES (?,?,?,?,?)", (rid, *row))
            con.execute("INSERT INTO simulated_consumption VALUES (?,?)", (rid, digest))
        receipt = _read_receipt(con, request, raw, actor, credential)
        con.execute("COMMIT")
        return receipt
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


class TestAtomicDecisionPersistencePrototype(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "synthetic.sqlite"
        _create_test_ledger(self.path)
        self.vectors = {
            v["vector_id"]: v["canonical_json"].encode("utf-8")
            for v in json.loads(_FIXTURES.read_text(encoding="utf-8"))["vectors"]
        }
        self.raw = self.vectors["accept_consolidated_multi_component"]
        _seed_challenge(self.path, self.raw)
        self.con = _connect(self.path)
        self.addCleanup(self.con.close)

    def counts(self):
        return tuple(self.con.execute("SELECT count(*) FROM simulated_" + t).fetchone()[0]
                     for t in ("batch", "target", "warning", "consumption"))

    def test_exact_batch_and_idempotent_retry(self):
        receipt = _record_simulated(self.con, self.raw)
        request = parse_canonical_decision_request(self.raw)
        self.assertEqual(receipt.request_sha256, _digest(self.raw))
        self.assertEqual(receipt.targets, _target_rows(request))
        self.assertEqual(receipt.warnings, _warning_rows(request))
        self.assertEqual(self.counts(), (1, 2, 1, 1))
        self.assertEqual(self.con.execute("SELECT request_bytes FROM simulated_batch").fetchone()[0],
                         self.raw)
        self.assertEqual(_record_simulated(self.con, self.raw), receipt)
        self.assertEqual(self.counts(), (1, 2, 1, 1))

    def test_single_accept_and_reject_record_different_actions(self):
        for label, purpose, warnings in (
            ("accept_single_fluid_with_warning", "accept", 1),
            ("reject_single_fluid", "reject", 0),
        ):
            raw = self.vectors[label]
            _seed_challenge(self.path, raw)
            receipt = _record_simulated(self.con, raw)
            self.assertEqual(len(receipt.targets), 1)
            self.assertEqual(len(receipt.warnings), warnings)
            self.assertEqual(self.con.execute("SELECT purpose FROM simulated_batch WHERE request_id=?",
                                              (receipt.request_id,)).fetchone()[0], purpose)
        self.assertEqual(self.counts(), (2, 2, 1, 2))

    def test_request_or_actor_substitution_refused_before_and_after_commit(self):
        changed = json.loads(self.raw)
        changed["comment"] = "Different synthetic intent"
        changed_raw = _canonical(changed)
        for committed in (False, True):
            if committed:
                _record_simulated(self.con, self.raw)
            before = self.counts()
            for raw, actor, credential in (
                (changed_raw, _ACTOR, _CREDENTIAL),
                (self.raw, "synthetic-engineer-B", _CREDENTIAL),
                (self.raw, _ACTOR, "synthetic-credential-B"),
            ):
                with self.assertRaisesRegex(SimulatedRefusal, "binding mismatch"):
                    _record_simulated(self.con, raw, actor, credential)
                self.assertEqual(self.counts(), before)

    def test_failure_on_second_target_rolls_back_first(self):
        self._fail_and_retry("target", "WHEN NEW.position=1")

    def test_failure_on_warning_rolls_back_batch_and_targets(self):
        self._fail_and_retry("warning")

    def test_failure_on_consumption_rolls_back_targets_and_warning(self):
        self._fail_and_retry("consumption")

    def _fail_and_retry(self, stage, condition=""):
        self.con.execute(
            f"CREATE TRIGGER fail_test BEFORE INSERT ON simulated_{stage} {condition} "
            "BEGIN SELECT RAISE(ABORT,'injected persistence failure'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "injected persistence failure"):
            _record_simulated(self.con, self.raw)
        self.assertFalse(self.con.in_transaction)
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.assertEqual(self.con.execute("SELECT count(*) FROM simulated_challenge").fetchone()[0], 1)
        self.con.execute("DROP TRIGGER fail_test")
        _record_simulated(self.con, self.raw)
        self.assertEqual(self.counts(), (1, 2, 1, 1))

    def test_commit_time_constraint_failure_rolls_back_everything(self):
        self.con.executescript("""
            CREATE TABLE deferred_test_failure (
                request_id TEXT REFERENCES simulated_batch(request_id)
                    DEFERRABLE INITIALLY DEFERRED
            );
            CREATE TRIGGER fail_at_commit AFTER INSERT ON simulated_consumption
            BEGIN INSERT INTO deferred_test_failure VALUES ('missing-batch'); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            _record_simulated(self.con, self.raw)
        self.assertFalse(self.con.in_transaction)
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.assertEqual(self.con.execute("SELECT count(*) FROM deferred_test_failure").fetchone()[0], 0)
        self.con.execute("DROP TRIGGER fail_at_commit")
        _record_simulated(self.con, self.raw)
        self.assertEqual(self.counts(), (1, 2, 1, 1))

    def test_concurrent_duplicate_requests_return_same_receipt(self):
        barrier = Barrier(2)

        def worker():
            with closing(_connect(self.path)) as con:
                barrier.wait(timeout=10)
                return _record_simulated(con, self.raw)

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.submit(worker), pool.submit(worker)
            self.assertEqual(a.result(timeout=15), b.result(timeout=15))
        self.assertEqual(self.counts(), (1, 2, 1, 1))

    def test_incomplete_committed_projection_refuses_retry(self):
        _record_simulated(self.con, self.raw)
        self.con.execute("DELETE FROM simulated_warning")
        with self.assertRaisesRegex(SimulatedRefusal, "incomplete or inconsistent"):
            _record_simulated(self.con, self.raw)
        self.assertEqual(self.counts(), (1, 2, 0, 1))

    def test_no_workspace_writes_or_legacy_decisions(self):
        workspace = self.path.parent / "workspace.sqlite"
        db.init_db(workspace)
        before = workspace.read_bytes()
        with closing(_connect(workspace)) as con:
            with self.assertRaisesRegex(SimulatedRefusal, "not a synthetic"):
                _record_simulated(con, self.raw)
            self.assertEqual(con.execute("SELECT count(*) FROM approvals").fetchone()[0], 0)
            self.assertEqual(con.execute("SELECT count(*) FROM decks").fetchone()[0], 0)
        self.assertEqual(workspace.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
