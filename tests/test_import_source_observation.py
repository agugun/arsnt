"""Pure scanner and read-only fluid observation tests; no parser or solver needed."""
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from arsnt.deck import import_source_observation as obs


class TestImportSourceObservation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.deck = self.base / "root.DATA"

    def write(self, rel, text):
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def nested(self):
        self.write("root.DATA", "-- INCLUDE 'ghost.inc' /\nRUNSPEC\ninclude\n 'sub/a--b.inc' / -- comment\n"
                                 "INCLUDE 'sub/a--b.inc' /\nEND\n")
        self.write("sub/a--b.inc", 'INCLUDE "shared data.inc" /\n')
        return self.write("shared data.inc", "-- just comments\n")

    def stored(self):
        before = obs.observe(self.deck)
        return {obs.SPEC_KEY: obs.record_import(before, obs.observe(self.deck))}

    def test_nested_case_root_relative_and_repeated_edges(self):
        shared = self.nested()
        s = obs.observe(self.deck)
        self.assertEqual(s["result"], "observed")
        self.assertEqual(len(s["files"]), 3)
        self.assertEqual(len(s["includes"]), 3)
        self.assertEqual(s["includes"][0]["target_file_id"], s["includes"][2]["target_file_id"])
        self.assertEqual(s["files"][2]["sha256"], hashlib.sha256(shared.read_bytes()).hexdigest())
        self.assertEqual(s["files"][2]["size_bytes"], shared.stat().st_size)
        self.assertEqual(s, obs.observe(self.deck))
        serialized = json.dumps(s)
        for secret in (str(self.base), "root.DATA", "a--b.inc", "shared data.inc", "ghost.inc"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(obs.compare_current(self.deck, self.stored())["result"], "matches_observation")

    def test_changed_nested_bytes_with_unchanged_root(self):
        shared = self.nested()
        spec = self.stored()
        root = self.deck.read_bytes()
        shared.write_text("-- modified\n")
        self.assertEqual(self.deck.read_bytes(), root)
        self.assertEqual(obs.compare_current(self.deck, spec)["result"], "differs_from_observation")
        changed = obs.record_import(spec[obs.SPEC_KEY]["before"], obs.observe(self.deck))
        self.assertEqual(changed["result"], "not_evaluated")
        self.assertEqual(changed["reason"], "source_observation_changed_during_import")
        # A new current match must not rehabilitate an incomplete historical bracket.
        self.assertEqual(obs.compare_current(self.deck, {obs.SPEC_KEY: changed})["result"], "not_evaluated")

    def test_missing_and_symlink_replacement(self):
        shared = self.nested()
        spec = self.stored()
        shared.unlink()
        s = obs.compare_current(self.deck, spec)
        self.assertEqual(s["result"], "not_evaluated")
        self.assertIn("source_missing", {i["reason"] for i in s["current"]["issues"]})
        other = self.write("other.inc", "-- just comments\n")
        shared.symlink_to(other)
        s = obs.compare_current(self.deck, spec)
        self.assertEqual(s["result"], "not_evaluated")
        self.assertIn("symlink_or_noncanonical_path", {i["reason"] for i in s["current"]["issues"]})
        self.assertIsNone(s["current"]["files"][-1]["sha256"])

    def test_symlinked_parent_refused_without_reading(self):
        self.write("root.DATA", "INCLUDE 'alias/a.inc' /\n")
        real = self.write("real/a.inc", "PVTO\n")
        (self.base / "alias").symlink_to(real.parent, target_is_directory=True)
        s = obs.observe(self.deck)
        self.assertEqual(s["result"], "not_evaluated")
        self.assertIn("symlink_or_noncanonical_path", {i["reason"] for i in s["issues"]})
        self.assertIsNone(s["files"][-1]["sha256"])

    def test_cycle_and_unsupported_external_directives(self):
        self.write("root.DATA", "INCLUDE 'a.inc' /\n")
        self.write("a.inc", "INCLUDE 'root.DATA' /\n")
        s = obs.observe(self.deck)
        self.assertEqual(s["result"], "not_evaluated")
        self.assertIn("include_cycle", {i["reason"] for i in s["issues"]})
        self.write("root.DATA", "PATHS\n '$A' '../private' /\n/\nINCLUDE '$A/pvt.inc' /\n"
                                "INCLUDE '../private.inc' /\nGDFILE\n 'grid' /\n")
        s = obs.observe(self.deck)
        self.assertEqual(s["result"], "not_evaluated")
        self.assertEqual(len(s["files"]), 1)
        self.assertTrue({"unsupported_directive_paths", "unsupported_include_name", "external_include_name",
                         "unsupported_directive_gdfile"} <= {i["reason"] for i in s["issues"]})
        self.assertNotIn("private", json.dumps(s))

    def test_malformed_and_unsupported_include_syntax(self):
        for text, reason in [
            ("INCLUDE\n 'pvt.inc\n", "unsupported_quote_syntax"),
            ("INCLUDE 'pvt.inc'\n", "unterminated_include_record"),
            ("INCLUDE 'pvt.inc' 1 /\n", "unsupported_include_record"),
            ("INCLUDE sub/a.inc /\n", "unsupported_include_record"),
            ("END\nINCLUDE 'pvt.inc' /\n", "text_after_end"),
            ("SKIP\nINCLUDE 'pvt.inc' /\n", "unsupported_directive_skip"),
            ("INCLUDE 'a''b' /\n", "unsupported_quote_syntax"),
        ]:
            with self.subTest(text=text):
                self.write("root.DATA", text)
                s = obs.observe(self.deck)
                self.assertEqual(s["result"], "not_evaluated")
                self.assertIn(reason, {i["reason"] for i in s["issues"]})

    def test_limits_are_explicit_and_no_partial_digest_claimed(self):
        self.nested()
        with patch.dict(obs.LIMITS, {"files": 2}):
            s = obs.observe(self.deck)
            self.assertEqual(s["result"], "not_evaluated")
            self.assertIn("include_scan_limit", {i["reason"] for i in s["issues"]})
        with patch.dict(obs.LIMITS, {"bytes": 1}):
            s = obs.observe(self.deck)
            self.assertIn("include_byte_limit", {i["reason"] for i in s["issues"]})
            self.assertIsNone(s["files"][0]["sha256"])
        with patch.dict(obs.LIMITS, {"line_bytes": 5}):
            s = obs.observe(self.deck)
            self.assertIn("include_byte_or_line_limit", {i["reason"] for i in s["issues"]})
            self.assertIsNone(s["files"][0]["sha256"])
        with patch.dict(obs.LIMITS, {"edges": 1}):
            s = obs.observe(self.deck)
            self.assertIn("include_edge_limit", {i["reason"] for i in s["issues"]})

    def test_diagnostic_exception_yields_unavailable_record(self):
        self.nested()
        with patch.object(obs, "_observe", side_effect=RuntimeError("private path")):
            failed = obs.observe(self.deck)
        self.assertEqual(failed["result"], "not_evaluated")
        self.assertIn("diagnostic_capture_error", {i["reason"] for i in failed["issues"]})
        self.assertNotIn("private path", json.dumps(failed))
        with patch.object(obs, "record_import", side_effect=RuntimeError("capture failed")):
            record = obs.capture_import(failed, failed)
        self.assertEqual(record["result"], "not_evaluated")
        self.assertEqual(obs.compare_current(self.deck, {obs.SPEC_KEY: record})["reason"],
                         "incomplete_include_observation")

    def test_historical_or_corrupt_observation_is_not_reconstructed(self):
        self.nested()
        self.assertEqual(obs.compare_current(self.deck, {})["reason"], "import_observation_missing")
        spec = self.stored()
        spec[obs.SPEC_KEY]["sha256"] = "f" * 64
        self.assertEqual(obs.compare_current(self.deck, spec)["reason"], "invalid_import_observation")
        self.assertEqual(obs.compare_current(self.deck, {obs.SPEC_KEY: 1})["reason"], "invalid_import_observation")

    def test_read_only_registered_root_revision_lookup(self):
        shared = self.nested()
        spec = self.stored()
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.executescript("CREATE TABLE files(id INTEGER, path TEXT, kind TEXT, sha256 TEXT); "
                          "CREATE TABLE fluid_model_versions(id INTEGER, origin TEXT, spec_json TEXT, "
                          "source_deck_file_id INTEGER);")
        con.execute("INSERT INTO files VALUES(1, ?, 'deck', ?)",
                    (str(self.deck), hashlib.sha256(self.deck.read_bytes()).hexdigest()))
        con.executemany("INSERT INTO fluid_model_versions VALUES(?, ?, ?, 1)",
                        [(1, "imported", json.dumps(spec)), (2, "imported", None), (3, "built", json.dumps(spec))])
        con.commit()
        con.execute("BEGIN")
        changes = con.total_changes
        self.assertEqual(obs.read_fluid_import_observation(con, 1)["result"], "matches_observation")
        self.assertEqual(obs.read_fluid_import_observation(con, 2)["reason"], "import_observation_missing")
        self.assertEqual(obs.read_fluid_import_observation(con, 3)["reason"], "not_direct_deck_import")
        shared.write_text("-- changed\n")
        self.assertEqual(obs.read_fluid_import_observation(con, 1)["result"], "differs_from_observation")
        self.assertTrue(con.in_transaction)
        self.assertEqual(con.total_changes, changes)
        con.execute("UPDATE files SET sha256=? WHERE id=1", ("f" * 64,))
        self.assertEqual(obs.read_fluid_import_observation(con, 1)["reason"],
                         "registered_root_differs_from_import_observation")
        con.rollback()


if __name__ == "__main__":
    unittest.main()
