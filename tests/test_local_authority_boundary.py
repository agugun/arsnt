"""Disposable Linux discretionary access probes (#679), NOT authority verification.

Default tests run as the current unprivileged user. The optional distinct-UID
test is for a throwaway root Linux container ONLY, explicitly opted in.
No workspace inputs, real accounts, credential configuration or Core writes.
"""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


# A separate process acts only on synthetic paths inside the test's own temp
# directory. No helper takes paths from application or CLI configuration.
_PROBE = r"""
import json, os, pathlib, sqlite3, sys
root = pathlib.Path(sys.argv[1])
protected = root / "protected"
observed = {"uid": os.geteuid(), "gid": os.getegid(), "groups": os.getgroups()}
def probe(name, operation):
    try:
        operation()
    except (OSError, sqlite3.Error) as exc:
        observed[name] = type(exc).__name__
    else:
        observed[name] = "ok"
def update_db():
    con = sqlite3.connect(protected / "ledger.sqlite", timeout=0)
    try:
        con.execute("UPDATE synthetic_decisions SET label='changed'")
        con.commit()
    finally:
        con.close()
def replace(name):
    replacement = protected / (name + ".replacement")
    replacement.write_text("changed", encoding="utf-8")
    replacement.replace(protected / name)
probe("read_db", lambda: (protected / "ledger.sqlite").read_bytes())
probe("update_db", update_db)
probe("replace_evidence", lambda: replace("evidence.json"))
probe("replace_config", lambda: replace("config.toml"))
probe("replace_executable", lambda: replace("verifier.py"))
probe("replace_directory", lambda: protected.rename(root / "renamed"))
probe("write_ingress", lambda: (root / "ingress" / "proposal.json").write_text("untrusted"))
print(json.dumps(observed))
"""


def _fixture(root):
    # Private root-owned or same-user files, identities determined by caller.
    protected = root / "protected"
    protected.mkdir(mode=0o700)
    ingress = root / "ingress"
    ingress.mkdir()
    ingress.chmod(0o777)  # disposable drop-box only; contents are untrusted
    path = protected / "ledger.sqlite"
    con = sqlite3.connect(path)
    try:
        con.execute("CREATE TABLE synthetic_decisions (label TEXT NOT NULL)")
        con.execute("INSERT INTO synthetic_decisions VALUES ('original')")
        con.commit()
    finally:
        con.close()
    path.chmod(0o600)
    for name in ("evidence.json", "config.toml", "verifier.py"):
        p = protected / name
        p.write_text("original", encoding="utf-8")
        p.chmod(0o400)


def _probe(root, **identity):
    result = subprocess.run(
        [sys.executable, "-I", "-c", _PROBE, str(root)],
        cwd="/", capture_output=True, text=True, check=True, timeout=10,
        **identity,
    )
    return json.loads(result.stdout)


def _label(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT label FROM synthetic_decisions").fetchone()[0]
    finally:
        con.close()


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux DAC probe only")
class TestLocalAuthorityBoundary(unittest.TestCase):
    @unittest.skipIf(getattr(os, "geteuid", lambda: -1)() == 0, "negative control requires non-root user")
    def test_same_uid_can_modify_ledger_and_replace_readonly_evidence(self):
        with TemporaryDirectory(prefix="arsnt-authority-probe-", dir="/tmp") as td:
            root = Path(td)
            _fixture(root)
            result = _probe(root)
            self.assertEqual(result["uid"], os.geteuid())
            for name in ("read_db", "update_db", "replace_evidence", "replace_config",
                         "replace_executable", "replace_directory", "write_ingress"):
                self.assertEqual(result[name], "ok", (name, result))
            self.assertFalse((root / "protected").exists())
            self.assertEqual(_label(root / "renamed" / "ledger.sqlite"), "changed")
            for name in ("evidence.json", "config.toml", "verifier.py"):
                self.assertEqual((root / "renamed" / name).read_text(), "changed")

    @unittest.skipUnless(
        sys.platform.startswith("linux") and getattr(os, "geteuid", lambda: -1)() == 0
        and os.environ.get("ARSNT_DISPOSABLE_UID_LAB") == "1",
        "requires explicitly opted-in throwaway root Linux container with setuid/setgid",
    )
    def test_separate_unprivileged_uid_cannot_modify_protected_paths(self):
        # Numeric identity is limited to the child process; no OS accounts,
        # groups or privileges are created/granted. Root is only the lab
        # fixture owner, never the proposed ARSNT runtime account.
        with TemporaryDirectory(prefix="arsnt-authority-probe-", dir="/tmp") as td:
            root = Path(td)
            root.chmod(0o711)  # traversal, but no directory replacement by child
            _fixture(root)
            result = _probe(root, user=65534, group=65534, extra_groups=[])
            self.assertEqual(result["uid"], 65534)
            self.assertEqual(result["gid"], 65534)
            self.assertEqual(result["groups"], [])
            for name in ("read_db", "replace_evidence", "replace_config",
                         "replace_executable", "replace_directory"):
                self.assertEqual(result[name], "PermissionError", (name, result))
            self.assertEqual(result["update_db"], "OperationalError", result)
            self.assertEqual(result["write_ingress"], "ok")
            self.assertEqual(_label(root / "protected" / "ledger.sqlite"), "original")
            for name in ("evidence.json", "config.toml", "verifier.py"):
                self.assertEqual((root / "protected" / name).read_text(), "original")
            self.assertEqual((root / "ingress" / "proposal.json").read_text(), "untrusted")


if __name__ == "__main__":
    unittest.main()
