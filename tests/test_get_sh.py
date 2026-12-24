"""tools/get.sh's apt install, with every system command stubbed: which repository it reads (#220), the
launcher an older install left in ~/.local/bin (#222), the agents' workspace it makes (#239), and the OPM PPA tried
again when Launchpad doesn't answer (#276)."""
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
    "apt-get": 'echo "$@" >>"$APT_LOG"; [ "$*" != "install -yq ${APT_FAIL:-none}" ]',
    # fails its first $PPA_FAILS calls, as when Launchpad answers 504 (#276); counts them in $PPA_LOG
    "add-apt-repository": 'echo "$@" >>"$PPA_LOG"; n=$(wc -l <"$PPA_LOG"); '
                          '[ "$n" -gt "${PPA_FAILS:-0}" ] || { echo "${PPA_ERR:-HTTP Error 504: Gateway Time-out}" >&2; exit "${PPA_RC:-1}"; }',
    "gpg": 'exit 0',
    "curl": 'echo "$@" >>"$STUB_LOG"',
    "arsnt": 'echo "arsnt 0.6.0 (release v0.6.0)"',          # an older install first on PATH
}
OLD_LAUNCHER = '#!/usr/bin/env python3\n"""arsnt on PATH: runs the right install\'s arsnt (0.6: checkouts only)."""\n'



def run_get_sh(tmp_path, os_release, **env):
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    for name, body in STUBS.items():
        (bin_ / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_ / name).chmod(0o755)
    prefix = tmp_path / "opt-arsnt" / "bin"                          # what `apt install arsnt` would have put there
    prefix.mkdir(parents=True, exist_ok=True)
    (prefix / "arsnt").write_text('#!/bin/bash\n[ "$1" = workspace ] && { echo "$@" >>"$ARSNT_LOG"; '
                                  'exit "${ARSNT_FAIL:-0}"; }\necho "arsnt 0.7.1"\n')
    (prefix / "python").write_text(f'#!/bin/bash\nexec {sys.executable} "$@"\n')
    for f in prefix.iterdir():
        f.chmod(0o755)
    (tmp_path / "os-release").write_text(os_release)
    sources_dir = tmp_path / "sources.list.d"
    sources_dir.mkdir(exist_ok=True)
    log = tmp_path / "curl.log"
    if "ARSNT_TTY" not in env:
        env.setdefault("CLIENT", "claude")
    e = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path), "STUB_LOG": str(log),
         "ARSNT_LOG": str(tmp_path / "arsnt.log"),
         "PPA_LOG": str(tmp_path / "ppa.log"), "ARSNT_PPA_WAIT": "0", "APT_LOG": str(tmp_path / "apt.log"),
         "ARSNT_OS_RELEASE": str(tmp_path / "os-release"), "ARSNT_APT_PREFIX": str(prefix.parent),
         "ARSNT_APT_SOURCES_DIR": str(sources_dir),
         "ARSNT_TTY": str(tmp_path / "no-terminal"), **env}               # never the terminal running the tests
    r = subprocess.run(["bash", str(GET_SH)], env=e, capture_output=True, text=True, timeout=60)
    return r, log.read_text() if log.exists() else ""


NOBLE = 'NAME="Ubuntu"\nVERSION="24.04.1 LTS (Noble Numbat)"\nID=ubuntu\nVERSION_ID="24.04"\nUBUNTU_CODENAME=noble\n'
RESOLUTE = 'NAME="Ubuntu"\nVERSION="26.04 (Resolute Raccoon)"\nID=ubuntu\nVERSION_ID="26.04"\nUBUNTU_CODENAME=resolute\n'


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
    """#239: as the Windows installer does, get.sh makes ~/ars-agents and says to open the AI tool there."""
    r, _ = run_get_sh(tmp_path, NOBLE)
    ws = tmp_path / "ars-agents"
    assert r.returncode == 0, r.stdout + r.stderr
    assert workspace_calls(tmp_path) == [f"workspace create {ws} --client claude"]
    assert f"Installed, with the agents' workspace: {ws}" in r.stdout
    assert f"cd {ws} && claude" in r.stdout
    assert "arsnt workspace create ~/ars-agents" not in r.stdout          # nothing left to do by hand


def test_the_ai_tools_are_asked_for_a_new_workspace(tmp_path):
    """#288: get.sh asks which AI tools at the terminal (/dev/tty: `curl | bash` reads the script on stdin)."""
    ws = tmp_path / "ars-agents"
    (tmp_path / "tty").write_text("2,3\n2\n")                  # reject mixed selection, then CLI only
    r, _ = run_get_sh(tmp_path, NOBLE, ARSNT_TTY=str(tmp_path / "tty"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Choose a workspace" in r.stderr and "choose 1 to 4" in r.stderr
    assert workspace_calls(tmp_path) == [f"workspace create {ws} --client none"]
    assert "arsnt --help" in r.stdout and "&& claude" not in r.stdout and "Copilot" not in r.stderr
    assert "--client codex   # or" not in r.stdout                   # chosen already: no hint


@pytest.mark.parametrize("answer, env, client", [("\n1\n", {}, " --client claude"), ("4\n", {"CLIENT": "claude"}, " --client claude"),
                                                 ("", {"CLIENT": "antigravity"}, " --client antigravity")])
def test_claude_code_only_or_client_given(tmp_path, answer, env, client):
    """Blank input retries. CLIENT answers ahead of time, without the question (claude: Claude Code only)."""
    (tmp_path / "tty").write_text(answer)
    r, _ = run_get_sh(tmp_path, NOBLE, ARSNT_TTY=str(tmp_path / "tty"), **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert ("Choose a workspace" in r.stderr) == (not env)
    assert workspace_calls(tmp_path) == [f"workspace create {tmp_path / 'ars-agents'}{client}"]


def test_an_existing_workspace_is_updated(tmp_path):
    ws = tmp_path / "studies" / "ws"
    ws.mkdir(parents=True)
    (ws / "arsnt.toml").write_text("")
    (tmp_path / "tty").write_text("2\n")
    r, _ = run_get_sh(tmp_path, NOBLE, WORKSPACE="~/studies/ws", ARSNT_TTY=str(tmp_path / "tty"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert workspace_calls(tmp_path) == [f"workspace update {ws}"]       # keeps its AI tools: no question (#288)
    assert "Choose a workspace" not in r.stderr


def test_no_workspace(tmp_path):
    r, _ = run_get_sh(tmp_path, NOBLE, NO_WORKSPACE="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert workspace_calls(tmp_path) == []
    assert "arsnt workspace create ~/ars-agents" in r.stdout               # the next step, by hand


def test_a_workspace_that_fails_fails_the_install(tmp_path):
    """A failed workspace doesn't look like success: get.sh exits 1, with the command to run again."""
    r, _ = run_get_sh(tmp_path, NOBLE, ARSNT_FAIL="1")
    assert r.returncode == 1
    assert f"the workspace wasn't created (see above). Again: arsnt workspace create {tmp_path / 'ars-agents'}" \
        in r.stdout


def ppa_calls(tmp_path) -> int:
    log = tmp_path / "ppa.log"
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_the_ppa_is_added_once_when_launchpad_answers(tmp_path):
    r, _ = run_get_sh(tmp_path, NOBLE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 1 and "warn" not in r.stdout


def test_the_ppa_is_tried_again_when_launchpad_does_not_answer(tmp_path):
    """#276: Launchpad's 504s pass; the install goes on once it answers."""
    r, _ = run_get_sh(tmp_path, NOBLE, PPA_FAILS="2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 3
    assert "warn the OPM PPA: Launchpad didn't answer (try 1 of 4)" in r.stdout
    assert "(try 2 of 4)" in r.stdout and "the OPM PPA (OPM Flow)" in r.stdout


def test_a_ppa_that_never_answers_fails_the_install_and_says_try_later(tmp_path):
    r, _ = run_get_sh(tmp_path, NOBLE, PPA_FAILS="9", ARSNT_PPA_TRIES="3")
    assert r.returncode == 1
    assert ppa_calls(tmp_path) == 3
    assert "HTTP Error 504" in r.stdout                                    # what add-apt-repository said, last
    assert "couldn't add the OPM PPA after 3 tries: Launchpad (launchpad.net)" in r.stdout
    assert "run this again later" in r.stdout and "arsnt 0.7.1" not in r.stdout


def test_no_ppa(tmp_path):
    r, _ = run_get_sh(tmp_path, NOBLE, NO_PPA="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 0


def test_reinstall_reuses_matching_enabled_deb822_opm_source(tmp_path):
    """#437: Ubuntu 26.04 (resolute) with an enabled matching OPM .sources entry and a disabled noble entry makes no
    add-apt-repository call and proceeds to apt update and arsnt installation."""
    src_dir = tmp_path / "sources.list.d"
    src_dir.mkdir()
    (src_dir / "opm-ubuntu-ppa-noble.sources").write_text(
        "Types: deb\nURIs: https://ppa.launchpadcontent.net/opm/ppa/ubuntu/\n"
        "Suites: noble\nComponents: main\nEnabled: no\n"
    )
    matching = src_dir / "opm-ubuntu-ppa-resolute.sources"
    matching.write_text(
        "Types: deb\nURIs: https://ppa.launchpadcontent.net/opm/ppa/ubuntu/\n"
        "Suites: resolute\nComponents: main\n"
    )
    r, _ = run_get_sh(tmp_path, RESOLUTE, PPA_FAILS="9")
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 0
    assert f"the OPM PPA (OPM Flow): already enabled ({matching})" in r.stdout
    apt_lines = (tmp_path / "apt.log").read_text().splitlines()
    assert apt_lines.count("update -q") == 2
    assert installed(tmp_path) == ["arsnt"]


@pytest.mark.parametrize("line", [
    "deb https://ppa.launchpadcontent.net/opm/ppa/ubuntu/ noble main\n",
    "deb [signed-by=/etc/apt/keyrings/opm.gpg] http://ppa.launchpad.net/opm/ppa/ubuntu noble main\n",
], ids=["deb-https-launchpadcontent", "deb-options-launchpad"])
def test_reinstall_reuses_matching_enabled_legacy_list_opm_source(tmp_path, line):
    src_dir = tmp_path / "sources.list.d"
    src_dir.mkdir()
    matching = src_dir / "opm-ubuntu-ppa-noble.list"
    matching.write_text(f"# OPM PPA\n{line}")
    r, _ = run_get_sh(tmp_path, NOBLE, PPA_FAILS="9")
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 0
    assert f"already enabled ({matching})" in r.stdout
    assert installed(tmp_path) == ["arsnt"]


@pytest.mark.parametrize("filename, content", [
    ("disabled.sources",
     "Types: deb\nURIs: https://ppa.launchpadcontent.net/opm/ppa/ubuntu/\nSuites: resolute\nEnabled: no\n"),
    ("wrong-suite.sources",
     "Types: deb\nURIs: https://ppa.launchpadcontent.net/opm/ppa/ubuntu/\nSuites: noble\n"),
    ("deb-src-only.sources",
     "Types: deb-src\nURIs: https://ppa.launchpadcontent.net/opm/ppa/ubuntu/\nSuites: resolute\n"),
    ("other-ppa.sources",
     "Types: deb\nURIs: https://ppa.launchpadcontent.net/other/ppa/ubuntu/\nSuites: resolute\n"),
    ("commented.list",
     "# deb https://ppa.launchpadcontent.net/opm/ppa/ubuntu/ resolute main\n"),
    ("wrong-suite.list",
     "deb https://ppa.launchpadcontent.net/opm/ppa/ubuntu/ noble main\n"),
    ("deb-src-only.list",
     "deb-src https://ppa.launchpadcontent.net/opm/ppa/ubuntu/ resolute main\n"),
], ids=["disabled-sources", "wrong-suite-sources", "deb-src-sources", "other-ppa-sources",
        "commented-list", "wrong-suite-list", "deb-src-list"])
def test_disabled_wrong_suite_or_non_matching_source_still_calls_add_ppa(tmp_path, filename, content):
    src_dir = tmp_path / "sources.list.d"
    src_dir.mkdir()
    (src_dir / filename).write_text(content)
    r, _ = run_get_sh(tmp_path, RESOLUTE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 1
    assert "already enabled" not in r.stdout


def test_installed_flow_binary_alone_does_not_skip_add_ppa(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    flow = bin_ / "flow"
    flow.write_text("#!/bin/bash\necho 'OPM Flow'\n")
    flow.chmod(0o755)
    r, _ = run_get_sh(tmp_path, RESOLUTE)
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 1
    assert "already enabled" not in r.stdout


def test_permanent_ppa_failure_reports_underlying_error_without_blaming_launchpad(tmp_path):
    """#437: non-transient add-apt-repository failures fail immediately with actionable diagnostics."""
    err_msg = "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 1234"
    r, _ = run_get_sh(tmp_path, NOBLE, PPA_FAILS="9", PPA_RC="100", PPA_ERR=err_msg)
    assert r.returncode == 1
    assert ppa_calls(tmp_path) == 1
    assert err_msg in r.stdout
    assert "add-apt-repository exited 100" in r.stdout
    assert "NO_PPA=1" in r.stdout
    assert "Launchpad didn't answer" not in r.stdout
    assert "Launchpad (launchpad.net)" not in r.stdout
    assert "arsnt 0.7.1" not in r.stdout


def test_transient_dns_failure_retries_and_recovers(tmp_path):
    r, _ = run_get_sh(tmp_path, NOBLE, PPA_FAILS="1", PPA_ERR="Temporary failure in name resolution")
    assert r.returncode == 0, r.stdout + r.stderr
    assert ppa_calls(tmp_path) == 2
    assert "warn the OPM PPA: Launchpad didn't answer (try 1 of 4)" in r.stdout
    assert "the OPM PPA (OPM Flow)" in r.stdout


# ---------------------------------------------------------------- ARSNT Studio from the same repository (#402)
def installed(tmp_path) -> list[str]:
    lines = (tmp_path / "apt.log").read_text().splitlines()
    return [x.split()[2] for x in lines if x.startswith("install -yq ") and "curl" not in x]


@pytest.mark.parametrize("env, tty, studio, asked", [
    ({}, None, False, False),                                        # no terminal: ARSNT only, nothing asked
    ({"WITH_STUDIO": "1"}, "n\n", True, False),                     # asked for ahead of time: no question
    ({"WITH_STUDIO": "0"}, "y\n", False, False),
    ({"CLIENT": "claude"}, "y\n", True, True),                      # yes at the terminal
    ({"CLIENT": "claude"}, "\n", False, True),                      # Enter: no
], ids=["no-terminal", "with-studio", "without-studio", "answer-yes", "answer-enter"])
def test_studio_is_installed_when_asked_for(tmp_path, env, tty, studio, asked):
    if tty is not None:
        (tmp_path / "tty").write_text(tty)
        env = {"CLIENT": "claude", **env, "ARSNT_TTY": str(tmp_path / "tty")}
    r, _ = run_get_sh(tmp_path, NOBLE, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert installed(tmp_path) == (["arsnt", "arsnt-studio"] if studio else ["arsnt"])
    assert ("Install ARSNT Studio too" in r.stderr) == asked
    assert ("ok\x1b[0m   ARSNT Studio (arsnt-studio, from" in r.stdout) == studio


def test_studio_comes_from_its_own_source_and_a_failure_leaves_arsnt(tmp_path):
    """Studio is optional, like OPM Flow (#402): its own apt source, after ARSNT; if it fails, get.sh warns and
    finishes, ARSNT installed and the workspace made."""
    r, _ = run_get_sh(tmp_path, NOBLE, WITH_STUDIO="1", APT_FAIL="arsnt-studio")
    assert r.returncode == 0, r.stdout + r.stderr
    assert installed(tmp_path) == ["arsnt", "arsnt-studio"]
    assert "warn ARSNT Studio did not install (see above); ARSNT is installed" in r.stdout
    assert workspace_calls(tmp_path) == [f"workspace create {tmp_path / 'ars-agents'} --client claude"]
    (tmp_path / "again").mkdir()
    r, _ = run_get_sh(tmp_path / "again", NOBLE, WITH_STUDIO="1")
    assert "ARSNT Studio (arsnt-studio, from https://github.com/agugun/arsnt-studio/releases/latest/download/)" \
        in r.stdout


@pytest.mark.parametrize("with_studio", ["0", "1"])
def test_a_given_with_studio_never_waits_at_a_terminal(tmp_path, with_studio):
    """install-arsnt.ps1 runs get.sh in WSL, where /dev/tty is there but nobody answers: it always sets WITH_STUDIO
    (and NO_WORKSPACE), and then get.sh asks nothing (#402). A terminal that would answer, unread, proves it."""
    (tmp_path / "tty").write_text("y\n")
    r, _ = run_get_sh(tmp_path, NOBLE, WITH_STUDIO=with_studio, NO_WORKSPACE="1", ARSNT_TTY=str(tmp_path / "tty"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stderr.strip() == "" and "?" not in r.stderr                   # no question at all
    assert installed(tmp_path) == (["arsnt", "arsnt-studio"] if with_studio == "1" else ["arsnt"])


def test_install_arsnt_ps1_always_decides_studio():
    ps1 = (Path(__file__).resolve().parents[1] / "tools" / "windows" / "install-arsnt.ps1").read_text()
    assert "if ($Studio) { $envs += 'export WITH_STUDIO=1' } else { $envs += 'export WITH_STUDIO=0' }" in ps1


@pytest.mark.parametrize("choice", ["", "\n\n\n", "2,3\n", "copilot\n"])
def test_no_implicit_client(tmp_path, choice):
    tty = tmp_path / "tty"
    tty.write_text(choice)
    r, _ = run_get_sh(tmp_path, NOBLE, ARSNT_TTY=str(tty))
    assert r.returncode != 0 and not workspace_calls(tmp_path)
    assert "CLIENT=" in r.stdout
