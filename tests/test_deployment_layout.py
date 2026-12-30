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
    MAX_WORKSPACE_CONFIG, audit_deployment_layout, audit_enrolled_workspace,
    parse_bundle_manifest, parse_workspace_enrollment,
)
from tests.test_fixed_fluid_invocation import _ubuntu_lab
from tests.test_atomic_fluid_draft import _HEADER, _tables


def _entry(raw):
    return {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)}


def _encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _manifest():
    return {"schema": "arsnt.launcher-bundle.v1", "interpreter": _entry(b"python"),
            "files": {"supervisor.py": _entry(b"script"), "workspace.json": _entry(b"{}"),
                      "arsnt/__init__.py": _entry(b"")}}


def _enrollment(path="/lab/private", core=65532, modeler=65534):
    return {"schema": "arsnt.launcher-workspace.v1", "enrollment_id": "a"*64,
            "workspace_path": path, "core_uid": core, "core_gid": core, "modeler_uid": modeler}


class ManifestTests(unittest.TestCase):
    def test_workspace_config_canonical_and_exact_fields(self):
        config = _enrollment()
        raw = _encode(config)
        self.assertEqual(parse_workspace_enrollment(raw), config)
        for invalid in (raw + b" ", b"{}", b"\xff", b"x"*(MAX_WORKSPACE_CONFIG+1),
                        raw.replace(b'"schema":', b'"schema":"duplicate","schema":'),
                        _encode({**config, "path": "/other"})):
            with self.subTest(raw=invalid[:40]), self.assertRaises(DeploymentLayoutError):
                parse_workspace_enrollment(invalid)

    def test_workspace_config_rejects_bad_path_identity_and_enrollment(self):
        config = _enrollment()
        for changed in ({"workspace_path": "/lab/../private"}, {"workspace_path": "relative"},
                        {"core_uid": True}, {"core_uid": 0}, {"core_gid": -1},
                        {"modeler_uid": config["core_uid"]}, {"modeler_uid": 2**32-1},
                        {"enrollment_id": "A"*64}, {"enrollment_id": None}, {"schema": "other"}):
            with self.subTest(changed=changed), self.assertRaises(DeploymentLayoutError):
                parse_workspace_enrollment(_encode({**config, **changed}))

    def test_enrolled_audit_refuses_missing_or_invalid_pin(self):
        for pin in (None, "", True, "A"*64):
            with self.subTest(pin=pin), self.assertRaisesRegex(DeploymentLayoutError, "manifest pin"):
                audit_enrolled_workspace(expected_manifest_sha256=pin, bundle_path="/absent",
                                         interpreter_path="/absent", workspace_path="/absent",
                                         core_uid=65532, core_gid=65532, modeler_uid=65534)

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
from arsnt.core.deployment_layout import audit_deployment_layout, audit_enrolled_workspace, DeploymentLayoutError
try:
    kwargs = json.loads(sys.argv[2])
    audit = audit_enrolled_workspace if "expected_manifest_sha256" in kwargs else audit_deployment_layout
    result = audit(**kwargs)
except DeploymentLayoutError:
    print('{"result":"refused"}')
    sys.exit(2)
print(json.dumps(result))
"""


# Fixed test operations only. Arguments are selected by the disposable
# fixture owner; none of this script is an installed public launcher.
_RUN_CORE = r"""
import hashlib, json, os, sys
sys.path.insert(0, sys.argv[1])
from arsnt.core.enrolled_core import EnrolledCoreSettings, prepare_enrolled_job, submit_enrolled_job
from arsnt.core.deployment_layout import audit_enrolled_workspace
from arsnt.core.artifact_admission import admit_artifact_bytes, MAX_ARTIFACT_BYTES
from arsnt.core.launcher_job import create_launcher_job
try:
    config = json.loads(sys.argv[2])
    settings = EnrolledCoreSettings(**config)
    operation = sys.argv[3]
    if operation == "provision":
        # Fixture-only owner-selected input. Not a new production operation.
        workspace = audit_enrolled_workspace(**config)["workspace_sha256"]
        data = sys.stdin.buffer.read(MAX_ARTIFACT_BYTES+1)
        fd = os.open(settings.workspace_path + "/store", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            receipt = admit_artifact_bytes(fd, data, claimed_sha256=hashlib.sha256(data).hexdigest())
            answer = create_launcher_job(fd, receipt, workspace_sha256=workspace,
                                         generation_id="b"*32, model_name="enrolled fixture")
        finally:
            os.close(fd)
    elif operation == "prepare":
        if sys.stdin.buffer.read(1):
            raise ValueError("unexpected request")
        answer = prepare_enrolled_job(settings, sys.argv[4].encode("ascii"))
    elif operation == "submit":
        answer = json.dumps(submit_enrolled_job(settings, sys.argv[4].encode("ascii"),
                                                sys.stdin.buffer)).encode()
    else:
        raise ValueError("unknown test operation")
    sys.stdout.buffer.write(answer)
except Exception:
    print('{"result":"refused"}')
    sys.exit(2)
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

    def write_enrollment(self, raw):
        # Disposable fixture owner updates config and manifest together.
        config = self.bundle / "workspace.json"
        config.chmod(0o644)
        config.write_bytes(raw)
        config.chmod(0o444)
        info = json.loads(self.manifest.read_bytes())
        info["files"]["workspace.json"] = _entry(raw)
        self.manifest.chmod(0o644)
        self.manifest.write_bytes(_encode(info))
        self.manifest.chmod(0o444)
        return hashlib.sha256(self.manifest.read_bytes()).hexdigest()

    def test_enrolled_identity_from_exact_measured_config(self):
        raw = _encode(_enrollment(str(self.workspace), self.CORE, self.MODELER))
        pin = self.write_enrollment(raw)
        result = self.run_audit(expected_manifest_sha256=pin)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "result": "layout_checked", "manifest_sha256": pin,
            "workspace_sha256": hashlib.sha256(raw).hexdigest(), "acceptance_enabled": False,
        })
        self.refused(expected_manifest_sha256=pin, uid=self.MODELER)
        self.refused(expected_manifest_sha256="0"*64)
        # A new owner-enrolled manifest for unchanged workspace config
        # preserves the workspace identity across a code-only update.
        supervisor = self.bundle / "supervisor.py"
        supervisor.chmod(0o644)
        supervisor.write_bytes(b"updated fixture\n")
        supervisor.chmod(0o444)
        info = json.loads(self.manifest.read_bytes())
        info["files"]["supervisor.py"] = _entry(supervisor.read_bytes())
        self.manifest.chmod(0o644)
        self.manifest.write_bytes(_encode(info))
        self.manifest.chmod(0o444)
        new_pin = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        self.refused(expected_manifest_sha256=pin)
        updated = self.run_audit(expected_manifest_sha256=new_pin)
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(json.loads(updated.stdout)["workspace_sha256"], hashlib.sha256(raw).hexdigest())

    def test_enrolled_workspace_mismatch_and_bad_config_refuse(self):
        config = _enrollment(str(self.workspace), self.CORE, self.MODELER)
        for raw in (_encode({**config, "workspace_path": str(self.workspace) + "/store"}),
                    _encode({**config, "core_gid": self.CORE + 1}),
                    _encode({**config, "modeler_uid": self.MODELER - 1}),
                    _encode(config) + b" ", b"x"*(MAX_WORKSPACE_CONFIG+1)):
            with self.subTest(raw=raw[:80]):
                pin = self.write_enrollment(raw)
                self.refused(expected_manifest_sha256=pin)

    def run_core(self, operation, pin, job=b"", data=b"", uid=None):
        uid = self.CORE if uid is None else uid
        kwargs = {**self.kwargs, "expected_manifest_sha256": pin}
        return subprocess.run([sys.executable, "-I", "-S", "-B", "-c", _RUN_CORE,
                               str(Path(__file__).resolve().parents[1]), json.dumps(kwargs),
                               operation, job.decode("ascii")], input=data, cwd="/",
                              env={"PATH": "/usr/bin:/bin"}, capture_output=True, close_fds=True,
                              timeout=15, user=uid, group=uid, extra_groups=[], umask=0o077)

    def test_enrolled_fixed_core_prepare_submit_and_refusal(self):
        config = _encode(_enrollment(str(self.workspace), self.CORE, self.MODELER))
        pin = self.write_enrollment(config)
        fixture_input = b"owner selected synthetic input"
        provision = self.run_core("provision", pin, data=fixture_input)
        self.assertEqual(provision.returncode, 0, provision.stderr)
        job = provision.stdout
        bad = self.run_core("prepare", "0"*64, job)
        self.assertEqual(bad.returncode, 2, bad.stderr)
        self.assertEqual(self.run_core("prepare", pin, job, uid=self.MODELER).returncode, 2)
        self.assertEqual(self.run_core("submit", pin, job, b"not prepared").returncode, 2)
        prepared = self.run_core("prepare", pin, job)
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertEqual(prepared.stdout, fixture_input)

        output = json.dumps({"schema":"arsnt.fluid-draft.v1", "header":_HEADER,
                             "tables":_tables()}).encode()
        self.assertEqual(self.run_core("submit", pin, job, output, uid=self.MODELER).returncode, 2)
        first = self.run_core("submit", pin, job, output)
        self.assertEqual(first.returncode, 0, first.stderr)
        receipt = json.loads(first.stdout)
        self.assertEqual(receipt["result"], "recorded_draft")
        self.assertFalse(receipt["acceptance_enabled"])
        self.assertFalse(receipt["replayed"])
        replay = self.run_core("submit", pin, job, output)
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertEqual(json.loads(replay.stdout), {**receipt, "replayed": True})

        # Changing the owner configuration and pin does not silently rebind
        # an existing job to the new workspace identity.
        changed = json.loads(config)
        changed["enrollment_id"] = "d"*64
        new_pin = self.write_enrollment(_encode(changed))
        self.assertEqual(self.run_core("submit", new_pin, job, output).returncode, 2)
        import sqlite3
        con = sqlite3.connect(self.workspace / "model.db")
        try:
            self.assertEqual([con.execute("SELECT count(*) FROM " + name).fetchone()[0]
                              for name in ("fluid_generation_preparations", "fluid_generation_outcomes",
                                           "fluid_model_versions", "approvals")], [1, 1, 1, 0])
        finally:
            con.close()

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
