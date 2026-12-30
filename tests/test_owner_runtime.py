"""Real local tree measurement with mocked owner identity/ancestor checks."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arsnt.core import deployment_layout
from arsnt.core.owner_runtime import audit_owner_managed_runtime, parse_runtime_manifest


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


class OwnerRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "bin").mkdir(mode=0o755)
        self.python = self.root / "bin/python3"
        self.python.write_bytes(b"interpreter fixture")
        self.python.chmod(0o555)
        self.dependency = self.root / "dependency.dat"
        self.dependency.write_bytes(b"managed dependency")
        self.dependency.chmod(0o444)
        self.manifest = {"schema": "arsnt.owner-managed-runtime.v1", "files": {
            str(path.relative_to(self.root)): {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                              "size_bytes": path.stat().st_size}
            for path in (self.python, self.dependency)}}
        self.raw = canonical(self.manifest)
        (self.root / "manifest.json").write_bytes(self.raw)
        self.pin = hashlib.sha256(self.raw).hexdigest()
        self.guard = self.enterContext(patch("arsnt.core.owner_runtime._require_owner_supervisor"))
        self.enterContext(patch("arsnt.core.owner_runtime._root_directory", self.open_root))
        # Substitute test UID only; keep actual mode/nlink/type checks.
        old_dir, old_file = deployment_layout._directory, deployment_layout._regular
        self.enterContext(patch.object(deployment_layout, "_directory",
            side_effect=lambda st, uid, *a, **kw: old_dir(st, os.geteuid(), *a, **kw)))
        self.enterContext(patch.object(deployment_layout, "_regular",
            side_effect=lambda st, uid, *a, **kw: old_file(st, os.geteuid(), *a, **kw)))

    @contextmanager
    def open_root(self, parts):
        self.assertEqual(Path("/" + "/".join(parts)), self.root)
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield fd
        finally:
            os.close(fd)

    def audit(self, **updates):
        args = {"runtime_path": str(self.root), "expected_manifest_sha256": self.pin,
                "interpreter_path": str(self.python)}
        return audit_owner_managed_runtime(**{**args, **updates})

    def test_exact_tree_and_fixed_interpreter(self):
        self.assertEqual(self.audit(), {"result": "managed_runtime_checked", "manifest_sha256": self.pin,
                         "interpreter_path": str(self.python), "acceptance_enabled": False})
        with self.assertRaises(ValueError):
            self.audit(interpreter_path=str(self.root / "alternate"))
        with self.assertRaises(ValueError):
            self.audit(expected_manifest_sha256="0"*64)

    def test_missing_extra_mutated_and_writable_runtime_files(self):
        spare = self.root / "unlisted.py"
        spare.write_bytes(b"x")
        with self.assertRaises(ValueError):
            self.audit()
        spare.unlink()
        self.dependency.chmod(0o666)
        with self.assertRaises(ValueError):
            self.audit()
        self.dependency.chmod(0o644)
        self.dependency.write_bytes(b"changed dependency")
        with self.assertRaises(ValueError):
            self.audit()
        self.dependency.unlink()
        with self.assertRaises(ValueError):
            self.audit()

    def test_symlinks_and_hardlinks_refused(self):
        alias = self.root / "alias"
        os.link(self.dependency, alias)
        with self.assertRaises(ValueError):
            self.audit()
        alias.unlink()
        self.python.unlink()
        self.python.symlink_to(self.dependency)
        with self.assertRaises(ValueError):
            self.audit()

    def test_nonexecutable_and_nonowner_refused(self):
        self.python.chmod(0o444)
        with self.assertRaisesRegex(ValueError, "executable"):
            self.audit()
        self.guard.side_effect = ValueError("wrong owner")
        with self.assertRaisesRegex(ValueError, "wrong owner"):
            self.audit()

    def test_manifest_format_and_bounds(self):
        files = self.manifest["files"]
        for value in (self.raw+b" ", b"x"*(1024*1024+1),
                      canonical({**self.manifest, "files": {}}),
                      canonical({**self.manifest, "files": {**files, "../other": files["dependency.dat"]}}),
                      canonical({**self.manifest, "files": {**files, "manifest.json": files["dependency.dat"]}}),
                      canonical({**self.manifest, "files": {**files, "dependency.dat": {"sha256": "a"*64, "size_bytes": True}}}),
                      canonical({**self.manifest, "files": {**files, "dependency.dat": {"sha256": "a"*64, "size_bytes": 256*1024*1024+1}}})):
            with self.subTest(value=value[:40]), self.assertRaises(ValueError):
                parse_runtime_manifest(value)
