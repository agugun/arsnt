"""Disposable process-boundary rehearsal, not a deployable launcher.

Default tests use the current account. Only an explicitly opted-in throwaway
Ubuntu root container may run the numeric-UID experiment; no real accounts,
workspace, permissions, sudo/polkit, or installation settings are modified.
"""
from dataclasses import asdict
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from arsnt.core import db
from arsnt.core.draft_generation_binding import DraftGenerationContext, bind_generation_artifact
from tests.test_atomic_fluid_draft import _HEADER, _tables

_SOURCE = Path(__file__).resolve().parents[1] / "arsnt"
_WORKSPACE = "a" * 64
# The trusted fixture supervisor writes this fixed script and context;
# neither path nor interpreter/module choice comes from the submitted bytes.
_WORKER = r"""
import json, os, pathlib, sys
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / "code"))
def main():
    if sys.argv[1:]:
        raise ValueError("extra arguments")
    from arsnt.core import db
    from arsnt.core.draft_generation_binding import DraftGenerationContext, GenerationArtifactBinding
    from arsnt.core.fixed_fluid_invocation import invoke_bound_fluid_once
    config = json.loads((root / "code" / "retained.json").read_text())
    expected_uid = config["core_uid"]
    expected_gid = config["core_gid"]
    if (not expected_uid or os.getresuid() != (expected_uid,) * 3
            or os.getresgid() != (expected_gid,) * 3
            or sorted(os.getgroups()) != config["groups"]):
        raise ValueError("wrong execution identity")
    binding = config["binding"]
    binding["context"] = DraftGenerationContext(**binding["context"])
    expected = GenerationArtifactBinding(**binding)
    fd = os.open(root / "protected" / "store", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        con = db.connect(root / "protected" / "model.db", upgrade=False)
        try:
            if db.pending(con) or con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version():
                raise ValueError("fixture needs current schema")
            receipt = invoke_bound_fluid_once(con, fd, expected, sys.stdin.buffer,
                                              workspace_sha256=config["workspace"])
        finally:
            con.close()
    finally:
        os.close(fd)
    print(json.dumps(receipt, separators=(",", ":")))
try:
    main()
except Exception:
    # Do not disclose exception text, paths, inputs or credentials. A failed
    # response is not proof of absent commit; reconcile using exact retry.
    print('{"result":"unconfirmed","acceptance_enabled":false}')
    sys.exit(2)
"""

_PROBE = r"""
import json, os, pathlib, sqlite3, sys
root = pathlib.Path(sys.argv[1])
def attempt(fn):
    try:
        fn()
    except (OSError, sqlite3.Error) as exc:
        return type(exc).__name__
    return "ok"
def modify_db():
    with sqlite3.connect(root / "protected" / "model.db") as c:
        c.execute("DELETE FROM fluid_generation_outcomes")
observed = {
    "uid": os.geteuid(), "groups": os.getgroups(),
    "read_db": attempt(lambda: (root / "protected" / "model.db").read_bytes()),
    "write_db": attempt(modify_db),
    "read_store": attempt(lambda: list((root / "protected" / "store").iterdir())),
    "config": attempt(lambda: (root / "code" / "retained.json").write_text("{}")),
    "worker": attempt(lambda: (root / "code" / "worker.py").write_text("changed")),
    "rename": attempt(lambda: (root / "protected").rename(root / "replacement")),
}
print(json.dumps(observed))
"""


def _fixture(root, core_uid):
    code = root / "code"
    package = code / "arsnt"
    package.mkdir(parents=True)
    shutil.copy2(_SOURCE / "__init__.py", package / "__init__.py")
    for folder in ("core", "validators", "deck"):
        shutil.copytree(_SOURCE / folder, package / folder,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    protected = root / "protected"
    protected.mkdir(mode=0o700)
    store = protected / "store"
    store.mkdir(mode=0o700)
    path = protected / "model.db"
    db.init_db(path)
    path.chmod(0o600)
    raw = json.dumps({"schema": "arsnt.fluid-draft.v1", "header": _HEADER,
                      "tables": _tables()}).encode()
    ctx = DraftGenerationContext(_WORKSPACE, "b"*32, "fixture fluid", "c"*64, None, None)
    expected = bind_generation_artifact(ctx, raw)
    (code / "retained.json").write_text(json.dumps(
        {"core_uid": core_uid, "core_gid": core_uid if os.geteuid() == 0 else os.getegid(),
         "groups": [] if os.geteuid() == 0 else sorted(os.getgroups()),
         "workspace": _WORKSPACE, "binding": asdict(expected)}))
    (code / "worker.py").write_text(_WORKER)
    # Root lab owns the executable/config; non-root same-UID fixture is
    # explicitly not protected against its own account.
    for entry in code.rglob("*"):
        entry.chmod(0o555 if entry.is_dir() else 0o444)
    code.chmod(0o555)
    if os.geteuid() == 0:
        for entry in (protected, store, path):
            os.chown(entry, core_uid, core_uid)
        root.chmod(0o711)
    return raw


def _counts(root):
    with sqlite3.connect(root / "protected" / "model.db") as con:
        return [con.execute("SELECT count(*) FROM " + table).fetchone()[0]
                for table in ("fluid_model_versions", "fluid_generation_outcomes", "approvals")]


def _command(root, args=()):
    return [sys.executable, "-I", "-S", "-B", str(root / "code" / "worker.py"), *args]


def _run(root, raw, *, args=(), cwd="/", env=None, **identity):
    return subprocess.run(_command(root, args), input=raw, cwd=cwd,
                          env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"} if env is None else env,
                          close_fds=True, capture_output=True, timeout=15, **identity)


def _restore_fixture_permissions(root):
    # Allow unprivileged TemporaryDirectory cleanup of readonly fixture code.
    code = root / "code"
    if code.exists():
        code.chmod(0o700)
        for entry in code.rglob("*"):
            if entry.is_dir():
                entry.chmod(0o700)


@unittest.skipUnless(sys.platform.startswith("linux") and os.geteuid() != 0,
                     "default same-UID Linux rehearsal requires non-root")
class SameUIDInvocationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="arsnt-fixed-invocation-", dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.addCleanup(_restore_fixture_permissions, self.root)
        self.raw = _fixture(self.root, os.geteuid())

    def _refused(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(json.loads(result.stdout),
                         {"result": "unconfirmed", "acceptance_enabled": False})

    def test_actual_commit_and_exact_retry(self):
        a = _run(self.root, self.raw)
        b = _run(self.root, self.raw)
        self.assertEqual((a.returncode, b.returncode), (0, 0), (a.stderr, b.stderr))
        first, replay = json.loads(a.stdout), json.loads(b.stdout)
        self.assertEqual(first["result"], "recorded_draft")
        self.assertFalse(first["acceptance_enabled"])
        self.assertFalse(first["replayed"])
        self.assertEqual(replay, {**first, "replayed": True})
        self.assertLess(len(a.stdout), 256)
        self.assertEqual(_counts(self.root), [1, 1, 0])

    def test_refuse_invalid_bytes_before_admission(self):
        for raw in (b"", self.raw+b"\n", self.raw+self.raw, b"x"*(4*1024*1024+1),
                    b'{"operation":"approve","path":"/tmp/anything"}'):
            with self.subTest(size=len(raw)):
                self._refused(_run(self.root, raw))
        self.assertEqual(_counts(self.root), [0, 0, 0])
        self.assertEqual(list((self.root / "protected" / "store").iterdir()), [])

    def test_no_args_or_environment_dispatch(self):
        hostile = self.root / "hostile"
        hostile.mkdir()
        (hostile / "arsnt.py").write_text("raise RuntimeError('shadow module')")
        self._refused(_run(self.root, self.raw, args=("--config", str(hostile))))
        result = _run(self.root, self.raw, cwd=hostile, env={
            "PYTHONPATH": str(hostile), "PYTHONHOME": str(hostile), "ARSNT_CONFIG": str(hostile),
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(_counts(self.root), [1, 1, 0])

    def test_supervisor_timeout_without_eof_and_exact_retry(self):
        proc = subprocess.Popen(_command(self.root), cwd="/", stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True)
        try:
            proc.stdin.write(self.raw)
            proc.stdin.flush()
            with self.assertRaises(subprocess.TimeoutExpired):
                proc.wait(timeout=0.5)   # keep pipe open; do not admit partial input
        finally:
            proc.kill()
            proc.communicate()
        self.assertEqual(_counts(self.root), [0, 0, 0])
        self.assertEqual(_run(self.root, self.raw).returncode, 0)
        self.assertEqual(_counts(self.root), [1, 1, 0])


def _ubuntu_lab():
    return (sys.platform.startswith("linux") and os.geteuid() == 0
            and os.environ.get("ARSNT_DISPOSABLE_UID_LAB") == "1"
            and platform.freedesktop_os_release().get("ID") == "ubuntu"
            and "microsoft" not in platform.release().lower())


@unittest.skipUnless(_ubuntu_lab(), "explicit disposable root Ubuntu UID lab only")
class UbuntuDistinctUIDInvocationTests(unittest.TestCase):
    def test_separate_numeric_identities_fixed_operation(self):
        # Root supervisor provisions only this fixture and demotes children.
        core, modeler = 65532, 65534
        with TemporaryDirectory(prefix="arsnt-fixed-uid-lab-", dir="/tmp") as td:
            root = Path(td)
            raw = _fixture(root, core)
            core_identity = {"user": core, "group": core, "extra_groups": [], "umask": 0o077}
            modeler_identity = {"user": modeler, "group": modeler, "extra_groups": [], "umask": 0o077}
            probe = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", _PROBE, str(root)],
                                   cwd="/", capture_output=True, check=True, timeout=15,
                                   env={"PATH": "/usr/bin:/bin"}, **modeler_identity)
            observed = json.loads(probe.stdout)
            self.assertEqual(observed["uid"], modeler)
            self.assertEqual(observed["groups"], [])
            for field in ("read_db", "read_store", "config", "worker", "rename"):
                self.assertEqual(observed[field], "PermissionError", observed)
            self.assertEqual(observed["write_db"], "OperationalError", observed)
            self.assertEqual(_run(root, raw, **modeler_identity).returncode, 2)
            valid = _run(root, raw, **core_identity)
            self.assertEqual(valid.returncode, 0, valid.stderr)
            self.assertEqual(json.loads(valid.stdout)["replayed"], False)
            self.assertEqual(json.loads(_run(root, raw, **core_identity).stdout)["replayed"], True)
            self.assertEqual(_counts(root), [1, 1, 0])


if __name__ == "__main__":
    unittest.main()
