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
    CgroupV2WorkerScope, _ControlFiles, _is_cgroup2_mount, _mount_id,
    _read_file, _MAX_MOUNTINFO, parse_cgroup_population,
)
from arsnt.core.worker_scope import WorkerScopeError, collect_scoped_worker_output
from arsnt.core.worker_io import WorkerIOError

_OPT_IN = os.environ.get("ARSNT_DISPOSABLE_NATIVE_CGROUP_LAB") == "1"
_HOSTED = os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
_ROOT = "/sys/fs/cgroup"
_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)

# Trusted fixture program starts behind a one-byte pipe barrier. Only fixed
# synthetic operations execute after placement. No request-controlled code.
_CHILD = r"""
import os, sys, json, time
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
elif mode == "probe":
    observed = {}
    for field, path in (("scope", sys.argv[3]+"/cgroup.procs"),
                        ("ancestor", "/sys/fs/cgroup/cgroup.procs"),
                        ("kill", sys.argv[3]+"/cgroup.kill")):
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
            with CgroupV2WorkerScope(fd, expected_identity=expected, deadline=_deadline()) as scope:
                yield scope, fd, _ROOT+"/"+name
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

    def exchange(self, mode, expected_error=None, timeout=10):
        with self.new_scope() as (scope, fd, path):
            r, w = os.pipe()
            proc = None
            try:
                proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", _CHILD,
                                         str(r), mode, path], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        pass_fds=(r,), close_fds=True, cwd="/",
                                        env={"PATH": "/usr/bin:/bin"}, user=65534, group=65534,
                                        extra_groups=[], umask=0o077)
                os.close(r)
                r = None
                # Only move our still-held actual child into our fresh scope.
                # The candidate itself never opens cgroup.procs for write.
                self.assertIsNone(proc.poll())
                placement = os.open("cgroup.procs", os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
                                    dir_fd=fd)
                try:
                    raw = str(proc.pid).encode()
                    self.assertEqual(os.write(placement, raw), len(raw))
                finally:
                    os.close(placement)
                scope.record_placed_worker(proc.pid, deadline=_deadline())
                self.assertEqual(os.write(w, b"1"), 1)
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
                return result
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
                         {"scope": "denied", "ancestor": "denied", "kill": "denied"})
