"""Fixture-only native enrollment assembly and fixed test channels.

Ordinary tests never create root-owned paths, switch UID or access cgroups.
Privileged use is gated by NativeCgroupLabTests in the manual workflow.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arsnt.core import db
from arsnt.core.deployment_layout import parse_bundle_manifest, parse_workspace_enrollment
from arsnt.core.launcher_job import decode_launcher_job
from arsnt.core.supervisor_retention import SupervisorRetention
from tests.test_atomic_fluid_draft import _HEADER, _tables
from tests.test_blackoil_worker import request as blackoil_request
from tests.native_retained_recovery import RecoveryChannel

CORE_UID = 65532
MODELER_UID = 65534
_SOURCE = Path(__file__).resolve().parents[1] / "arsnt"
_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}

# Fixed test-only script, installed only into the temporary measured bundle.
# All arguments are selected by the fixture owner, never the modeler.
_CORE = r"""
import hashlib, json, os, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from arsnt.core.enrolled_core import EnrolledCoreSettings, prepare_enrolled_job, submit_enrolled_job
from arsnt.core.deployment_layout import audit_enrolled_workspace
from arsnt.core.artifact_admission import admit_artifact_bytes, MAX_ARTIFACT_BYTES
from arsnt.core.launcher_job import create_launcher_job
try:
    config = json.loads(sys.argv[1])
    settings = EnrolledCoreSettings(**config)
    operation = sys.argv[2]
    job = sys.argv[3].encode("ascii")
    if operation == "provision":
        if job:
            raise ValueError("unexpected job")
        workspace = audit_enrolled_workspace(**config)["workspace_sha256"]
        data = sys.stdin.buffer.read(MAX_ARTIFACT_BYTES+1)
        fd = os.open(settings.workspace_path + "/store", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            receipt = admit_artifact_bytes(fd, data, claimed_sha256=hashlib.sha256(data).hexdigest())
            answer = create_launcher_job(fd, receipt, workspace_sha256=workspace,
                                         generation_id="b"*32, model_name="native enrolled fixture")
        finally:
            os.close(fd)
    elif operation == "prepare":
        if sys.stdin.buffer.read(1):
            raise ValueError("unexpected request")
        answer = prepare_enrolled_job(settings, job)
    elif operation == "submit":
        answer = json.dumps(submit_enrolled_job(settings, job, sys.stdin.buffer)).encode("ascii")
    else:
        raise ValueError("unknown fixture operation")
    sys.stdout.buffer.write(answer)
except Exception as exc:
    print(type(exc).__name__ + ": " + str(exc), file=sys.stderr)
    sys.exit(2)
"""

# The synthetic modeler receives only bounded stdin, a trusted start
# barrier, and a fixture-selected mode. No Core settings/job/path.
_WORKER = r"""
import json, os, sys, time
if os.read(int(sys.argv[1]), 1) != b"1":
    sys.exit(3)
os.close(int(sys.argv[1]))
if os.getresuid() != (65534,)*3 or os.getresgid() != (65534,)*3 or os.getgroups():
    sys.exit(4)
request = json.loads(sys.stdin.buffer.read())
for row in request["tables"]["pvto"]:
    row["mu_o"] *= request["scale"]
if sys.argv[2] == "descendant":
    if os.fork() == 0:
        os.setsid()
        for fd in (0, 1, 2):
            os.close(fd)
        time.sleep(60)
        os._exit(0)
elif sys.argv[2] != "normal":
    sys.exit(5)
sys.stdout.write(json.dumps({"schema":"arsnt.fluid-draft.v1",
                             "header":request["header"], "tables":request["tables"]}))
"""

# Open probes only, no mutation or permission changes. The path is given
# to this separate test probe, never to the actual contained computation.
_PROBE = r"""
import json, os, sys
observed = {}
for key, path, flags in (
    ("database_read", sys.argv[1] + "/model.db", os.O_RDONLY),
    ("database_write", sys.argv[1] + "/model.db", os.O_WRONLY),
    ("store", sys.argv[1] + "/store", os.O_RDONLY | os.O_DIRECTORY),
    ("bundle_write", sys.argv[2] + "/supervisor.py", os.O_WRONLY),
    ("manifest_write", sys.argv[2] + "/manifest.json", os.O_WRONLY),
):
    try:
        fd = os.open(path, flags | os.O_NOFOLLOW)
    except PermissionError:
        observed[key] = "denied"
    else:
        os.close(fd)
        observed[key] = "unexpected_access"
print(json.dumps(observed))
"""


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _entry(raw):
    return {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)}


def assemble_bundle(bundle, workspace, interpreter, *, engineering=False, retained=False):
    """Copy fixture source, include actual scripts and exact files in manifest."""
    bundle.mkdir(mode=0o755)
    files = {
        "supervisor.py": _CORE.encode("ascii"),
        "worker.py": _WORKER.encode("ascii"),
        "workspace.json": _canonical({
            "schema": "arsnt.launcher-workspace.v1", "enrollment_id": "a"*64,
            "workspace_path": str(workspace), "core_uid": CORE_UID, "core_gid": CORE_UID,
            "modeler_uid": MODELER_UID,
        }),
    }
    # Copy the stdlib-only Core draft path from the reviewed checkout.
    for name in ("__init__.py", "wsl.py"):
        files["arsnt/" + name] = (_SOURCE / name).read_bytes()
    for package in ("core", "validators", "deck"):
        for path in sorted((_SOURCE / package).iterdir()):
            if path.suffix in (".py", ".sql") and path.is_file() and not path.is_symlink():
                files["arsnt/" + package + "/" + path.name] = path.read_bytes()
    if engineering:
        files["worker.py"] = Path(__file__).with_name("native_blackoil_bootstrap.py").read_bytes()
        for name in ("__init__.py", "blackoil_worker.py", "engine.py"):
            files["arsnt/pvt/" + name] = (_SOURCE / "pvt" / name).read_bytes()
    if retained:
        files["recovery.py"] = Path(__file__).with_name("native_retained_recovery.py").read_bytes()
    for name, raw in files.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        path.write_bytes(raw)
        path.chmod(0o444)
    for path in (bundle, *(p for p in bundle.rglob("*") if p.is_dir())):
        path.chmod(0o755)
    manifest = _canonical({
        "schema": "arsnt.launcher-bundle.v1", "interpreter": _entry(interpreter.read_bytes()),
        "files": {name: _entry(raw) for name, raw in files.items()},
    })
    (bundle / "manifest.json").write_bytes(manifest)
    (bundle / "manifest.json").chmod(0o444)
    return hashlib.sha256(manifest).hexdigest()


def _identity(uid):
    return {"user": uid, "group": uid, "extra_groups": [], "umask": 0o077}


class NativeEnrolledFixture:
    """Construct only inside the explicit native lab's fresh owner directory."""
    def __init__(self, root, *, engineering=False, engine_refusal=False, retained=False):
        # This fixture never creates accounts or changes existing paths.
        if (os.geteuid() != 0 or os.environ.get("ARSNT_DISPOSABLE_NATIVE_CGROUP_LAB") != "1"
                or os.environ.get("GITHUB_ACTIONS") != "true"
                or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"):
            raise RuntimeError("explicit disposable hosted root lab required")
        if (root.parent != Path("/") or not root.name.startswith("arsnt-native-enrolled-")
                or root.is_symlink() or root.stat().st_uid != 0 or any(root.iterdir())):
            raise RuntimeError("fresh fixture-owned native lab directory required")
        self.bundle = root / "bundle"
        self.workspace = root / "private"
        self.interpreter = Path(sys.executable).resolve()
        self.path = self.workspace / "model.db"
        self.workspace.mkdir(mode=0o700)
        store = self.workspace / "store"
        store.mkdir(mode=0o700)
        db.init_db(self.path)
        self.path.chmod(0o600)
        for path in (self.workspace, store, self.path):
            os.chown(path, CORE_UID, CORE_UID)
        self.engineering = engineering
        self.telemetry = {}
        if engineering:
            # Disposable modeler-owned scratch only; neither Core nor bundle
            # is writable by the JVM. Do not use a shared home directory.
            self.scratch = root / "scratch"
            self.scratch.mkdir(mode=0o700)
            os.chown(self.scratch, MODELER_UID, MODELER_UID)
        if retained:
            # Owner-only sibling, never a member of Core's private workspace
            # or the modeler's scratch. Sync the new directory's parent.
            self.journal_path = root / "retention"
            self.journal_path.mkdir(mode=0o700)
            st = self.journal_path.stat()
            self.journal_identity = (st.st_dev, st.st_ino)
            root_fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(root_fd)
            finally:
                os.close(root_fd)
        pin = assemble_bundle(self.bundle, self.workspace, self.interpreter,
                              engineering=engineering, retained=retained)
        self.settings = {
            "bundle_path": str(self.bundle), "interpreter_path": str(self.interpreter),
            "workspace_path": str(self.workspace), "core_uid": CORE_UID, "core_gid": CORE_UID,
            "modeler_uid": MODELER_UID, "expected_manifest_sha256": pin,
        }
        if engineering:
            # Preserve the existing default-fluid composition insertion order.
            request = blackoil_request()
            if engine_refusal:
                # A structurally valid request above the known demo bubble
                # point invokes the real engine, which must refuse it.
                request["p_min"] = 399
            self.input = json.dumps(request, separators=(",", ":"), allow_nan=False).encode("ascii")
        else:
            self.input = _canonical({"header": _HEADER, "tables": _tables(), "scale": 1.01})
        self.job = self.checked(self.core_call("provision", data=self.input))
        job = decode_launcher_job(self.job)
        self.workspace_sha256 = hashlib.sha256((self.bundle / "workspace.json").read_bytes()).hexdigest()
        if (job.input_sha256 != hashlib.sha256(self.input).hexdigest()
                or job.input_size_bytes != len(self.input)
                or job.workspace_sha256 != self.workspace_sha256):
            raise AssertionError("wrong independently retained fixture job")
        self.outputs = []
        self.prepares = 0
        self.worker_starts = 0

    @staticmethod
    def checked(result):
        if result.returncode != 0:
            raise AssertionError("fixed Core call refused: " + result.stderr.decode(errors="replace"))
        return result.stdout

    def core_call(self, operation, job=b"", data=b"", *, uid=CORE_UID, pin=None):
        settings = self.settings if pin is None else {**self.settings, "expected_manifest_sha256": pin}
        return subprocess.run([str(self.interpreter), "-I", "-S", "-B", str(self.bundle / "supervisor.py"),
                               json.dumps(settings), operation, job.decode("ascii")], input=data,
                              cwd="/", env=_ENV, close_fds=True, capture_output=True,
                              timeout=15, **_identity(uid))

    def prepare(self, job):
        self.prepares += 1
        if job != self.job:
            raise AssertionError("unexpected fixture job")
        return self.checked(self.core_call("prepare", job))

    def submit(self, job, output):
        if job != self.job:
            raise AssertionError("unexpected fixture job")
        self.outputs.append(output)
        return json.loads(self.checked(self.core_call("submit", job, output)))

    def probe(self):
        result = subprocess.run([str(self.interpreter), "-I", "-S", "-B", "-c", _PROBE,
                                 str(self.workspace), str(self.bundle)], cwd="/", env=_ENV,
                                capture_output=True, close_fds=True, timeout=10,
                                **_identity(MODELER_UID))
        return json.loads(self.checked(result))

    @contextmanager
    def journal_fd(self):
        fd = os.open(self.journal_path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            if (st.st_dev, st.st_ino) != self.journal_identity:
                raise AssertionError("journal identity changed")
            yield fd
        finally:
            os.close(fd)

    @contextmanager
    def journal(self):
        with self.journal_fd() as fd, SupervisorRetention(fd, workspace_sha256=self.workspace_sha256) as journal:
            yield journal

    def fresh_recovery(self):
        # No original job or artifact arguments and no inherited worker FD.
        # The fresh interpreter reads retained material through the pinned
        # owner directory descriptor and exposes only the Core submit channel.
        with self.journal_fd() as fd:
            return subprocess.run(
                [str(self.interpreter), "-I", "-S", "-B", str(self.bundle / "recovery.py"),
                 str(fd), self.workspace_sha256, "b"*32, json.dumps(self.settings)],
                pass_fds=(fd,), close_fds=True, cwd="/",
                env={**_ENV, "ARSNT_DISPOSABLE_NATIVE_CGROUP_LAB": "1", "GITHUB_ACTIONS": "true",
                     "RUNNER_ENVIRONMENT": "github-hosted"}, capture_output=True, timeout=20)

    def probe_journal(self, uid):
        # A separate DAC probe receives only fixture-selected filenames.
        # Neither the actual worker nor Core receives the journal path/FD.
        names = sorted(p.name for p in self.journal_path.iterdir())
        code = """
import json, os, sys
root = sys.argv[1]
observed = {}
paths = [("directory", root, os.O_RDONLY | os.O_DIRECTORY)]
for name in sys.argv[2:]:
    paths.extend(((name + ":read", root + "/" + name, os.O_RDONLY),
                  (name + ":write", root + "/" + name, os.O_WRONLY)))
for key, path, flags in paths:
    try:
        fd = os.open(path, flags | os.O_NOFOLLOW)
    except PermissionError:
        observed[key] = "denied"
    else:
        os.close(fd)
        observed[key] = "unexpected_access"
print(json.dumps(observed))
"""
        result = subprocess.run([str(self.interpreter), "-I", "-S", "-B", "-c", code,
                                 str(self.journal_path), *names], cwd="/", env=_ENV, capture_output=True,
                                close_fds=True, timeout=10, **_identity(uid))
        return json.loads(self.checked(result))

    def counts(self):
        # Fixture-owner read-only inspection, never a deployed Core write.
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as con:
            return [con.execute("SELECT count(*) FROM " + table).fetchone()[0] for table in (
                "fluid_generation_preparations", "fluid_generation_outcomes",
                "fluid_model_versions", "approvals")]


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux native fixture assembly")
class NativeEnrollmentAssemblyTests(unittest.TestCase):
    def test_fixture_gate_before_any_path_creation(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"ARSNT_DISPOSABLE_NATIVE_CGROUP_LAB": "0"}):
            root = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, "explicit disposable hosted root lab"):
                NativeEnrolledFixture(root)
            self.assertEqual(list(root.iterdir()), [])

    def test_bundle_exact_manifest_and_isolated_core_import(self):
        # Non-privileged assembly and parser check; no owner/DAC claim.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle, workspace = root / "bundle", root / "private"
            interpreter = Path(sys.executable).resolve()
            pin = assemble_bundle(bundle, workspace, interpreter)
            raw = (bundle / "manifest.json").read_bytes()
            self.assertEqual(pin, hashlib.sha256(raw).hexdigest())
            manifest = parse_bundle_manifest(raw)
            self.assertEqual(set(manifest["files"]), {
                p.relative_to(bundle).as_posix() for p in bundle.rglob("*")
                if p.is_file() and p.name != "manifest.json"})
            for name, expected in manifest["files"].items():
                self.assertEqual(_entry((bundle / name).read_bytes()), expected)
            self.assertEqual(parse_workspace_enrollment((bundle / "workspace.json").read_bytes())["workspace_path"],
                             str(workspace))
            # No installed audit invocation or UID change. Isolated stdlib
            # interpreter must load the copied fixed Core implementation.
            result = subprocess.run([str(interpreter), "-I", "-S", "-B", "-c",
                                     "import sys; sys.path.insert(0,sys.argv[1]); "
                                     "from arsnt.core.enrolled_core import prepare_enrolled_job; "
                                     "print(prepare_enrolled_job.__module__)", str(bundle)],
                                    capture_output=True, cwd="/", env=_ENV, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), b"arsnt.core.enrolled_core")


    def test_engineering_bundle_pins_actual_adapter_and_engine(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            pin = assemble_bundle(bundle, root / "private", Path(sys.executable).resolve(),
                                  engineering=True)
            manifest_raw = (bundle / "manifest.json").read_bytes()
            self.assertEqual(pin, hashlib.sha256(manifest_raw).hexdigest())
            manifest = parse_bundle_manifest(manifest_raw)
            for name in ("arsnt/pvt/__init__.py", "arsnt/pvt/blackoil_worker.py",
                         "arsnt/pvt/engine.py", "worker.py"):
                self.assertEqual(manifest["files"][name], _entry((bundle / name).read_bytes()))
            self.assertEqual((bundle / "worker.py").read_bytes(),
                             Path(__file__).with_name("native_blackoil_bootstrap.py").read_bytes())


    def test_retained_recovery_bundle_pins_helper_and_refuses_without_hosted_gate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            interpreter = Path(sys.executable).resolve()
            pin = assemble_bundle(bundle, root / "private", interpreter, engineering=True, retained=True)
            raw = (bundle / "manifest.json").read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), pin)
            manifest = parse_bundle_manifest(raw)
            for name in ("recovery.py", "arsnt/core/supervisor_retention.py",
                         "arsnt/core/enrolled_worker_sequence.py"):
                self.assertEqual(manifest["files"][name], _entry((bundle / name).read_bytes()))
            self.assertEqual((bundle / "recovery.py").read_bytes(),
                             Path(__file__).with_name("native_retained_recovery.py").read_bytes())
            result = subprocess.run([str(interpreter), "-I", "-S", "-B", str(bundle / "recovery.py")],
                                    capture_output=True, cwd="/", env=_ENV, timeout=10)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(result.stdout, b"")


    def test_recovery_channel_only_forwards_exact_bytes_to_fixed_core_submit(self):
        job, output = b"canonical-job", b"exact-output"
        settings = {"workspace_path": "/fixture-private"}
        receipt = {"result": "recorded_draft", "version_id": 1,
                   "replayed": True, "acceptance_enabled": False}
        channel = RecoveryChannel(Path("/fixture-bundle"), settings)
        with patch("tests.native_retained_recovery.subprocess.run",
                   return_value=subprocess.CompletedProcess([], 0, json.dumps(receipt).encode(), b"")) as run:
            self.assertEqual(channel.submit(job, output), receipt)
        args, kwargs = run.call_args
        self.assertEqual(args[0], [sys.executable, "-I", "-S", "-B", "/fixture-bundle/supervisor.py",
                                   json.dumps(settings), "submit", job.decode("ascii")])
        self.assertEqual(kwargs["input"], output)
        self.assertEqual((kwargs["user"], kwargs["group"]), (CORE_UID, CORE_UID))
        self.assertEqual(kwargs["extra_groups"], [])
        self.assertTrue(kwargs["close_fds"])
        self.assertNotIn("pass_fds", kwargs)
        self.assertFalse(hasattr(channel, "prepare"))
        self.assertEqual(channel.submissions, [{
            "job_sha256": hashlib.sha256(job).hexdigest(),
            "artifact_sha256": hashlib.sha256(output).hexdigest(),
            "size_bytes": len(output)}])
