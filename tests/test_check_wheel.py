"""tools/check_wheel.sh refuses a wheel that holds anything but the arsnt package (#225)."""
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[1] / "tools" / "check_wheel.sh"
DIST_INFO = "arsnt-9.9.9.dist-info"


def wheel(tmp_path, *extra):
    w = tmp_path / "arsnt-9.9.9-py3-none-any.whl"
    with zipfile.ZipFile(w, "w") as z:
        z.writestr("arsnt/__init__.py", '__version__ = "9.9.9"\n')
        z.writestr("arsnt/cli.py", "")
        z.writestr(f"{DIST_INFO}/METADATA", "Name: arsnt\nVersion: 9.9.9\n")
        z.writestr(f"{DIST_INFO}/RECORD", "")
        for name in extra:
            z.writestr(name, "")
    return w


def check(w):
    env = dict(os.environ, ONLY_CONTENTS="1", PYTHON=sys.executable)
    return subprocess.run(["bash", str(CHECK), str(w)], env=env, capture_output=True, text=True, timeout=60)


def test_the_arsnt_package_alone_passes(tmp_path):
    r = check(wheel(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "the arsnt package and its metadata, nothing else" in r.stdout


@pytest.mark.parametrize("extra, named", [
    (["opmagent/__init__.py", "opmagent/cli.py"], "opmagent/"),         # 0.3's package, from a stale build/
    (["tests/test_x.py", "stray.py"], "stray.py/ tests/"),
], ids=["stale-package", "tests-and-a-module"])
def test_anything_else_is_refused_and_named(tmp_path, extra, named):
    r = check(wheel(tmp_path, *extra))
    assert r.returncode == 1
    assert f"the wheel holds {named}" in r.stderr and "rm -rf build dist" in r.stderr


def test_not_a_wheel(tmp_path):
    bad = tmp_path / "arsnt-9.9.9-py3-none-any.whl"
    bad.write_text("not a zip")
    r = check(bad)
    assert r.returncode == 1 and "can't read" in r.stderr
