"""Manual, disposable GitHub-hosted Ubuntu VM qualification only.

Never run this on a workstation, shared/self-hosted runner, or production.
Root is fixture owner only; no installed launcher or permissions are created.
"""
from contextlib import contextmanager, closing
from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import subprocess
import sys
import stat
import time
import unittest

from arsnt.core.cgroup_scope import (
    _ControlFiles, _is_cgroup2_mount, _mount_id, _deadline as check_deadline,
    _read_file, _MAX_MOUNTINFO, parse_cgroup_population,
)
from arsnt.core.artifact_admission import ArtifactReceipt
from arsnt.core.cgroup_resources import WorkerResourceLimits
from arsnt.core.native_worker_start import start_resource_limited_held_worker
from arsnt.core.worker_scope import WorkerScopeError, collect_scoped_worker_output
from arsnt.core.worker_io import WorkerIOError
from arsnt.core.enrolled_worker_sequence import (
    HeldWorker, EnrolledSubmitUnconfirmed, run_enrolled_fluid_job, run_retained_enrolled_fluid_job,
)
from arsnt.core.supervisor_retention import SupervisorRetentionError
from arsnt.core.deployment_layout import DeploymentLayoutError
from arsnt.core.enrolled_core import EnrolledCoreSettings
from arsnt.core.launcher_job import decode_launcher_job
from arsnt.core.owner_launch_profile import (
    OwnerLaunchProfileError, admit_profile_fluid_job, run_profile_fluid_job,
    reconcile_profile_fluid_job, revoke_launch_profile,
)
from arsnt.core.owner_fluid_dispatch import (
    OwnerDispatchError, dispatch_owner_authorized_fluid_job, dispatch_fixed_owner_fluid_job,
)
from tests.test_native_enrolled_fixture import NativeEnrolledFixture, CORE_UID, MODELER_UID, _identity, _ENV
from tests.test_atomic_fluid_draft import _tables, _HEADER
from tests.native_blackoil_bootstrap import ENGINE_PRESSURE_REFUSAL
from tests.native_retained_recovery import REFUSED

_OPT_IN = os.environ.get("ARSNT_DISPOSABLE_NATIVE_CGROUP_LAB") == "1"
_HOSTED = os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
_ROOT = "/sys/fs/cgroup"
_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)

# Fixture-only limits, not a recommended engineering or production profile.
# Never modify the parent to enable controllers: absence fails qualification.
_LIMITS = WorkerResourceLimits(memory_bytes=64 * 1024 * 1024, swap_bytes=0,
                               max_tasks=8, cpu_quota_us=25000, cpu_period_us=100000)

# Fixture-only JVM ceilings, independent of the synthetic 64 MiB profile.
# A successful demo is not a production resource-sizing recommendation.
_JVM_LIMITS = WorkerResourceLimits(memory_bytes=2 * 1024**3, swap_bytes=0,
                                   max_tasks=128, cpu_quota_us=200000, cpu_period_us=100000)
_JVM_TIMEOUT = 90


def _jvm_runtime(scratch):
    """Only the reviewed workflow's owner-selected lab runtime, not modeler input."""
    deps = Path(os.environ["ARSNT_NATIVE_JVM_DEPS"])
    java = Path(os.environ["ARSNT_NATIVE_JAVA_HOME"])
    if (deps.parent != Path("/") or not deps.name.startswith("arsnt-native-jvm-deps-")
            or deps.is_symlink() or not deps.is_dir() or not java.is_absolute()
            or not (java / "bin" / "java").is_file()):
        raise RuntimeError("missing or invalid disposable JVM runtime")
    # Dependencies are installed by the unprivileged runner, then copied by
    # the fixture owner into this separate root-owned read-only lab tree.
    # This is a DAC check, not cryptographic dependency attestation.
    for path in (deps, *deps.rglob("*")):
        st = path.lstat()
        if (st.st_uid != 0 or st.st_mode & 0o7022 or
                not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode))):
            raise RuntimeError("unsafe disposable dependency runtime")
    env = {**_ENV, "JAVA_HOME": str(java), "HOME": str(scratch), "TMPDIR": str(scratch),
           "JAVA_TOOL_OPTIONS": ("-Xms64m -Xmx512m -XX:ActiveProcessorCount=2 "
                                 "-XX:-UsePerfData -Djava.io.tmpdir=" + str(scratch) +
                                 " -Duser.home=" + str(scratch)),
           "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
           "MKL_NUM_THREADS": "1"}
    return deps, env


# Trusted fixture program starts behind a one-byte pipe barrier. Only fixed
# synthetic operations execute after placement. No request-controlled code.
_CHILD = r"""
import errno, os, sys, json, time
barrier = int(sys.argv[1])
if os.read(barrier, 1) != b"1":
    sys.exit(3)
os.close(barrier)
data = sys.stdin.buffer.read()
mode = sys.argv[2]
if mode == "descendant":
    if os.fork() == 0:
        os.setsid()
        for fd in (0, 1, 2):
            os.close(fd)
        time.sleep(60)
        os._exit(0)
elif mode == "failure":
    sys.exit(4)
elif mode == "timeout":
    time.sleep(60)
elif mode == "pids":
    # Hold at most eleven synthetic children; the fixture's limit should
    # reject the eighth fork (worker + seven children).
    read_end, write_end = os.pipe()
    children = []
    denied = False
    try:
        for _ in range(11):
            try:
                pid = os.fork()
            except OSError as exc:
                if exc.errno != errno.EAGAIN:
                    raise
                denied = True
                break
            if pid == 0:
                os.close(write_end)
                os.read(read_end, 1)
                os._exit(0)
            children.append(pid)
    finally:
        os.close(write_end)
        os.close(read_end)
        for pid in children:
            os.waitpid(pid, 0)
    sys.stdout.write(json.dumps({"children": len(children), "denied": denied}))
    sys.exit(0)
elif mode == "memory":
    # Bounded synthetic allocation after placement, twice the fixture limit.
    allocation = bytearray(128 * 1024 * 1024)
    for offset in range(0, len(allocation), os.sysconf("SC_PAGE_SIZE")):
        allocation[offset] = 1
    sys.stdout.write("unexpected allocation success")
    sys.exit(0)
elif mode == "cpu":
    stop = time.process_time() + 0.2
    while time.process_time() < stop:
        pass
elif mode == "probe":
    observed = {}
    paths = [("scope", sys.argv[3]+"/cgroup.procs"),
             ("ancestor", "/sys/fs/cgroup/cgroup.procs"),
             ("kill", sys.argv[3]+"/cgroup.kill")]
    paths.extend((name, sys.argv[3]+"/"+name) for name in (
        "pids.max", "memory.max", "memory.swap.max", "cpu.max", "cpu.max.burst"))
    for field, path in paths:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW)
        except PermissionError:
            observed[field] = "denied"
        else:
            os.close(fd)
            observed[field] = "unexpected_access"
    sys.stdout.write(json.dumps(observed))
    sys.exit(0)
sys.stdout.buffer.write(data)
"""


def _deadline():
    return time.monotonic()+2


@unittest.skipUnless(_OPT_IN, "explicit disposable GitHub-hosted cgroup lab only")
class NativeCgroupLabTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(_HOSTED, "only disposable GitHub-hosted runner allowed")
        self.assertEqual(os.geteuid(), 0)
        release = Path("/etc/os-release").read_text()
        self.assertIn('ID=ubuntu', release)
        self.assertIn('VERSION_ID="24.04"', release)

    @contextmanager
    def new_scope(self):
        root = os.open(_ROOT, _FLAGS)
        name = "arsnt-ci-" + secrets.token_hex(16)
        fd = None
        created = False
        expected = None
        try:
            self.assertTrue(_is_cgroup2_mount(_read_file("/proc/self/mountinfo", _MAX_MOUNTINFO,
                                                         _deadline()), _mount_id(root, _deadline())))
            # Never write to the parent's process or kill controls. No reuse.
            os.mkdir(name, mode=0o700, dir_fd=root)
            created = True
            fd = os.open(name, _FLAGS, dir_fd=root)
            st = os.fstat(fd)
            expected = (st.st_dev, st.st_ino)
            yield fd, expected, _ROOT+"/"+name
        finally:
            try:
                if fd is not None and expected is not None:
                    # Independently owned, newly created, pinned fixture only.
                    # Recovery is not a production or unverified-scope API.
                    controls = _ControlFiles(fd, expected, _deadline())
                    try:
                        if parse_cgroup_population(controls.read("cgroup.events", _deadline())):
                            controls.kill(_deadline())
                            deadline = time.monotonic()+4
                            while parse_cgroup_population(controls.read("cgroup.events", _deadline())):
                                if time.monotonic() >= deadline:
                                    self.fail("fixture scope cleanup unconfirmed")
                                time.sleep(0.05)
                    finally:
                        controls.close()
                if created:
                    if expected is not None:
                        st = os.stat(name, dir_fd=root, follow_symlinks=False)
                        self.assertEqual((st.st_dev, st.st_ino), expected)
                    os.rmdir(name, dir_fd=root)
            finally:
                if fd is not None:
                    os.close(fd)
                os.close(root)

    def read_counters(self, fd, expected, name):
        # Fixed read-only fixture telemetry, descriptor-bound to this scope.
        self.assertIn(name, ("pids.events", "memory.events", "cpu.stat"))
        deadline = _deadline()
        controls = _ControlFiles(fd, expected, deadline)
        try:
            counter_fd = controls._open(name, os.O_RDONLY, deadline)
            try:
                raw = bytearray()
                while len(raw) <= 4096:
                    check_deadline(deadline)
                    chunk = os.read(counter_fd, 4097-len(raw))
                    if not chunk:
                        break
                    raw.extend(chunk)
                check_deadline(deadline)
                self.assertLessEqual(len(raw), 4096)
            finally:
                os.close(counter_fd)
        finally:
            controls.close()
        result = {}
        for line in raw.decode("ascii").splitlines():
            key, value = line.split()
            self.assertNotIn(key, result)
            self.assertTrue(value.isdecimal())
            result[key] = int(value)
        return result

    def read_memory_peak(self, fd, expected):
        deadline = _deadline()
        controls = _ControlFiles(fd, expected, deadline)
        try:
            metric = controls._open("memory.peak", os.O_RDONLY, deadline)
            try:
                raw = os.read(metric, 128)
                check_deadline(deadline)
                self.assertEqual(os.read(metric, 1), b"")
            finally:
                os.close(metric)
        finally:
            controls.close()
        self.assertTrue(raw.strip().isdigit())
        return int(raw.strip())

    def exchange(self, mode, expected_error=None, timeout=10, counter=None):
        with self.new_scope() as (fd, expected, path):
            r, w = os.pipe()
            proc = None
            scope = None
            try:
                proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", _CHILD,
                                         str(r), mode, path], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        pass_fds=(r,), close_fds=True, cwd="/",
                                        env={"PATH": "/usr/bin:/bin"}, user=65534, group=65534,
                                        extra_groups=[], umask=0o077)
                os.close(r)
                r = None
                # Shared candidate configures and verifies resource ceilings
                # before held-child migration/release. Still only a fixture.
                scope = start_resource_limited_held_worker(
                    fd, expected_identity=expected, limits=_LIMITS,
                    proc=proc, barrier_fd=w, deadline=_deadline())
                os.close(w)
                w = None
                if expected_error:
                    with self.assertRaisesRegex(*expected_error):
                        collect_scoped_worker_output(proc, b"fixture", scope=scope,
                                                     timeout_seconds=timeout)
                    result = None
                else:
                    result = collect_scoped_worker_output(proc, b"fixture", scope=scope,
                                                          timeout_seconds=timeout)
                self.assertFalse(scope.populated(deadline=_deadline()))
                self.assertIsNotNone(proc.poll())
                if counter:
                    return result, self.read_counters(fd, expected, counter)
                return result
            finally:
                if scope is not None:
                    scope.close()
                for pipe in (r, w):
                    if pipe is not None:
                        os.close(pipe)
                if proc is not None:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=3)
                    proc.stdin.close()
                    proc.stdout.close()

    def test_normal_output_and_empty_scope(self):
        self.assertEqual(self.exchange("normal"), b"fixture")

    def test_descendant_even_in_new_session_refuses_and_cleans_scope(self):
        self.exchange("descendant", (WorkerScopeError, "descendants remain"))

    def test_nonzero_worker_refuses(self):
        self.exchange("failure", (WorkerIOError, "worker failed"))

    def test_timeout_refuses(self):
        self.exchange("timeout", (WorkerIOError, "deadline"), timeout=0.5)

    def test_worker_cannot_open_migration_or_kill_controls_for_write(self):
        self.assertEqual(json.loads(self.exchange("probe")),
                         {key: "denied" for key in ("scope", "ancestor", "kill",
                             "pids.max", "memory.max", "memory.swap.max", "cpu.max", "cpu.max.burst")})

    def test_task_limit_denies_additional_fork(self):
        result, counters = self.exchange("pids", counter="pids.events")
        self.assertEqual(json.loads(result), {"children": _LIMITS.max_tasks-1, "denied": True})
        self.assertGreater(counters["max"], 0)
        print("Native task-limit events:", counters, flush=True)

    def test_memory_limit_refuses_bounded_oversized_allocation(self):
        _, counters = self.exchange("memory", (WorkerIOError, "worker failed"),
                                    counter="memory.events")
        self.assertGreater(counters["max"], 0)
        self.assertGreater(counters["oom_kill"], 0)
        print("Native memory-limit events:", counters, flush=True)

    def test_cpu_quota_throttles_synthetic_compute(self):
        result, counters = self.exchange("cpu", counter="cpu.stat")
        self.assertEqual(result, b"fixture")
        self.assertGreater(counters["nr_throttled"], 0)
        self.assertGreater(counters["throttled_usec"], 0)
        print("Native CPU throttling counters:", counters, flush=True)

    @contextmanager
    def enrolled_fixture(self, *, engineering=False, engine_refusal=False, retained=False):
        # Root-owned safe ancestors are required by actual enrolled audit.
        # Only invoked after the existing hosted/disposable Ubuntu setUp.
        with TemporaryDirectory(prefix="arsnt-native-enrolled-", dir="/") as tmp:
            root = Path(tmp)
            root.chmod(0o755)
            yield NativeEnrolledFixture(root, engineering=engineering, engine_refusal=engine_refusal, retained=retained)

    @contextmanager
    def enrolled_worker(self, fixture, mode):
        # Preparation has committed before the owner creates this child.
        self.assertEqual(fixture.counts(), [1, 0, 0, 0])
        fixture.worker_starts += 1
        with self.new_scope() as (fd, expected, _):
            r, w = os.pipe()
            proc = None
            try:
                if fixture.engineering:
                    self.assertEqual(mode, "engineering")
                    deps, env = _jvm_runtime(fixture.scratch)
                    arg = str(deps)
                else:
                    env, arg = _ENV, mode
                proc = subprocess.Popen(
                    [str(fixture.interpreter), "-I", "-S", "-B", str(fixture.bundle / "worker.py"),
                     str(r), arg], pass_fds=(r,), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, close_fds=True, cwd="/", env=env, **_identity(MODELER_UID))
                os.close(r)
                r = None
                yield HeldWorker(proc, w, fd, expected)
            finally:
                for pipe in (r, w):
                    if pipe is not None:
                        os.close(pipe)
                if proc is not None:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=3)
                    proc.stdin.close()
                    proc.stdout.close()
                    # Verify actual recursive emptiness before the fixture's
                    # independent new_scope fallback cleanup can hide a failure.
                    controls = _ControlFiles(fd, expected, _deadline())
                    try:
                        self.assertFalse(parse_cgroup_population(
                            controls.read("cgroup.events", _deadline())))
                    finally:
                        controls.close()
                    if fixture.engineering:
                        fixture.worker_returncode = proc.returncode
                        fixture.telemetry = {name: self.read_counters(fd, expected, name)
                                             for name in ("pids.events", "memory.events", "cpu.stat")}
                        fixture.telemetry["memory.peak"] = self.read_memory_peak(fd, expected)
                    self.assertEqual(fixture.counts(), [1, 0, 0, 0])

    def test_joined_enrollment_native_draft_and_exact_replay(self):
        with self.enrolled_fixture() as fixture:
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            self.assertEqual(fixture.probe(), {key: "denied" for key in (
                "database_read", "database_write", "store", "bundle_write", "manifest_write")})
            for operation in ("prepare", "submit"):
                result = fixture.core_call(operation, fixture.job, uid=MODELER_UID)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(b"wrong Core identity", result.stderr)
            result = run_enrolled_fluid_job(
                fixture.job, core=fixture, held_worker=lambda: self.enrolled_worker(fixture, "normal"),
                limits=_LIMITS, timeout_seconds=10)
            self.assertEqual(fixture.prepares, 1)
            self.assertEqual(len(fixture.outputs), 1)
            self.assertEqual(result["result"], "recorded_draft")
            self.assertFalse(result["acceptance_enabled"])
            self.assertFalse(result["replayed"])
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            with closing(sqlite3.connect(fixture.path.as_uri() + "?mode=ro", uri=True)) as con:
                self.assertEqual(con.execute("SELECT status FROM fluid_model_versions").fetchone()[0], "draft")
                self.assertAlmostEqual(con.execute(
                    "SELECT mu_o FROM pvto ORDER BY rs,pressure LIMIT 1").fetchone()[0],
                    _tables()["pvto"][0]["mu_o"] * 1.01)
            # Explicit reconciliation only; no new worker or prepare.
            replay = fixture.submit(fixture.job, fixture.outputs[0])
            self.assertEqual(replay, {**result, "replayed": True})
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            print("Native joined Core/modeler: one draft, zero approvals, exact replay, protected opens denied",
                  flush=True)

    def test_owner_pinned_dispatch_and_reconciliation(self):
        with self.enrolled_fixture(retained=True) as fixture:
            path = fixture.bundle.parent / "authorization.json"
            record = {
                "schema": "arsnt.owner-fluid-dispatch.v1", "operation": "run",
                "manifest_sha256": fixture.settings["expected_manifest_sha256"],
                "workspace_sha256": fixture.workspace_sha256,
                "retention_path": str(fixture.journal_path),
                "generation_id": "b"*32, "job_sha256": hashlib.sha256(fixture.job).hexdigest(),
            }

            def publish():
                raw = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")
                if path.exists():
                    path.chmod(0o600)
                path.write_bytes(raw)
                path.chmod(0o400)
                return hashlib.sha256(raw).hexdigest()

            def dispatch(pin, *, run=True):
                compute = {"trusted_job": fixture.job,
                           "held_worker": lambda: self.enrolled_worker(fixture, "normal"),
                           "limits": _LIMITS, "timeout_seconds": 10} if run else {}
                return dispatch_owner_authorized_fluid_job(
                    settings=EnrolledCoreSettings(**fixture.settings), authorization_path=str(path),
                    expected_authorization_sha256=pin, core=fixture, **compute)

            pin = publish()
            # Actual modeler identity cannot read the policy or invoke the owner gate.
            probe = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
from arsnt.core.owner_fluid_dispatch import dispatch_owner_authorized_fluid_job
from arsnt.core.deployment_layout import DeploymentLayoutError
try:
    with open(sys.argv[2], "rb") as f:
        f.read()
except PermissionError:
    pass
else:
    raise SystemExit(3)
try:
    dispatch_owner_authorized_fluid_job(settings=None, authorization_path=sys.argv[2],
                                       expected_authorization_sha256=sys.argv[3], core=None)
except DeploymentLayoutError as exc:
    if "wrong owner supervisor identity" in str(exc):
        raise SystemExit(0)
raise SystemExit(4)
"""
            for uid in (MODELER_UID, CORE_UID):
                process = subprocess.run(
                    [str(fixture.interpreter), "-I", "-S", "-B", "-c", probe,
                     str(fixture.bundle), str(path), pin], cwd="/", env=_ENV, close_fds=True,
                    capture_output=True, timeout=10, **_identity(uid))
                self.assertEqual(process.returncode, 0, process.stderr)
            with self.assertRaises(OwnerDispatchError):
                dispatch("0"*64)
            path.chmod(0o666)
            with self.assertRaises(DeploymentLayoutError):
                dispatch(pin)
            path.chmod(0o400)
            fixture.journal_path.chmod(0o755)
            with self.assertRaises(DeploymentLayoutError):
                dispatch(pin)
            fixture.journal_path.chmod(0o700)
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            self.assertEqual((fixture.prepares, fixture.worker_starts, fixture.outputs), (0, 0, []))
            receipt = dispatch(pin)
            self.assertFalse(receipt["replayed"])
            self.assertFalse(receipt["acceptance_enabled"])
            with self.assertRaises(SupervisorRetentionError):
                dispatch(pin)
            record["operation"] = "reconcile"
            recovery_pin = publish()
            with self.assertRaises(OwnerDispatchError):
                dispatch(pin, run=False)
            with self.assertRaises(OwnerDispatchError):
                dispatch(recovery_pin)
            replay = dispatch(recovery_pin, run=False)
            self.assertEqual(replay, {**receipt, "replayed": True})
            self.assertEqual(fixture.prepares, 1)
            self.assertEqual(fixture.worker_starts, 1)
            self.assertEqual(len(fixture.outputs), 2)
            self.assertEqual(fixture.outputs[0], fixture.outputs[1])
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            print("Owner-pinned run/reconcile: one compute, one draft, zero approvals, nonowners refused",
                  flush=True)

    def test_fixed_core_transport_real_neqsim_and_recovery(self):
        with self.enrolled_fixture(engineering=True, retained=True) as fixture:
            path = fixture.bundle.parent / "fixed-authorization.json"
            record = {
                "schema": "arsnt.owner-fluid-dispatch.v1", "operation": "run",
                "manifest_sha256": fixture.settings["expected_manifest_sha256"],
                "workspace_sha256": fixture.workspace_sha256,
                "retention_path": str(fixture.journal_path),
                "generation_id": "b"*32, "job_sha256": hashlib.sha256(fixture.job).hexdigest(),
            }

            def publish():
                raw = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")
                if path.exists():
                    path.chmod(0o600)
                path.write_bytes(raw)
                path.chmod(0o400)
                return hashlib.sha256(raw).hexdigest()

            def dispatch(pin, *, run=True):
                compute = {"trusted_job": fixture.job,
                           "held_worker": lambda: self.enrolled_worker(fixture, "engineering"),
                           "limits": _JVM_LIMITS, "timeout_seconds": _JVM_TIMEOUT} if run else {}
                return dispatch_fixed_owner_fluid_job(
                    settings=EnrolledCoreSettings(**fixture.settings), authorization_path=str(path),
                    expected_authorization_sha256=pin, core_timeout_seconds=15, **compute)

            # Direct execution by the modeler or fixture root does not gain
            # Core privileges. Both must fail before a prepare can commit.
            cmd = [str(fixture.interpreter), "-I", "-S", "-B",
                   str(fixture.bundle / "arsnt/core/fixed_core_entry.py"),
                   json.dumps(fixture.settings, sort_keys=True, separators=(",", ":")),
                   "prepare", fixture.job.decode("ascii")]
            for uid in (MODELER_UID, 0):
                result = subprocess.run(cmd, input=b"P", cwd="/", env=_ENV,
                                        close_fds=True, capture_output=True,
                                        timeout=10, **_identity(uid))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b"")
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            receipt = dispatch(publish())
            self.assertEqual(receipt["result"], "recorded_draft")
            self.assertFalse(receipt["replayed"])
            self.assertFalse(receipt["acceptance_enabled"])
            with fixture.journal() as journal:
                job, output = journal.load_ready("b"*32)
            self.assertEqual(job, fixture.job)
            self.assert_real_artifact(fixture, output)
            self.assert_journal_protected(fixture)
            record["operation"] = "reconcile"
            replay = dispatch(publish(), run=False)
            self.assertEqual(replay, {**receipt, "replayed": True})
            self.assertEqual(fixture.worker_starts, 1)
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            print("Fixed Core transport: real NeqSim draft, exact recovery, one compute, zero approvals",
                  flush=True)

    def launch_profile(self, fixture):
        # Actual interpreter used by the profile's Core subprocess and held
        # worker, copied into a fresh disposable owner-managed runtime tree.
        # Host stdlib and dynamic libraries remain lab prerequisites.
        runtime = fixture.bundle.parent / "runtime"
        runtime.mkdir(mode=0o755)
        (runtime / "bin").mkdir(mode=0o755)
        interpreter = runtime / "bin/python3"
        shutil.copyfile(fixture.interpreter, interpreter)
        interpreter.chmod(0o555)
        contents = interpreter.read_bytes()
        manifest = json.dumps({"schema": "arsnt.owner-managed-runtime.v1", "files": {
            "bin/python3": {"sha256": hashlib.sha256(contents).hexdigest(), "size_bytes": len(contents)}}},
            sort_keys=True, separators=(",", ":")).encode("ascii")
        (runtime / "manifest.json").write_bytes(manifest)
        (runtime / "manifest.json").chmod(0o444)
        # Bundle's interpreter identity is unchanged (exact byte copy).
        fixture.interpreter = interpreter
        fixture.settings["interpreter_path"] = str(interpreter)
        directory = fixture.bundle.parent / "profile"
        directory.mkdir(mode=0o700)
        policy = {
            "schema": "arsnt.owner-launch-profile.v2", "profile_id": "e"*64,
            "settings": fixture.settings, "workspace_sha256": fixture.workspace_sha256,
            "runtime_path": str(runtime), "runtime_manifest_sha256": hashlib.sha256(manifest).hexdigest(),
            "retention_path": str(fixture.journal_path), "operations": ["reconcile", "run"],
            "limits": asdict(_LIMITS), "worker_timeout_seconds": 10, "core_timeout_seconds": 15,
        }
        raw = json.dumps(policy, sort_keys=True, separators=(",", ":")).encode("ascii")
        path = directory / "profile.json"
        path.write_bytes(raw)
        path.chmod(0o400)
        pin = hashlib.sha256(raw).hexdigest()
        return directory, {"profile_directory": str(directory), "expected_profile_sha256": pin}

    def test_owner_launch_profile_issuance_recovery_and_revocation(self):
        with self.enrolled_fixture(retained=True) as fixture:
            directory, profile = self.launch_profile(fixture)
            path = directory / "profile.json"
            provisioned = decode_launcher_job(fixture.job)
            receipt = ArtifactReceipt(provisioned.input_sha256, provisioned.input_size_bytes)
            admission_args = {"model_name": "native enrolled fixture", "input_receipt": receipt,
                              "input_bytes": fixture.input}
            admitted = admit_profile_fluid_job(**profile, **admission_args)
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            probe = r"""
import os, sys
try:
    with open(sys.argv[1], "rb") as f:
        f.read()
except PermissionError:
    pass
else:
    raise SystemExit(3)
try:
    with open(sys.argv[2] + "/revoked", "xb") as f:
        f.write(b"x")
except PermissionError:
    raise SystemExit(0)
raise SystemExit(4)
"""
            for uid in (CORE_UID, MODELER_UID):
                process = subprocess.run([str(fixture.interpreter), "-I", "-S", "-B", "-c",
                                          probe, str(path), str(directory)], cwd="/", env=_ENV,
                                         close_fds=True, capture_output=True, timeout=10, **_identity(uid))
                self.assertEqual(process.returncode, 0, process.stderr)

            @contextmanager
            def held():
                # The same profile lock covers the entire dispatch.
                with self.assertRaisesRegex(OwnerLaunchProfileError, "busy"):
                    revoke_launch_profile(**profile)
                with self.enrolled_worker(fixture, "normal") as worker:
                    yield worker

            with self.assertRaisesRegex(OwnerLaunchProfileError, "differs from owner pin"):
                run_profile_fluid_job(**{**profile, "expected_profile_sha256": "0"*64},
                                      admitted_job=admitted, held_worker=held)
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            result = run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=held)
            self.assertEqual(result["result"], "recorded_draft")
            self.assertFalse(result["replayed"])
            self.assertFalse(result["acceptance_enabled"])
            with self.assertRaises(SupervisorRetentionError):
                run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=held)
            replay = reconcile_profile_fluid_job(**profile, generation_id=admitted.generation_id)
            self.assertEqual(replay, {**result, "replayed": True})
            records = [p for p in directory.iterdir() if p.name != "profile.json"]
            auth_records = [p for p in records if not p.name.startswith("admission-")]
            self.assertEqual(len(records), 3)
            self.assertEqual({json.loads(p.read_bytes())["operation"] for p in auth_records},
                             {"run", "reconcile"})
            for record in records:
                self.assertEqual(record.stat().st_mode & 0o777, 0o400)
            revoke_launch_profile(**profile)
            self.assertTrue((directory / "revoked").exists())
            with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
                run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=held)
            with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
                reconcile_profile_fluid_job(**profile, generation_id=admitted.generation_id)
            with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
                admit_profile_fluid_job(**profile, **admission_args)
            self.assertEqual(fixture.worker_starts, 1)
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            print("Launch profile: private issuance, one compute/draft, exact replay, durable revocation",
                  flush=True)

    def test_owner_profile_admission_exact_input_and_private_record(self):
        with self.enrolled_fixture(retained=True) as fixture:
            directory, profile = self.launch_profile(fixture)
            provisioned = decode_launcher_job(fixture.job)
            receipt = ArtifactReceipt(provisioned.input_sha256, provisioned.input_size_bytes)
            args = {"model_name": "native enrolled fixture", "input_receipt": receipt,
                    "input_bytes": fixture.input}
            with self.assertRaisesRegex(OwnerLaunchProfileError, "trusted receipt"):
                admit_profile_fluid_job(**profile, **{**args, "input_bytes": b"substitute"})
            self.assertEqual({p.name for p in directory.iterdir()}, {"profile.json"})
            admitted = admit_profile_fluid_job(**profile, **args)
            path = directory / ("admission-" + admitted.generation_id)
            self.assertEqual(path.stat().st_uid, 0)
            self.assertEqual(path.stat().st_mode & 0o777, 0o400)
            raw = path.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), admitted.record_sha256)
            probe = r"""
import os, sys
for path, flags in ((sys.argv[1], os.O_RDONLY), (sys.argv[1], os.O_WRONLY),
                    (sys.argv[1] + '.other', os.O_WRONLY | os.O_CREAT | os.O_EXCL)):
    try:
        fd = os.open(path, flags | os.O_NOFOLLOW, 0o600)
    except PermissionError:
        continue
    else:
        os.close(fd)
        raise SystemExit(3)
"""
            for uid in (CORE_UID, MODELER_UID):
                process = subprocess.run([str(fixture.interpreter), "-I", "-S", "-B", "-c",
                                          probe, str(path)], cwd="/", env=_ENV, close_fds=True,
                                         capture_output=True, timeout=10, **_identity(uid))
                self.assertEqual(process.returncode, 0, process.stderr)
            def never_spawn():
                self.fail("refused admission must not start a worker")
            with self.assertRaisesRegex(OwnerLaunchProfileError, "independent record pin"):
                run_profile_fluid_job(**profile, admitted_job=replace(admitted, record_sha256="0"*64),
                                      held_worker=never_spawn)
            path.chmod(0o600)
            with self.assertRaisesRegex(OwnerLaunchProfileError, "read-only"):
                run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=never_spawn)
            path.write_bytes(raw + b" ")
            path.chmod(0o400)
            with self.assertRaisesRegex(OwnerLaunchProfileError, "independent record pin"):
                run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=never_spawn)
            self.assertEqual(fixture.worker_starts, 0)
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            print("Admission: exact receipt, denied Core/modeler record access, substitution refused", flush=True)

    def test_owner_profile_runtime_drift_refuses_before_dispatch(self):
        with self.enrolled_fixture(retained=True) as fixture:
            directory, profile = self.launch_profile(fixture)
            runtime = fixture.interpreter.parent.parent
            self.assertEqual(fixture.interpreter, runtime / "bin/python3")
            provisioned = decode_launcher_job(fixture.job)
            args = {"model_name": "native enrolled fixture", "input_bytes": fixture.input,
                    "input_receipt": ArtifactReceipt(provisioned.input_sha256, provisioned.input_size_bytes)}
            admitted = admit_profile_fluid_job(**profile, **args)

            probe = r"""
import os, sys
for path, flags in ((sys.argv[1], os.O_WRONLY), (sys.argv[2], os.O_WRONLY),
                    (sys.argv[3], os.O_WRONLY | os.O_CREAT | os.O_EXCL)):
    try:
        fd = os.open(path, flags | os.O_NOFOLLOW, 0o600)
    except PermissionError:
        continue
    else:
        os.close(fd)
        raise SystemExit(3)
"""
            for uid in (CORE_UID, MODELER_UID):
                process = subprocess.run([str(fixture.interpreter), "-I", "-S", "-B", "-c", probe,
                                          str(fixture.interpreter), str(runtime / "manifest.json"),
                                          str(runtime / "untrusted.py")], cwd="/", env=_ENV,
                                         close_fds=True, capture_output=True, timeout=10, **_identity(uid))
                self.assertEqual(process.returncode, 0, process.stderr)

            def never_spawn():
                self.fail("runtime refusal must precede worker creation")
            extra = runtime / "unlisted.py"
            extra.write_bytes(b"unlisted fixture")
            with self.assertRaisesRegex(ValueError, "unexpected installed path"):
                run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=never_spawn)
            with self.assertRaisesRegex(ValueError, "unexpected installed path"):
                admit_profile_fluid_job(**profile, **args)
            extra.unlink()
            fixture.interpreter.chmod(0o444)
            with self.assertRaisesRegex(ValueError, "not executable"):
                run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=never_spawn)
            fixture.interpreter.chmod(0o644)
            with fixture.interpreter.open("r+b") as handle:
                handle.write(b"X")
            fixture.interpreter.chmod(0o555)
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                run_profile_fluid_job(**profile, admitted_job=admitted, held_worker=never_spawn)
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                reconcile_profile_fluid_job(**profile, generation_id=admitted.generation_id)
            revoke_launch_profile(**profile)
            self.assertTrue((directory / "revoked").exists())
            self.assertEqual(fixture.worker_starts, 0)
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            print("Managed runtime: actual fixed interpreter, denied writes, drift refused before compute", flush=True)

    def test_joined_enrollment_wrong_pin_refuses_before_spawn(self):
        with self.enrolled_fixture() as fixture:
            fixture.settings["expected_manifest_sha256"] = "0"*64
            def never_spawn():
                self.fail("invalid enrollment must not spawn a worker")
            with self.assertRaisesRegex(AssertionError, "manifest differs from owner pin"):
                run_enrolled_fluid_job(fixture.job, core=fixture, held_worker=never_spawn,
                                       limits=_LIMITS, timeout_seconds=10)
            self.assertEqual(fixture.prepares, 1)
            self.assertEqual(fixture.outputs, [])
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])

    def test_joined_enrollment_descendant_refuses_before_submission(self):
        with self.enrolled_fixture() as fixture:
            with self.assertRaisesRegex(WorkerScopeError, "descendants remain"):
                run_enrolled_fluid_job(
                    fixture.job, core=fixture, held_worker=lambda: self.enrolled_worker(fixture, "descendant"),
                    limits=_LIMITS, timeout_seconds=10)
            self.assertEqual(fixture.prepares, 1)
            self.assertEqual(fixture.outputs, [])
            self.assertEqual(fixture.counts(), [1, 0, 0, 0])
            print("Native joined descendant refusal: one preparation, zero drafts or approvals", flush=True)


    def assert_real_artifact(self, fixture, output):
        artifact = json.loads(output)
        self.assertEqual(artifact["schema"], "arsnt.fluid-draft.v1")
        self.assertEqual(artifact["header"], _HEADER)
        self.assertEqual(set(artifact["tables"]), {"pvto", "pvdg", "pvtw", "density"})
        cols = {"pvto": ("rs", "pressure", "bo", "mu_o", "is_saturated"),
                "pvdg": ("pressure", "bg", "mu_g"),
                "pvtw": ("p_ref", "bw", "cw", "mu_w", "viscosibility"),
                "density": ("oil", "water", "gas")}
        with closing(sqlite3.connect(fixture.path.as_uri() + "?mode=ro", uri=True)) as con:
            self.assertEqual(con.execute("SELECT status FROM fluid_model_versions").fetchone()[0], "draft")
            for table, columns in cols.items():
                rows = artifact["tables"][table]
                self.assertTrue(rows)
                actual = con.execute("SELECT " + ",".join(columns) + " FROM " + table).fetchall()
                self.assertEqual(sorted(actual), sorted(tuple(row[c] for c in columns) for row in rows))
        sat = [row["pressure"] for row in artifact["tables"]["pvto"] if row["is_saturated"]]
        # Existing demo plausibility range, not a new engineering tolerance.
        self.assertTrue(80 < max(sat) < 250)
        self.assertEqual(fixture.worker_returncode, 0)
        self.assertEqual(fixture.telemetry["memory.events"]["oom_kill"], 0)
        self.assertEqual(fixture.telemetry["pids.events"]["max"], 0)
        self.assertGreater(fixture.telemetry["cpu.stat"]["usage_usec"], 0)
        self.assertGreater(fixture.telemetry["memory.peak"], 0)

    def test_joined_real_neqsim_draft_and_exact_replay(self):
        with self.enrolled_fixture(engineering=True) as fixture:
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            self.assertEqual(fixture.probe(), {key: "denied" for key in (
                "database_read", "database_write", "store", "bundle_write", "manifest_write")})
            result = run_enrolled_fluid_job(
                fixture.job, core=fixture, held_worker=lambda: self.enrolled_worker(fixture, "engineering"),
                limits=_JVM_LIMITS, timeout_seconds=_JVM_TIMEOUT)
            self.assertEqual(fixture.prepares, 1)
            self.assertEqual(len(fixture.outputs), 1)
            self.assertEqual(result["result"], "recorded_draft")
            self.assertFalse(result["acceptance_enabled"])
            self.assertFalse(result["replayed"])
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            self.assert_real_artifact(fixture, fixture.outputs[0])
            replay = fixture.submit(fixture.job, fixture.outputs[0])
            self.assertEqual(replay, {**result, "replayed": True})
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            print("Native real NeqSim: one draft, exact stored rows and replay, zero approvals, counters:",
                  fixture.telemetry, flush=True)

    def test_joined_real_neqsim_engine_refusal_never_submits(self):
        with self.enrolled_fixture(engineering=True, engine_refusal=True) as fixture:
            with self.assertRaisesRegex(WorkerIOError, "worker failed"):
                run_enrolled_fluid_job(
                    fixture.job, core=fixture, held_worker=lambda: self.enrolled_worker(fixture, "engineering"),
                    limits=_JVM_LIMITS, timeout_seconds=_JVM_TIMEOUT)
            self.assertEqual(fixture.prepares, 1)
            self.assertEqual(fixture.outputs, [])
            self.assertEqual(fixture.counts(), [1, 0, 0, 0])
            self.assertEqual(fixture.worker_returncode, ENGINE_PRESSURE_REFUSAL)
            self.assertEqual(fixture.telemetry["memory.events"]["oom_kill"], 0)
            self.assertEqual(fixture.telemetry["pids.events"]["max"], 0)
            print("Native real NeqSim refusal: no submit, draft or approval; counters:",
                  fixture.telemetry, flush=True)


    def assert_journal_protected(self, fixture):
        names = sorted(p.name for p in fixture.journal_path.iterdir())
        self.assertTrue(names)
        expected = {"directory": "denied"}
        for name in names:
            expected[name + ":read"] = expected[name + ":write"] = "denied"
        for uid in (CORE_UID, MODELER_UID):
            self.assertEqual(fixture.probe_journal(uid), expected)

    def retained_roundtrip(self, *, after_commit):
        with self.enrolled_fixture(engineering=True, retained=True) as fixture:
            self.assertEqual(fixture.counts(), [0, 0, 0, 0])
            submit = fixture.submit
            observed = []
            committed = []

            def lost_response(job, output):
                # First submission boundary must have a verifiably durable
                # ready record and completed scope; no second compute starts.
                with fixture.journal() as reopened:
                    self.assertEqual(reopened.load_ready("b"*32), (job, output))
                observed.append({"job_sha256": hashlib.sha256(job).hexdigest(),
                                 "artifact_sha256": hashlib.sha256(output).hexdigest(),
                                 "size_bytes": len(output)})
                if after_commit:
                    committed.append(submit(job, output))
                raise OSError("fixture lost response at submit boundary")

            fixture.submit = lost_response
            with fixture.journal() as journal:
                with self.assertRaises(EnrolledSubmitUnconfirmed):
                    run_retained_enrolled_fluid_job(
                        fixture.job, journal=journal, core=fixture,
                        held_worker=lambda: self.enrolled_worker(fixture, "engineering"),
                        limits=_JVM_LIMITS, timeout_seconds=_JVM_TIMEOUT)
            self.assertEqual(len(observed), 1)
            self.assertEqual(fixture.counts(), [1, int(after_commit), int(after_commit), 0])
            self.assertEqual((fixture.prepares, fixture.worker_starts), (1, 1))
            self.assert_journal_protected(fixture)
            with fixture.journal() as journal:
                job, output = journal.load_ready("b"*32)
                self.assertEqual(job, fixture.job)
                self.assertEqual(hashlib.sha256(output).hexdigest(), observed[0]["artifact_sha256"])
                # An already reserved generation cannot run a new computation.
                with self.assertRaisesRegex(SupervisorRetentionError, "already retained"):
                    run_retained_enrolled_fluid_job(
                        fixture.job, journal=journal, core=fixture,
                        held_worker=lambda: self.fail("duplicate computation"),
                        limits=_JVM_LIMITS, timeout_seconds=_JVM_TIMEOUT)
            # Fresh interpreter with independently reopened owner journal FD.
            # It has no original bytes, worker factory or prepare operation.
            first = json.loads(fixture.checked(fixture.fresh_recovery()))
            self.assertEqual(first["submissions"], observed)
            receipt = first["receipt"]
            self.assertEqual(receipt["result"], "recorded_draft")
            self.assertFalse(receipt["acceptance_enabled"])
            self.assertEqual(receipt["replayed"], after_commit)
            if after_commit:
                self.assertEqual(receipt, {**committed[0], "replayed": True})
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            self.assert_real_artifact(fixture, output)
            again = json.loads(fixture.checked(fixture.fresh_recovery()))
            self.assertEqual(again["submissions"], observed)
            self.assertEqual(again["receipt"], {**receipt, "replayed": True})
            self.assertEqual((fixture.prepares, fixture.worker_starts), (1, 1))
            self.assertEqual(fixture.counts(), [1, 1, 1, 0])
            print("Native retained NeqSim, lost response " + ("after" if after_commit else "before") +
                  " commit: fresh-process exact recovery and replay, one computation/draft, "
                  "zero approvals, journal DAC denied; counters:", fixture.telemetry, flush=True)

    def test_retained_real_neqsim_recovery_before_commit(self):
        self.retained_roundtrip(after_commit=False)

    def test_retained_real_neqsim_recovery_after_commit(self):
        self.retained_roundtrip(after_commit=True)

    def test_retained_real_neqsim_refusal_no_recovery_or_recompute(self):
        with self.enrolled_fixture(engineering=True, engine_refusal=True, retained=True) as fixture:
            with fixture.journal() as journal:
                with self.assertRaisesRegex(WorkerIOError, "worker failed"):
                    run_retained_enrolled_fluid_job(
                        fixture.job, journal=journal, core=fixture,
                        held_worker=lambda: self.enrolled_worker(fixture, "engineering"),
                        limits=_JVM_LIMITS, timeout_seconds=_JVM_TIMEOUT)
            self.assertEqual(fixture.worker_returncode, ENGINE_PRESSURE_REFUSAL)
            self.assertEqual(fixture.counts(), [1, 0, 0, 0])
            self.assertEqual(fixture.outputs, [])
            self.assertEqual(len(list(fixture.journal_path.iterdir())), 1)
            self.assertTrue(next(fixture.journal_path.iterdir()).name.startswith("job-"))
            self.assert_journal_protected(fixture)
            with fixture.journal() as journal:
                with self.assertRaisesRegex(SupervisorRetentionError, "already retained"):
                    run_retained_enrolled_fluid_job(
                        fixture.job, journal=journal, core=fixture,
                        held_worker=lambda: self.fail("duplicate computation"),
                        limits=_JVM_LIMITS, timeout_seconds=_JVM_TIMEOUT)
            recovery = fixture.fresh_recovery()
            self.assertEqual(recovery.returncode, REFUSED, recovery.stderr)
            self.assertEqual(json.loads(recovery.stdout), {"submissions": []})
            self.assertEqual((fixture.prepares, fixture.worker_starts), (1, 1))
            self.assertEqual(fixture.counts(), [1, 0, 0, 0])
            self.assertEqual(fixture.telemetry["memory.events"]["oom_kill"], 0)
            self.assertEqual(fixture.telemetry["pids.events"]["max"], 0)
            print("Native retained NeqSim refusal: unresolved reservation, fresh recovery and "
                  "duplicate computation refused, zero drafts/approvals; counters:", fixture.telemetry, flush=True)
