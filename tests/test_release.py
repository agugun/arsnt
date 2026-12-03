"""Release channels: which release a clone is on (arsnt/release.py) and the release script's CHANGELOG checks."""
import subprocess
from pathlib import Path

import pytest

from arsnt import __version__
from arsnt.release import describe, install_info, latest_release

REPO = Path(__file__).resolve().parent.parent


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


@pytest.fixture
def clone(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "f").write_text("1")
    git(tmp_path, "add", "f")
    git(tmp_path, "commit", "-qm", "one")
    return tmp_path


def test_latest_release_skips_prereleases_and_sorts_by_number():
    assert latest_release(["v0.9.0", "v0.10.0", "v1.0.0-rc1", "main", "v0.2.1"]) == "v0.10.0"
    assert latest_release(["foo"]) is None


def test_main_without_a_release(clone):
    i = install_info(clone)
    assert (i["channel"], i["tag"]) == ("main", None)
    assert "main, no release before it" in describe(i)


def test_release_checkout_then_main_ahead(clone):
    git(clone, "tag", "-a", "v0.3.0", "-m", "r")
    git(clone, "checkout", "-q", "refs/tags/v0.3.0")
    i = install_info(clone)
    assert (i["channel"], i["tag"], i["ahead"]) == ("release", "v0.3.0", 0)
    assert describe(i) == f"arsnt {__version__} (release v0.3.0)"

    git(clone, "checkout", "-q", "main")
    (clone / "f").write_text("2")
    git(clone, "commit", "-qam", "two")
    i = install_info(clone)
    assert (i["channel"], i["ahead"]) == ("main", 1)
    assert "main, 1 commit after v0.3.0" in describe(i)
    (clone / "f").write_text("3")
    assert describe(install_info(clone)).endswith(", local changes)")


def test_other_branch_is_dev_and_no_git_is_package(clone, tmp_path_factory):
    git(clone, "checkout", "-qb", "feat")
    assert install_info(clone)["channel"] == "dev"
    assert install_info(tmp_path_factory.mktemp("nogit"))["channel"] == "package"


def test_release_script_reads_and_checks_the_changelog(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "arsnt").mkdir()
    (tmp_path / "tools" / "release.sh").write_bytes((REPO / "tools" / "release.sh").read_bytes())
    (tmp_path / "arsnt" / "__init__.py").write_text('__version__ = "1.2.0"\n')
    log = tmp_path / "CHANGELOG.md"
    run = lambda *a: subprocess.run(["bash", str(tmp_path / "tools" / "release.sh"), *a],
                                    capture_output=True, text=True)

    log.write_text("# Changelog\n\n## 1.2.0 (unreleased)\n\n- new\n\n## 1.1.0\n\n- old\n")
    r = run("check", "1.2.0")
    assert r.returncode == 1 and "unreleased" in r.stderr
    assert run("notes", "1.1.0").stdout.strip() == "- old"
    assert run("notes", "1.2.0").stdout.strip() == "- new"

    log.write_text("# Changelog\n\n## 1.2.0 (2026-12-02)\n\n- new\n\n## 1.1.0\n\n- old\n")
    assert run("check", "1.2.0").returncode == 0
    assert run("check", "1.3.0").returncode == 1        # the package says 1.2.0
    assert run("notes", "9.9.9").returncode == 1


def test_prepare_dates_the_unreleased_section_and_tag_waits_for_it(tmp_path):
    """The convention: pull requests write under `## Unreleased`; prepare turns it into the release's section."""
    for d in ("tools", "arsnt"):
        (tmp_path / d).mkdir()
    (tmp_path / "tools" / "release.sh").write_bytes((REPO / "tools" / "release.sh").read_bytes())
    (tmp_path / "arsnt" / "__init__.py").write_text('__version__ = "0.4.0"\n')
    (tmp_path / "README.md").write_text("Version 0.4.0: see the CHANGELOG.\n")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n- new\n\n## 0.4.0 (2026-12-02)\n\n- old\n")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "tag", "-a", "v0.4.0", "-m", "r")
    git(tmp_path, "remote", "add", "origin", str(tmp_path))
    run = lambda *a: subprocess.run(["bash", str(tmp_path / "tools" / "release.sh"), *a], capture_output=True,
                                    text=True, cwd=tmp_path)

    r = run("tag")                                     # before the release PR: says what's missing
    assert r.returncode == 1 and "merge the release pull request first" in r.stderr

    git(tmp_path, "switch", "-qc", "release/0.5.0")
    r = run("prepare", "0.5.0")
    assert r.returncode == 0, r.stderr
    log = (tmp_path / "CHANGELOG.md").read_text()
    assert "## Unreleased" not in log and "## 0.5.0 (" in log and "## 0.4.0 (2026-12-02)" in log
    assert (tmp_path / "arsnt" / "__init__.py").read_text() == '__version__ = "0.5.0"\n'
    assert (tmp_path / "README.md").read_text().startswith("Version 0.5.0:")
    assert run("notes", "0.5.0").stdout.strip() == "- new"


def test_milestone_check_refuses_open_issues(tmp_path):
    """A milestone is the release's plan: prepare and tag refuse while it has open issues (gh is faked here)."""
    (tmp_path / "tools").mkdir()
    (tmp_path / "bin").mkdir()
    (tmp_path / "tools" / "release.sh").write_bytes((REPO / "tools" / "release.sh").read_bytes())
    gh = tmp_path / "bin" / "gh"
    gh.write_text("""#!/usr/bin/env bash
case "$*" in
  *"milestones?state=all"*) [ -n "$FAKE_MILESTONE" ] && echo 7 ;;
  *"milestones?state=open"*) echo "$FAKE_OPEN_MILESTONES" ;;
  *"issue list"*"--state open"*) [ -n "$FAKE_OPEN" ] && echo "$FAKE_OPEN" ;;
  *"issue list"*"--state closed"*) echo 2 ;;
esac
exit 0
""")
    gh.chmod(0o755)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "remote", "add", "origin", "https://github.com/o/r.git")
    import os

    def run(**env):
        e = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", 
             "FAKE_MILESTONE": "", "FAKE_OPEN": "", "FAKE_OPEN_MILESTONES": "", **env}
        return subprocess.run(["bash", str(tmp_path / "tools" / "release.sh"), "milestone-check", "0.5.0"],
                              capture_output=True, text=True, env=e, cwd=tmp_path)

    r = run(FAKE_OPEN_MILESTONES="0.6.0")
    assert r.returncode == 0 and "no milestone 0.5.0" in r.stdout and "0.6.0" in r.stdout
    r = run(FAKE_MILESTONE="1")
    assert r.returncode == 0 and "2 issues, all closed" in r.stdout
    r = run(FAKE_MILESTONE="1", FAKE_OPEN="  #57 the grid")
    assert r.returncode == 1 and "#57 the grid" in r.stderr and "open issues" in r.stderr
