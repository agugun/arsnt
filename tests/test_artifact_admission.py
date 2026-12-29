"""Real disposable Linux filesystem tests; no protected deployment claim."""
import hashlib
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arsnt.core import artifact_admission as a


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux candidate only")
class TestArtifactAdmission(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "private"
        self.store.mkdir(mode=0o700)
        self.fd = os.open(self.store, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self.addCleanup(os.close, self.fd)
        self.raw = b"synthetic immutable engineering artifact\n"
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.receipt = a.ArtifactReceipt(self.digest, len(self.raw))
        self.target = self.store / ("sha256-" + self.digest)

    def _admit(self, raw=None, digest=None):
        return a.admit_artifact_bytes(self.fd, self.raw if raw is None else raw,
                                      claimed_sha256=self.digest if digest is None else digest)

    def _assert_empty(self):
        self.assertEqual(list(self.store.iterdir()), [])

    def test_admit_readback_and_exact_retry_no_replacement(self):
        self.assertEqual(self._admit(), self.receipt)
        self.assertEqual(a.read_admitted_bytes(self.fd, self.receipt), self.raw)
        inode = self.target.stat().st_ino
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o400)
        self.assertEqual(self._admit(), self.receipt)
        self.assertEqual(self.target.stat().st_ino, inode)
        self.assertEqual(list(self.store.iterdir()), [self.target])

    def test_invalid_bound_digest_and_claimed_path_refused_without_writes(self):
        for raw, digest in ((b"", self.digest), (b"x" * (a.MAX_ARTIFACT_BYTES + 1), self.digest),
                            (self.raw, "../escape"), (self.raw, "0" * 64),
                            (bytearray(self.raw), self.digest)):
            with self.subTest(digest=digest, length=len(raw)):
                with self.assertRaises(a.ArtifactAdmissionError):
                    self._admit(raw, digest)
                self._assert_empty()

    def test_private_directory_descriptor_required(self):
        self.store.chmod(0o777)
        with self.assertRaises(a.ArtifactAdmissionError):
            self._admit()
        self.store.chmod(0o700)
        self._assert_empty()
        regular = self.root / "not-a-directory"
        regular.write_bytes(b"data")
        fd = os.open(regular, os.O_RDONLY)
        try:
            with self.assertRaises(a.ArtifactAdmissionError):
                a.admit_artifact_bytes(fd, self.raw, claimed_sha256=self.digest)
        finally:
            os.close(fd)

    def test_existing_symlink_is_not_followed_or_replaced(self):
        external = self.root / "outside"
        external.write_bytes(self.raw)
        self.target.symlink_to(external)
        with self.assertRaises(a.ArtifactAdmissionError):
            self._admit()
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(external.read_bytes(), self.raw)
        self.assertEqual(list(self.store.iterdir()), [self.target])

    def test_existing_fifo_or_directory_refused(self):
        os.mkfifo(self.target, 0o400)
        with self.assertRaises(a.ArtifactAdmissionError):
            self._admit()
        self.target.unlink()
        self.target.mkdir()
        with self.assertRaises(a.ArtifactAdmissionError):
            self._admit()
        self.assertTrue(self.target.is_dir())
        self.assertEqual(list(self.store.iterdir()), [self.target])

    def test_corrupt_same_length_readonly_object_refused_not_overwritten(self):
        self.target.write_bytes(b"x" * len(self.raw))
        self.target.chmod(0o400)
        with self.assertRaises(a.ArtifactAdmissionError):
            self._admit()
        with self.assertRaises(a.ArtifactAdmissionError):
            a.read_admitted_bytes(self.fd, self.receipt)
        self.assertEqual(self.target.read_bytes(), b"x" * len(self.raw))

    def test_receipt_substitution_or_same_uid_mutation_refused(self):
        self._admit()
        with self.assertRaises(a.ArtifactAdmissionError):
            a.read_admitted_bytes(self.fd, a.ArtifactReceipt(self.digest, len(self.raw) + 1))
        self.target.chmod(0o600)
        with self.assertRaises(a.ArtifactAdmissionError):
            a.read_admitted_bytes(self.fd, self.receipt)
        self.target.write_bytes(b"changed")
        self.target.chmod(0o400)
        with self.assertRaises(a.ArtifactAdmissionError):
            a.read_admitted_bytes(self.fd, self.receipt)

    def test_hardlink_alias_refused(self):
        self._admit()
        alias = self.root / "alias"
        os.link(self.target, alias)
        with self.assertRaises(a.ArtifactAdmissionError):
            a.read_admitted_bytes(self.fd, self.receipt)
        with self.assertRaises(a.ArtifactAdmissionError):
            self._admit()

    def test_link_failure_leaves_no_partial_object(self):
        with patch.object(a.os, "link", side_effect=OSError("synthetic link failure")):
            with self.assertRaises(a.ArtifactAdmissionError):
                self._admit()
        self._assert_empty()

    def test_staged_file_sync_failure_leaves_no_published_object(self):
        with patch.object(a.os, "fsync", side_effect=OSError("synthetic file sync failure")):
            with self.assertRaises(a.ArtifactAdmissionError):
                self._admit()
        self._assert_empty()

    def test_directory_sync_failure_returns_no_success_and_exact_retry_verifies(self):
        fsync = os.fsync
        def fail_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("synthetic sync failure")
            fsync(fd)
        with patch.object(a.os, "fsync", side_effect=fail_directory):
            with self.assertRaises(a.ArtifactAdmissionError):
                self._admit()
        # Publication may have occurred; no receipt was returned.
        self.assertEqual(list(self.store.iterdir()), [self.target])
        self.assertEqual(self._admit(), self.receipt)
        self.assertEqual(a.read_admitted_bytes(self.fd, self.receipt), self.raw)

    def test_open_directory_anchor_not_user_path(self):
        moved = self.root / "moved"
        self.store.rename(moved)
        self.store.mkdir(mode=0o700)
        self.assertEqual(self._admit(), self.receipt)
        self.assertEqual(list(self.store.iterdir()), [])
        self.assertEqual((moved / self.target.name).read_bytes(), self.raw)
        self.assertEqual(a.read_admitted_bytes(self.fd, self.receipt), self.raw)


if __name__ == "__main__":
    unittest.main()
