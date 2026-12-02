"""Release channels: which release a clone is on (opmagent/release.py) and the release script's CHANGELOG checks."""
import subprocess
from pathlib import Path

import pytest

from opmagent import __version__
from opmagent.release import describe, install_info, latest_release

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
    assert describe(i) == f"opmagent {__version__} (release v0.3.0)"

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
    (tmp_path / "opmagent").mkdir()
    (tmp_path / "tools" / "release.sh").write_bytes((REPO / "tools" / "release.sh").read_bytes())
    (tmp_path / "opmagent" / "__init__.py").write_text('__version__ = "1.2.0"\n')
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
