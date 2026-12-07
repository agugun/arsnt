"""tools/get.sh's apt install, with every system command stubbed: which repository it reads (#220), the
launcher an older install left in ~/.local/bin (#222), and the agents' workspace it makes (#239)."""
import json
import subprocess
import sys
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
    "arsnt": 'echo "arsnt 0.6.0 (release v0.6.0)"',          # an older install first on PATH
}
OLD_LAUNCHER = '#!/usr/bin/env python3\n"""arsnt on PATH: runs the right install\'s arsnt (0.6: checkouts only)."""\n'



def run_get_sh(tmp_path, os_release, **env):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, body in STUBS.items():
        (bin_ / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_ / name).chmod(0o755)
    prefix = tmp_path / "opt-arsnt" / "bin"                          # what `apt install arsnt` would have put there
    prefix.mkdir(parents=True)
    (prefix / "arsnt").write_text('#!/bin/bash\n[ "$1" = workspace ] && { echo "$@" >>"$ARSNT_LOG"; '
                                  'exit "${ARSNT_FAIL:-0}"; }\necho "arsnt 0.7.1"\n')
    (prefix / "python").write_text(f'#!/bin/bash\nexec {sys.executable} "$@"\n')
    for f in prefix.iterdir():
        f.chmod(0o755)
    (tmp_path / "os-release").write_text(os_release)
    log = tmp_path / "curl.log"
    e = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path), "STUB_LOG": str(log),
         "ARSNT_LOG": str(tmp_path / "arsnt.log"),
         "ARSNT_OS_RELEASE": str(tmp_path / "os-release"), "ARSNT_APT_PREFIX": str(prefix.parent), **env}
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
    assert f"arsnt 0.7.1 in {tmp_path / 'opt-arsnt'}" in r.stdout          # the package's version, not PATH's
    assert "launcher" not in r.stdout and "note" not in r.stdout          # nothing in ~/.local/bin to see to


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


def home_launcher(tmp_path, text=OLD_LAUNCHER, user_dir=None):
    launcher = tmp_path / ".local" / "bin" / "arsnt"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(text)
    launcher.chmod(0o755)
    if user_dir:
        cfg = tmp_path / ".config" / "arsnt" / "modes.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"mode": "user", "user": {"dir": user_dir, "workspace": None},
                                   "dev": {"dir": str(tmp_path / "repo"), "workspace": None}}))
    return launcher


def test_an_older_launcher_is_replaced_and_the_user_install_named(tmp_path):
    """#222: 0.6's launcher, which knows only checkouts, gives way to the package's; the user install still set to
    the old checkout is named, with how to make the package the user install."""
    launcher = home_launcher(tmp_path, user_dir=str(tmp_path / "arsnt"))
    r, _ = run_get_sh(tmp_path, NOBLE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "def venv_bin(" in launcher.read_text() and launcher.stat().st_mode & 0o111
    assert f"the arsnt launcher ({launcher})" in r.stdout
    assert f"your user install is {tmp_path / 'arsnt'}" in r.stdout
    assert f"arsnt mode set user-dir {tmp_path / 'opt-arsnt'} && arsnt mode user" in r.stdout


def test_a_current_or_linked_launcher_is_left_alone(tmp_path):
    current = "#!/usr/bin/env python3\n# arsnt on PATH: runs the right install\ndef venv_bin(install): ...\n"
    launcher = home_launcher(tmp_path, current, user_dir=str(tmp_path / "opt-arsnt"))
    r, _ = run_get_sh(tmp_path, NOBLE)
    assert r.returncode == 0 and launcher.read_text() == current
    assert "launcher" not in r.stdout and "note" not in r.stdout        # and the user install is the package already

    other = tmp_path / "linked"
    other.mkdir()
    clone = other / "launcher.py"
    clone.write_text(OLD_LAUNCHER)
    launcher.unlink()
    launcher.symlink_to(clone)                                          # a development clone's tools/arsnt
    r, _ = run_get_sh(other, NOBLE, HOME=str(tmp_path))
    assert r.returncode == 0 and clone.read_text() == OLD_LAUNCHER


def workspace_calls(tmp_path):
    log = tmp_path / "arsnt.log"
    return log.read_text().splitlines() if log.exists() else []


def test_the_workspace_is_created(tmp_path):
    """#239: as the Windows installer does, get.sh makes ~/opm-agents and says to open the AI tool there."""
    r, _ = run_get_sh(tmp_path, NOBLE)
    ws = tmp_path / "opm-agents"
    assert r.returncode == 0, r.stdout + r.stderr
    assert workspace_calls(tmp_path) == [f"workspace create {ws}"]
    assert f"Installed, with the agents' workspace: {ws}" in r.stdout
    assert f"cd {ws} && claude" in r.stdout and "--client copilot" in r.stdout
    assert "arsnt workspace create ~/opm-agents" not in r.stdout          # nothing left to do by hand


def test_an_existing_workspace_is_updated(tmp_path):
    ws = tmp_path / "studies" / "ws"
    ws.mkdir(parents=True)
    (ws / "arsnt.toml").write_text("")
    r, _ = run_get_sh(tmp_path, NOBLE, WORKSPACE="~/studies/ws")
    assert r.returncode == 0, r.stdout + r.stderr
    assert workspace_calls(tmp_path) == [f"workspace update {ws}"]


def test_no_workspace(tmp_path):
    r, _ = run_get_sh(tmp_path, NOBLE, NO_WORKSPACE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert workspace_calls(tmp_path) == []
    assert "arsnt workspace create ~/opm-agents" in r.stdout               # the next step, by hand


def test_a_workspace_that_fails_fails_the_install(tmp_path):
    """A failed workspace doesn't look like success: get.sh exits 1, with the command to run again."""
    r, _ = run_get_sh(tmp_path, NOBLE, ARSNT_FAIL="1")
    assert r.returncode == 1
    assert f"the workspace wasn't created (see above). Again: arsnt workspace create {tmp_path / 'opm-agents'}" \
        in r.stdout
