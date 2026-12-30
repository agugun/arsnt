"""Manual, disposable GitHub-hosted Ubuntu VM qualification only.

Never run this on a workstation, shared/self-hosted runner, or production.
Root is fixture owner only; no installed launcher or permissions are created.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import unittest

from arsnt.core.cgroup_scope import (
    _ControlFiles, _is_cgroup2_mount, _mount_id, _deadline as check_deadline,
    _read_file, _MAX_MOUNTINFO, parse_cgroup_population,
)
from arsnt.core.cgroup_resources import WorkerResourceLimits
from arsnt.core.native_worker_start import start_resource_limited_held_worker
from arsnt.core.worker_scope import WorkerScopeError, collect_scoped_worker_output
from arsnt.core.worker_io import WorkerIOError

_OPT_IN = os.environ.get("ARSNT_DISPOSABLE_NATIVE_CGROUP_LAB") == "1"
_HOSTED = os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
_ROOT = "/sys/fs/cgroup"
_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)

# Fixture-only limits, not a recommended engineering or production profile.
# Never modify the parent to enable controllers: absence fails qualification.
_LIMITS = WorkerResourceLimits(memory_bytes=64 * 1024 * 1024, swap_bytes=0,
                               max_tasks=8, cpu_quota_us=25000, cpu_period_us=100000)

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
