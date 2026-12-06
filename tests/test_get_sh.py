"""tools/get.sh's apt install, with every system command stubbed: which repository it reads (#220)."""
import subprocess
from pathlib import Path

import pytest

GET_SH = Path(__file__).resolve().parents[1] / "tools" / "get.sh"
LATEST = "https://github.com/agugun/arsnt/releases/latest/download/"

STUBS = {
    "id": 'echo 1000',
    "sudo": '[ "$1" = tee ] && { cat >/dev/null; exit 0; }; exec "$@"',
    "apt-get": 'exit 0',
    "add-apt-repository": 'exit 0',
    "gpg": 'exit 0',
    "curl": 'echo "$@" >>"$STUB_LOG"',
    "arsnt": 'echo "arsnt 9.9.9"',
}


def run_get_sh(tmp_path, os_release, **env):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, body in STUBS.items():
        (bin_ / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_ / name).chmod(0o755)
    (tmp_path / "os-release").write_text(os_release)
    log = tmp_path / "curl.log"
    e = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path), "STUB_LOG": str(log),
         "ARSNT_OS_RELEASE": str(tmp_path / "os-release"), **env}
    r = subprocess.run(["bash", str(GET_SH)], env=e, capture_output=True, text=True, timeout=60)
    return r, log.read_text() if log.exists() else ""


NOBLE = 'NAME="Ubuntu"\nVERSION="24.04.1 LTS (Noble Numbat)"\nID=ubuntu\nVERSION_ID="24.04"\n'


def test_the_latest_release_repository_whatever_os_release_says(tmp_path):
    """os-release's VERSION ("24.04.1 LTS (Noble Numbat)") is not the release to install."""
    r, curls = run_get_sh(tmp_path, NOBLE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"{LATEST}arsnt-archive-keyring.gpg" in curls
    assert f"the ARSNT apt source: {LATEST}" in r.stdout
    assert "warn" not in r.stdout


def test_a_given_release(tmp_path):
    r, curls = run_get_sh(tmp_path, NOBLE, VERSION="v0.7.0")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "https://github.com/agugun/arsnt/releases/download/v0.7.0/arsnt-archive-keyring.gpg" in curls


def test_a_newer_ubuntu_warns_and_installs(tmp_path):
    r, curls = run_get_sh(tmp_path, NOBLE.replace("24.04", "26.04").replace("Noble Numbat", "Resolute Raccoon"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "warn Ubuntu 26.04" in r.stdout and f"{LATEST}arsnt-archive-keyring.gpg" in curls


@pytest.mark.parametrize("os_release, says", [
    (NOBLE.replace("24.04", "22.04").replace("Noble Numbat", "Jammy Jellyfish"), "Ubuntu 22.04 isn't supported"),
    ('ID=debian\nVERSION_ID="12"\nVERSION="12 (bookworm)"\n', "the apt package is for Ubuntu"),
], ids=["ubuntu-22.04", "debian"])
def test_refuses_other_systems(tmp_path, os_release, says):
    r, curls = run_get_sh(tmp_path, os_release)
    assert r.returncode == 1 and says in r.stdout and curls == ""
