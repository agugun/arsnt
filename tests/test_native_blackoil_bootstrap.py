"""Ordinary process tests of lab artifact pipe; no JVM, UID or cgroup claim."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tests.native_blackoil_bootstrap import ENGINE_PRESSURE_REFUSAL


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux fixture pipe")
class NativeBlackOilBootstrapTests(unittest.TestCase):
    def exchange(self, engine, raw, *, invoke_main=False):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "arsnt" / "pvt"
            package.mkdir(parents=True)
            for path in (package / "__init__.py", package.parent / "__init__.py"):
                path.touch()
            (package / "blackoil_worker.py").write_text(
                "import os\nMAX_INPUT_BYTES = 64\n"
                "print('import diagnostic', flush=True)\n"
                "os.write(1, b'native import diagnostic\\n')\n" + engine)
            script = Path(__file__).with_name("native_blackoil_bootstrap.py").resolve()
            cmd = [sys.executable, "-I", "-S", "-B"]
            if invoke_main:
                # The unprivileged ordinary test only checks an EOF barrier:
                # it never proceeds to the real UID gate or dependency load.
                r, w = os.pipe()
                os.close(w)
                try:
                    return subprocess.run(cmd + [str(script), str(r), str(root)],
                                          input=raw, capture_output=True, pass_fds=(r,),
                                          timeout=5, cwd="/")
                finally:
                    os.close(r)
            # Direct helper exercise without the privileged fixture's identity
            # claims. Use a fake adapter deliberately logging at both levels.
            return subprocess.run(cmd + ["-c",
                "import runpy,sys; d=runpy.run_path(sys.argv[1]); "
                "d['compute_to_pipe'](sys.argv[2],sys.argv[2])", str(script), str(root)],
                input=raw, capture_output=True, timeout=5, cwd="/")

    def test_python_and_native_stdout_diagnostics_do_not_pollute_artifact(self):
        result = self.exchange(
            "def compute_black_oil_draft(raw):\n"
            "    print('compute diagnostic', flush=True)\n"
            "    os.write(1, b'native compute diagnostic\\n')\n"
            "    return raw\n", b'{"artifact":true}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'{"artifact":true}')
        for text in (b"import diagnostic", b"native import diagnostic",
                     b"compute diagnostic", b"native compute diagnostic"):
            self.assertIn(text, result.stderr)

    def test_failure_emits_no_artifact_and_pressure_refusal_is_distinct(self):
        for error, expected in (("RuntimeError('failed')", 1),
                                ("ValueError('p_min 399 must be below Psat 125.0 bar')",
                                 ENGINE_PRESSURE_REFUSAL)):
            with self.subTest(error=error):
                result = self.exchange(
                    "def compute_black_oil_draft(raw):\n"
                    "    os.write(1, b'partial diagnostic\\n')\n"
                    "    raise " + error + "\n", b"input")
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertEqual(result.stdout, b"")

    def test_closed_barrier_exits_before_dependency_import(self):
        result = self.exchange("raise AssertionError('must not import')\n", b"", invoke_main=True)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"")
