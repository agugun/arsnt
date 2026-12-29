"""Regression tests for the owned SQLite transaction boundary (#675)."""
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from arsnt.core import db


class TestTransactionCleanup(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "transaction.sqlite"
        self.con = db.connect(self.path, create=True)
        self.addCleanup(self.con.close)
        self.con.executescript("""
            CREATE TABLE parent (id INTEGER PRIMARY KEY);
            CREATE TABLE child (
                id INTEGER PRIMARY KEY,
                parent_id INTEGER REFERENCES parent(id) DEFERRABLE INITIALLY DEFERRED
            );
        """)

    def _assert_clean_and_reusable(self):
        self.assertFalse(self.con.in_transaction)
        self.assertEqual(self.con.execute("SELECT count(*) FROM parent").fetchone()[0], 0)
        self.assertEqual(self.con.execute("SELECT count(*) FROM child").fetchone()[0], 0)
        with db.transaction(self.con):
            self.con.execute("INSERT INTO parent VALUES (1)")
            self.con.execute("INSERT INTO child VALUES (1,1)")
        self.assertFalse(self.con.in_transaction)
        other = sqlite3.connect(self.path)
        try:
            self.assertEqual(other.execute("SELECT count(*) FROM child").fetchone()[0], 1)
        finally:
            other.close()

    def test_deferred_foreign_key_commit_failure_rolls_back(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with db.transaction(self.con):
                self.con.execute("INSERT INTO parent VALUES (1)")
                self.con.execute("INSERT INTO child VALUES (1,2)")
        self._assert_clean_and_reusable()

    def test_busy_commit_rolls_back(self):
        self.con.execute("PRAGMA journal_mode=DELETE")
        self.con.execute("PRAGMA busy_timeout=0")
        other = db.connect(self.path)
        try:
            other.execute("BEGIN")
            other.execute("SELECT * FROM parent").fetchall()
            with self.assertRaises(sqlite3.OperationalError) as failure:
                with db.transaction(self.con):
                    self.con.execute("INSERT INTO parent VALUES (1)")
            self.assertEqual(failure.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)
            self.assertFalse(self.con.in_transaction)
            self.assertEqual(other.execute("SELECT count(*) FROM parent").fetchone()[0], 0)
        finally:
            other.close()
        self._assert_clean_and_reusable()

    def test_body_exception_preserves_original(self):
        failure = ValueError("body failed")
        with self.assertRaises(ValueError) as raised:
            with db.transaction(self.con):
                self.con.execute("INSERT INTO parent VALUES (1)")
                raise failure
        self.assertIs(raised.exception, failure)
        self._assert_clean_and_reusable()

    def test_automatic_sqlite_rollback_preserves_original(self):
        self.con.execute("CREATE TRIGGER abort_child BEFORE INSERT ON child "
                         "BEGIN SELECT RAISE(ROLLBACK, 'forced rollback'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "forced rollback"):
            with db.transaction(self.con):
                self.con.execute("INSERT INTO parent VALUES (1)")
                self.con.execute("INSERT INTO child VALUES (1,1)")
        self.con.execute("DROP TRIGGER abort_child")
        self._assert_clean_and_reusable()

    def test_interrupt_rolls_back(self):
        with self.assertRaises(KeyboardInterrupt):
            with db.transaction(self.con):
                self.con.execute("INSERT INTO parent VALUES (1)")
                raise KeyboardInterrupt()
        self._assert_clean_and_reusable()

    def test_rollback_failure_discards_connection_and_preserves_error(self):
        def deny_rollback(action, arg1, arg2, db_name, source):
            if action == sqlite3.SQLITE_TRANSACTION and arg1 == "ROLLBACK":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        failure = ValueError("original failure")
        with self.assertRaises(ValueError) as raised:
            with db.transaction(self.con):
                self.con.execute("INSERT INTO parent VALUES (1)")
                self.con.set_authorizer(deny_rollback)
                raise failure
        self.assertIs(raised.exception, failure)
        self.assertTrue(any("rollback failed" in note for note in failure.__notes__))
        with self.assertRaises(sqlite3.ProgrammingError):
            self.con.execute("SELECT 1")
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)
        self._assert_clean_and_reusable()

    def test_failed_begin_does_not_rollback_callers_transaction(self):
        with db.transaction(self.con):
            self.con.execute("INSERT INTO parent VALUES (1)")
            with self.assertRaises(sqlite3.OperationalError):
                with db.transaction(self.con):
                    self.fail("nested BEGIN unexpectedly succeeded")
            self.assertTrue(self.con.in_transaction)
        self.assertEqual(self.con.execute("SELECT count(*) FROM parent").fetchone()[0], 1)

    def test_atomic_joins_caller_and_propagates_failure(self):
        with self.assertRaises(ValueError):
            with db.transaction(self.con):
                self.con.execute("INSERT INTO parent VALUES (1)")
                with db.atomic(self.con):
                    self.con.execute("INSERT INTO child VALUES (1,1)")
                    raise ValueError("nested failure")
        self._assert_clean_and_reusable()

    def test_atomic_owned_commit_failure_rolls_back(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with db.atomic(self.con):
                self.con.execute("INSERT INTO child VALUES (1,2)")
        self._assert_clean_and_reusable()


if __name__ == "__main__":
    unittest.main()
