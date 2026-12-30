"""Prepared supervisor lab: fixed test-only operation, never an installation.

No real accounts, credentials, host permission changes or approval route.
Default run exercises process mechanics; explicit disposable Ubuntu root lab
uses distinct non-admin numeric Core/modeler identities.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from arsnt.core import db
from arsnt.core.artifact_admission import MAX_ARTIFACT_BYTES
from arsnt.core.launcher_job import decode_launcher_job, encode_launcher_job
from dataclasses import replace
from arsnt.core.worker_io import collect_worker_output
from tests.test_atomic_fluid_draft import _HEADER, _tables
from tests.test_fixed_fluid_invocation import (
    _SOURCE, _WORKSPACE, _BACKUP_HOLDER, _PROBE, _hold_backup,
    _assert_private_sidecars, _restore_fixture_permissions, _ubuntu_lab,
)

# Fixture supervisor independently selects input and context. Worker stdout
# never supplies these values. These scripts are disposable test programs.
_CORE_PREFIX = r"""
import json, os, pathlib, sys
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / "code"))
def main():
    if sys.argv[1:]:
        raise ValueError("extra arguments")
    cfg = json.loads((root / "code" / "prepared.json").read_text())
    uid, gid = cfg["core_uid"], cfg["core_gid"]
    if (not uid or os.getresuid() != (uid,)*3 or os.getresgid() != (gid,)*3
            or sorted(os.getgroups()) != cfg["groups"]):
        raise ValueError("wrong execution identity")
    from arsnt.core import db
    from arsnt.core.artifact_admission import admit_artifact_bytes, MAX_ARTIFACT_BYTES
    from arsnt.core.launcher_job import create_launcher_job, prepare_launcher_job, submit_launcher_job
    con = db.connect(root / "protected" / "model.db", upgrade=False)
    try:
        if db.pending(con) or con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version():
            raise ValueError("fixture needs current schema")
        fd = os.open(root / "protected" / "store", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
"""
_CORE_SUFFIX = r"""
        finally:
            os.close(fd)
    finally:
        con.close()
    sys.stdout.buffer.write(out)
try:
    main()
except Exception:
    print('{"result":"unconfirmed","acceptance_enabled":false}')
    sys.exit(2)
"""
_ADMIT = _CORE_PREFIX + r"""
            raw = sys.stdin.buffer.read(MAX_ARTIFACT_BYTES + 1)
            receipt = admit_artifact_bytes(fd, raw, claimed_sha256=cfg["input_sha256"])
            out = create_launcher_job(fd, receipt, workspace_sha256=cfg["workspace"],
                                      generation_id=cfg["generation"], model_name=cfg["model_name"])
""" + _CORE_SUFFIX
_PREPARE = _CORE_PREFIX + r"""
            if sys.stdin.buffer.read(1):
                raise ValueError("preparation takes no request")
            job = (root / "code" / "job.json").read_bytes()
            out = prepare_launcher_job(con, fd, job, installed_workspace_sha256=cfg["workspace"])
""" + _CORE_SUFFIX
_SUBMIT = _CORE_PREFIX + r"""
            job = (root / "code" / "job.json").read_bytes()
            result = submit_launcher_job(con, fd, job, sys.stdin.buffer,
                                         installed_workspace_sha256=cfg["workspace"])
            out = json.dumps(result, separators=(",", ":")).encode()
""" + _CORE_SUFFIX
# Synthetic compute only, no actual solver/engineering claim. Input bytes are
# sent to the modeler after Core has committed the preparation.
_COMPUTE = r"""
import json, sys
raw = sys.stdin.buffer.read(65537)
if not raw or len(raw) > 65536 or sys.argv[1:]:
    sys.exit(2)
request = json.loads(raw)
tables = request["tables"]
for row in tables["pvto"]:
    row["mu_o"] *= request["scale"]
print(json.dumps({"schema":"arsnt.fluid-draft.v1","header":request["header"],"tables":tables},
                 separators=(",", ":")), end="")
"""


def _input(scale=1.01):
    return json.dumps({"header": _HEADER, "tables": _tables(), "scale": scale},
                      separators=(",", ":")).encode()


def _fixture(root, core_uid, *, admit_input=True):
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
    raw_input = _input()
    config = {"core_uid": core_uid, "core_gid": core_uid if os.geteuid() == 0 else os.getegid(),
              "groups": [] if os.geteuid() == 0 else sorted(os.getgroups()),
              "workspace": _WORKSPACE, "generation": "b"*32, "model_name": "prepared fixture",
              "input_sha256": hashlib.sha256(raw_input).hexdigest()}
    (code / "prepared.json").write_text(json.dumps(config))
    for filename, script in (("admit.py", _ADMIT), ("prepare.py", _PREPARE), ("submit.py", _SUBMIT),
                             ("compute.py", _COMPUTE), ("backup_holder.py", _BACKUP_HOLDER)):
        (code / filename).write_text(script)
    for entry in code.rglob("*"):
        entry.chmod(0o555 if entry.is_dir() else 0o444)
    code.chmod(0o555)
    if os.geteuid() == 0:
        for entry in (protected, store, path):
            os.chown(entry, core_uid, core_uid)
        root.chmod(0o711)
    if admit_input:
        identity = ({"user": core_uid, "group": core_uid, "extra_groups": [], "umask": 0o077}
                    if os.geteuid() == 0 else {})
        receipt = _run(root, "admit.py", raw_input, **identity)
        if receipt.returncode != 0:
            raise AssertionError(receipt.stderr)
        job = decode_launcher_job(receipt.stdout)
        if job.input_sha256 != config["input_sha256"] or job.input_size_bytes != len(raw_input):
            raise AssertionError("independent verified input identity mismatch")
        _write_job(root, receipt.stdout)
    return raw_input


def _write_job(root, raw):
    # Fixture-owner-only provisioning or negative-test mutation, never a
    # worker-controlled file or a production enrollment mechanism.
    code = root / "code"
    path = code / "job.json"
    code.chmod(0o755)
    if path.exists():
        path.chmod(0o644)
    try:
        path.write_bytes(raw)
        path.chmod(0o444)
    finally:
        code.chmod(0o555)


def _command(root, filename):
    # Filename is a literal chosen by the test supervisor, never worker input.
    return [sys.executable, "-I", "-S", "-B", str(root / "code" / filename)]


_PREPARED_PROBE = (_PROBE.replace('retained.json', 'prepared.json').replace('worker.py', 'submit.py')
                   .replace('    "rename":', '    "job": attempt(lambda: (root / "code" / "job.json").write_text("{}")),\n    "rename":'))

_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}


def _run(root, filename, data=b"", **identity):
    return subprocess.run(_command(root, filename), input=data, cwd="/", env=_ENV,
                          close_fds=True, capture_output=True, timeout=15, **identity)


def _compute_output(root, raw_input, **identity):
    """Fixture uses the bounded collector with fixed supervisor-selected child."""
    proc = subprocess.Popen(_command(root, "compute.py"), stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            cwd="/", env=_ENV, close_fds=True, **identity)
    return collect_worker_output(proc, raw_input, timeout_seconds=10)


def _state(root):
    with closing(sqlite3.connect(root / "protected" / "model.db")) as con:
        return [con.execute(q).fetchone()[0] for q in (
            "SELECT count(*) FROM fluid_generation_preparations",
            "SELECT count(*) FROM fluid_generation_preparations WHERE binding_sha256 IS NOT NULL",
            "SELECT count(*) FROM fluid_generation_outcomes",
            "SELECT count(*) FROM fluid_model_versions",
            "SELECT count(*) FROM approvals",
        )]


def _restore(case, source, backup, raw, initial, uid, **identity):
    with TemporaryDirectory(prefix="arsnt-prepared-restore-", dir="/tmp") as td:
        root = Path(td)
        try:
            _fixture(root, uid, admit_input=False)
            shutil.copyfile(backup, root / "protected" / "model.db")
            job_raw = (source / "code" / "job.json").read_bytes()
            _write_job(root, job_raw)
            job = decode_launcher_job(job_raw)
            for digest in (job.input_sha256, hashlib.sha256(raw).hexdigest()):
                name = "sha256-" + digest
                dest = root / "protected" / "store" / name
                shutil.copyfile(source / "protected" / "store" / name, dest)
                dest.chmod(0o400)
                if os.geteuid() == 0:
                    os.chown(dest, uid, uid)
            case.assertEqual(_state(root), [1, 1, 1, 1, 0])
            replay = _run(root, "submit.py", raw, **identity)
            case.assertEqual(replay.returncode, 0, replay.stderr)
            case.assertEqual(json.loads(replay.stdout), {**initial, "replayed": True})
            case.assertEqual(_state(root), [1, 1, 1, 1, 0])
        finally:
            _restore_fixture_permissions(root)


class _Checks:
    def refused(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"result": "unconfirmed", "acceptance_enabled": False})

    def flow(self, root, raw_input, core_identity, modeler_identity, uid):
        self.assertEqual(_state(root), [0, 0, 0, 0, 0])
        job_raw = (root / "code" / "job.json").read_bytes()
        job = decode_launcher_job(job_raw)
        input_object = root / "protected" / "store" / ("sha256-" + job.input_sha256)
        self.assertEqual(input_object.read_bytes(), raw_input)
        self.refused(_run(root, "submit.py", b"not prepared", **core_identity))
        self.refused(_run(root, "prepare.py", b"unexpected request", **core_identity))
        _write_job(root, encode_launcher_job(replace(job, workspace_sha256="e"*64)))
        self.refused(_run(root, "prepare.py", **core_identity))
        _write_job(root, job_raw)
        self.assertEqual(_state(root), [0, 0, 0, 0, 0])
        prepared = _run(root, "prepare.py", **core_identity)
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertEqual(prepared.stdout, raw_input)
        self.assertEqual(_state(root), [1, 0, 0, 0, 0])
        self.assertEqual(list((root / "protected" / "store").iterdir()), [input_object])
        _write_job(root, encode_launcher_job(replace(job, model_name="wrong model")))
        self.refused(_run(root, "submit.py", b"untrusted output", **core_identity))
        _write_job(root, job_raw)
        for malformed in (b"", b'{"operation":"approve"}', b"x"*(MAX_ARTIFACT_BYTES+1)):
            self.refused(_run(root, "submit.py", malformed, **core_identity))
        self.assertEqual(_state(root), [1, 0, 0, 0, 0])
        self.assertEqual(list((root / "protected" / "store").iterdir()), [input_object])
        # A failed compute is never forwarded to the Core submit operation.
        with self.assertRaises(ValueError):
            _compute_output(root, b"not JSON", **modeler_identity)
        self.assertEqual(_state(root), [1, 0, 0, 0, 0])
        raw = _compute_output(root, prepared.stdout, **modeler_identity)
        self.assertEqual(_state(root), [1, 0, 0, 0, 0])
        # Input object must be independently reverified before submit.
        input_object.chmod(0o600)
        input_object.write_bytes(b"x" * len(raw_input))
        input_object.chmod(0o400)
        self.refused(_run(root, "submit.py", raw, **core_identity))
        self.assertEqual(_state(root), [1, 0, 0, 0, 0])
        self.assertEqual(list((root / "protected" / "store").iterdir()), [input_object])
        input_object.chmod(0o600)
        input_object.write_bytes(raw_input)
        input_object.chmod(0o400)
        first = _run(root, "submit.py", raw, **core_identity)
        self.assertEqual(first.returncode, 0, first.stderr)
        initial = json.loads(first.stdout)
        self.assertEqual(initial["result"], "recorded_draft")
        self.assertFalse(initial["replayed"])
        self.assertFalse(initial["acceptance_enabled"])
        self.assertEqual(_state(root), [1, 1, 1, 1, 0])
        with closing(sqlite3.connect(root / "protected" / "model.db")) as con:
            self.assertAlmostEqual(con.execute("SELECT mu_o FROM pvto ORDER BY rs,pressure LIMIT 1").fetchone()[0],
                                   _tables()["pvto"][0]["mu_o"]*1.01)
            self.assertEqual(con.execute("SELECT input_sha256 FROM fluid_generation_preparations").fetchone()[0],
                             hashlib.sha256(raw_input).hexdigest())
        replay = _run(root, "submit.py", raw, **core_identity)
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertEqual(json.loads(replay.stdout), {**initial, "replayed": True})
        # Loss of input denies even exact replay; recovery uses the exact
        # retained input object, not regeneration or a caller-supplied hash.
        parked = root / "protected" / "parked-input"
        input_object.rename(parked)
        self.refused(_run(root, "submit.py", raw, **core_identity))
        self.assertEqual(_state(root), [1, 1, 1, 1, 0])
        parked.rename(input_object)
        other = _compute_output(root, _input(1.02), **modeler_identity)
        self.refused(_run(root, "submit.py", other, **core_identity))
        self.assertEqual(_state(root), [1, 1, 1, 1, 0])
        self.assertEqual(len(list((root / "protected" / "store").iterdir())), 2)
        return raw, initial


@unittest.skipUnless(sys.platform.startswith("linux") and os.geteuid()!=0, "non-root Linux")
class SameUIDPreparedSupervisorTests(unittest.TestCase, _Checks):
    def test_preparation_compute_seal_persist_replay(self):
        with TemporaryDirectory(prefix="arsnt-prepared-lab-", dir="/tmp") as td:
            root = Path(td)
            try:
                data = _fixture(root, os.geteuid())
                raw, initial = self.flow(root, data, {}, {}, os.geteuid())
                with _hold_backup(root) as backup:
                    _assert_private_sidecars(self, root, os.geteuid())
                    _restore(self, root, backup, raw, initial, os.geteuid())
            finally:
                _restore_fixture_permissions(root)


@unittest.skipUnless(_ubuntu_lab(), "explicit disposable root Ubuntu UID lab only")
class UbuntuPreparedSupervisorTests(unittest.TestCase, _Checks):
    def test_full_prepared_supervisor_separate_identities(self):
        core, modeler = 65532, 65534
        ci = {"user": core, "group": core, "extra_groups": [], "umask": 0o077}
        mi = {"user": modeler, "group": modeler, "extra_groups": [], "umask": 0o077}
        with TemporaryDirectory(prefix="arsnt-prepared-uid-lab-", dir="/tmp") as td:
            root = Path(td)
            data = _fixture(root, core)
            self.refused(_run(root, "admit.py", data, **mi))
            self.refused(_run(root, "prepare.py", **mi))
            self.refused(_run(root, "submit.py", b"fake", **mi))
            raw, initial = self.flow(root, data, ci, mi, core)
            with _hold_backup(root, **ci) as backup:
                _assert_private_sidecars(self, root, core)
                probe = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", _PREPARED_PROBE, str(root)],
                                       cwd="/", env=_ENV, capture_output=True, check=True, timeout=15, **mi)
                observed = json.loads(probe.stdout)
                self.assertEqual(observed["uid"], modeler)
                self.assertEqual(observed["groups"], [])
                for field in ("read_db", "read_store", "config", "job", "worker", "rename", "read_model.db-wal", "write_model.db-wal",
                              "read_model.db-shm", "write_model.db-shm", "read_backup.db", "write_backup.db"):
                    self.assertEqual(observed[field], "PermissionError", observed)
                self.assertEqual(observed["write_db"], "OperationalError", observed)
                _restore(self, root, backup, raw, initial, core, **ci)
            self.assertEqual(_state(root), [1, 1, 1, 1, 0])


if __name__ == "__main__":
    unittest.main()
