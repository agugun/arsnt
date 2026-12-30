"""Bounded worker exchange: real pipes with synthetic unprivileged children."""
import subprocess
import sys
import time
import unittest

from arsnt.core.artifact_admission import MAX_ARTIFACT_BYTES
from arsnt.core.worker_io import WorkerIOError, collect_worker_output


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux worker pipes")
class WorkerIOTests(unittest.TestCase):
    def child(self, source):
        proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", source],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, close_fds=True)
        self.addCleanup(self.cleanup, proc)
        return proc

    def cleanup(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=3)
        for stream in (proc.stdin, proc.stdout):
            stream.close()

    def refused(self, source, data=b"input", timeout=3, match=None):
        proc = self.child(source)
        start = time.monotonic()
        with self.assertRaisesRegex(WorkerIOError, match or ".+"):
            collect_worker_output(proc, data, timeout_seconds=timeout)
        self.assertIsNotNone(proc.poll())
        self.assertTrue(proc.stdin.closed and proc.stdout.closed)
        self.assertLess(time.monotonic() - start, timeout + 3)

    def test_full_duplex_maximum_payload_with_backpressure(self):
        # Child writes a full output before consuming input. A sequential
        # blocking write/read supervisor would deadlock on ordinary pipes.
        proc = self.child("import sys; sys.stdout.buffer.write(b'o'*4194304); "
                          "sys.stdout.flush(); data=sys.stdin.buffer.read(); "
                          "sys.exit(0 if data == b'i'*4194304 else 1)")
        raw = collect_worker_output(proc, b"i"*MAX_ARTIFACT_BYTES, timeout_seconds=10)
        self.assertEqual(raw, b"o"*MAX_ARTIFACT_BYTES)
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(proc.stdin.closed and proc.stdout.closed)

    def test_binary_round_trip(self):
        proc = self.child("import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())")
        data = bytes(range(256))*1024
        self.assertEqual(collect_worker_output(proc, data), data)

    def test_output_limit_and_empty_output(self):
        self.refused("import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'x'*4194305)",
                     match="output byte bound")
        self.refused("import sys; sys.stdin.buffer.read()", match="empty worker output")

    def test_nonzero_exit_with_valid_looking_output(self):
        self.refused("import sys; sys.stdin.buffer.read(); print('valid'); sys.exit(4)",
                     match="worker failed")

    def test_early_input_close_with_output(self):
        self.refused("import os,sys; os.close(0); print('valid'); sys.stdout.flush()",
                     b"i"*MAX_ARTIFACT_BYTES, match="closed input early")

    def test_stalled_input_and_output(self):
        self.refused("import time; time.sleep(10)", b"i"*MAX_ARTIFACT_BYTES,
                     timeout=0.25, match="deadline")
        self.refused("import sys,time; sys.stdin.buffer.read(); time.sleep(10)",
                     timeout=0.25, match="deadline")

    def test_stdout_eof_without_exit(self):
        self.refused("import sys,os,time; sys.stdin.buffer.read(); "
                     "os.write(1,b'valid'); os.close(1); time.sleep(10)",
                     timeout=0.25, match="deadline")

    def test_oversized_input_and_invalid_deadlines(self):
        self.refused("import time; time.sleep(10)", b"x"*(MAX_ARTIFACT_BYTES+1),
                     match="input byte bound")
        self.refused("import time; time.sleep(10)", b"", match="input byte bound")
        for timeout in (0, 121, float("nan"), float("inf"), True):
            with self.subTest(timeout=timeout):
                proc = self.child("import time; time.sleep(10)")
                with self.assertRaisesRegex(WorkerIOError, "invalid worker deadline"):
                    collect_worker_output(proc, b"input", timeout_seconds=timeout)
                self.assertIsNotNone(proc.poll())
