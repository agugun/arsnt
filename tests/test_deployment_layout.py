"""Pure parser regressions and opt-in owner layout in disposable Ubuntu."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from arsnt.core import db
from arsnt.core.deployment_layout import (
    DeploymentLayoutError, MAX_BUNDLE_BYTES, MAX_MANIFEST,
    audit_deployment_layout, parse_bundle_manifest,
)
from tests.test_fixed_fluid_invocation import _ubuntu_lab


def _entry(raw):
    return {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)}


def _encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _manifest():
    return {"schema": "arsnt.launcher-bundle.v1", "interpreter": _entry(b"python"),
            "files": {"supervisor.py": _entry(b"script"), "workspace.json": _entry(b"{}"),
                      "arsnt/__init__.py": _entry(b"")}}


class ManifestTests(unittest.TestCase):
    def test_canonical_manifest(self):
        data = _manifest()
        self.assertEqual(parse_bundle_manifest(_encode(data)), data)

    def test_no_duplicate_or_noncanonical_or_bad_types(self):
        raw = _encode(_manifest())
        for data in (raw + b" ", raw.replace(b'"schema":', b'"schema":"other","schema":'),
                     b"[]", b"{}" , b"\xff", b"x"*(MAX_MANIFEST+1), bytearray(raw)):
            with self.subTest(data=type(data)), self.assertRaises(DeploymentLayoutError):
                parse_bundle_manifest(data)

    def test_no_unsafe_relative_paths_or_conflicts(self):
        for path in ("/tmp/x", "../x", "a/../x", "a//x", "a/./x", "a\\b", "a\x00b",
                     "manifest.json", "manifest.json/x", "supervisor.py/child"):
            obj = _manifest()
            obj["files"][path] = _entry(b"x")
            with self.subTest(path=path), self.assertRaises(DeploymentLayoutError):
                parse_bundle_manifest(_encode(obj))

    def test_bounds_and_required_files(self):
        for change in ("missing", "empty", "digest", "size", "total", "interpreter", "unknown"):
            obj = _manifest()
            if change == "missing":
                del obj["files"]["supervisor.py"]
            elif change == "empty":
                obj["files"]["workspace.json"] = _entry(b"")
            elif change == "digest":
                obj["files"]["supervisor.py"]["sha256"] = "A"*64
            elif change == "size":
                obj["files"]["supervisor.py"]["size_bytes"] = True
            elif change == "total":
                obj["files"]["supervisor.py"]["size_bytes"] = MAX_BUNDLE_BYTES
            elif change == "interpreter":
                obj["interpreter"] = _entry(b"")
            else:
                obj["extra"] = True
            with self.subTest(change=change), self.assertRaises(DeploymentLayoutError):
                parse_bundle_manifest(_encode(obj))

    def test_root_or_same_identity_refused_before_path_open(self):
        for core, modeler in ((0, 65534), (65532, 65532), (True, 65534)):
            with self.assertRaises(DeploymentLayoutError):
                audit_deployment_layout(bundle_path="/absent", interpreter_path="/absent",
                                        workspace_path="/absent", core_uid=core, core_gid=65532,
                                        modeler_uid=modeler)


# Test script is not an installed entry point. Parent chooses paths and
# identities for the fixture; arbitrary user args never granted permission.
_RUN = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from arsnt.core.deployment_layout import audit_deployment_layout, DeploymentLayoutError
try:
    result = audit_deployment_layout(**json.loads(sys.argv[2]))
except DeploymentLayoutError:
    print('{"result":"refused"}')
    sys.exit(2)
print(json.dumps(result))
"""


@unittest.skipUnless(_ubuntu_lab(), "explicit disposable root Ubuntu UID lab only")
class UbuntuDeploymentLayoutTests(unittest.TestCase):
    CORE, MODELER = 65532, 65534

    def setUp(self):
        # /lab is dedicated root-owned CI tmpfs, NOT /tmp (unsafe ancestors).
        # Never provision directories on an actual host.
        self.assertTrue(Path("/lab").is_dir(), "disposable /lab mount required")
        tmp = TemporaryDirectory(prefix="arsnt-layout-", dir="/lab")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.root.chmod(0o755)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir(mode=0o755)
        (self.bundle / "arsnt").mkdir(mode=0o755)
        self.files = {"supervisor.py": b"fixture only\n", "workspace.json": b"{}",
                      "arsnt/__init__.py": b""}
        for filename, data in self.files.items():
            p = self.bundle / filename
            p.write_bytes(data)
            p.chmod(0o444)
        self.interpreter = Path(sys.executable).resolve()
        info = {"schema": "arsnt.launcher-bundle.v1",
                "interpreter": _entry(self.interpreter.read_bytes()),
                "files": {name: _entry(raw) for name, raw in self.files.items()}}
        self.manifest = self.bundle / "manifest.json"
        self.manifest.write_bytes(_encode(info))
        self.manifest.chmod(0o444)
        self.workspace = self.root / "private"
        self.workspace.mkdir(mode=0o700)
        store = self.workspace / "store"
        store.mkdir(mode=0o700)
        path = self.workspace / "model.db"
        db.init_db(path)
        path.chmod(0o600)
        for p in (self.workspace, store, path):
            os.chown(p, self.CORE, self.CORE)
        self.kwargs = {"bundle_path": str(self.bundle), "interpreter_path": str(self.interpreter),
                       "workspace_path": str(self.workspace), "core_uid": self.CORE,
                       "core_gid": self.CORE, "modeler_uid": self.MODELER}

    def run_audit(self, uid=None, **changes):
        uid = self.CORE if uid is None else uid
        return subprocess.run([sys.executable, "-I", "-S", "-B", "-c", _RUN,
                               str(Path(__file__).resolve().parents[1]), json.dumps({**self.kwargs, **changes})],
                              cwd="/", env={"PATH": "/usr/bin:/bin"}, capture_output=True,
                              close_fds=True, timeout=10, user=uid, group=uid, extra_groups=[], umask=0o077)

    def refused(self, **changes):
        result = self.run_audit(**changes)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"result": "refused"})

    def test_owner_controlled_layout_and_actual_identity(self):
        r = self.run_audit()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {
            "result": "layout_checked",
            "manifest_sha256": hashlib.sha256(self.manifest.read_bytes()).hexdigest(),
            "acceptance_enabled": False,
        })
        self.refused(uid=self.MODELER)
        self.refused(bundle_path=str(self.bundle) + "/.")
        self.refused(interpreter_path="/usr/bin/python3")  # Ubuntu symlink
        self.refused(workspace_path=str(self.workspace / "store"))

    def test_bundle_tamper_extra_alias_permissions_and_symlink(self):
        p = self.bundle / "supervisor.py"
        p.chmod(0o644)
        p.write_bytes(b"changed")
        self.refused()
        p.write_bytes(self.files["supervisor.py"])
        p.chmod(0o666)
        self.refused()
        p.chmod(0o444)
        extra = self.bundle / "extra.py"
        extra.write_text("shadow")
        self.refused()
        extra.unlink()
        os.link(p, extra)
        self.refused()
        extra.unlink()
        p.unlink()
        p.symlink_to(self.bundle / "workspace.json")
        self.refused()
        p.unlink()
        p.write_bytes(self.files["supervisor.py"])
        p.chmod(0o444)
        self.root.chmod(0o777)
        self.refused()
        self.root.chmod(0o755)
        self.assertEqual(self.run_audit().returncode, 0)

    def test_workspace_mode_and_sidecar_metadata(self):
        # Synthetic only; #700/#704 test live WAL/SHM separately.
        path = self.workspace / "model.db"
        path.chmod(0o644)
        self.refused()
        path.chmod(0o600)
        side = self.workspace / "model.db-wal"
        side.write_bytes(b"fixture")
        side.chmod(0o600)
        self.refused()  # root-owned sidecar, not Core
        os.chown(side, self.CORE, self.CORE)
        self.assertEqual(self.run_audit().returncode, 0)
        side.unlink()
        side.symlink_to(path)
        self.refused()


if __name__ == "__main__":
    unittest.main()
