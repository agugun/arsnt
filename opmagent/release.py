"""Which release of opmagent is installed, and from which channel.

Two channels:
  release  a clone checked out at a release tag (vX.Y.Z), the default install (`tools/get.sh`)
  main     a clone on the main branch: early adoption, the latest development (`CHANNEL=main`)

A clone anywhere else (another branch, a tag that isn't a release, local changes) is "dev"; an installed wheel with
no git clone behind it is "package". `tools/upgrade.sh` moves a clone to the newest release of its channel.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import __version__

REPO_URL = "https://github.com/agugun/arsnt"
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")      # release tags; anything else (v1.0.0-rc1, ...) isn't one


def repo_root() -> Path | None:
    """The git clone this package runs from (an editable install), or None."""
    root = Path(__file__).resolve().parent.parent
    return root if (root / ".git").exists() else None


def _git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def release_key(tag: str) -> tuple[int, int, int] | None:
    m = TAG_RE.match(tag)
    return tuple(int(g) for g in m.groups()) if m else None


def latest_release(tags) -> str | None:
    """The newest release tag of `tags` (vX.Y.Z only), or None."""
    rel = [t for t in tags if release_key(t)]
    return max(rel, key=release_key) if rel else None


def install_info(root: Path | None = None) -> dict:
    """{version, channel, tag, commit, ahead, dirty}: what is installed. `tag` is the newest release tag at or
    before the checkout, `ahead` the commits after it."""
    info = {"version": __version__, "channel": "package", "tag": None, "commit": None, "ahead": None, "dirty": False}
    root = root or repo_root()
    if root is None:
        return info
    commit = _git(root, "rev-parse", "--short", "HEAD")
    if commit is None:
        return info
    info["commit"] = commit
    info["dirty"] = bool(_git(root, "status", "--porcelain", "--untracked-files=no"))
    desc = _git(root, "describe", "--tags", "--match", "v[0-9]*.[0-9]*.[0-9]*", "--long")
    if desc:
        m = re.match(r"^(.*)-(\d+)-g[0-9a-f]+$", desc)
        if m and release_key(m.group(1)):
            info["tag"], info["ahead"] = m.group(1), int(m.group(2))
    branch = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    if branch == "main":
        info["channel"] = "main"
    elif branch is None and info["tag"] and info["ahead"] == 0:
        info["channel"] = "release"
    else:
        info["channel"] = "dev"
    return info


def describe(info: dict | None = None) -> str:
    """One line for `opmagent --version`: `opmagent 0.3.0 (release v0.3.0)`, `opmagent 0.4.0 (main, 3 commits
    after v0.3.0, abc1234)`."""
    i = info or install_info()
    if i["channel"] == "package":
        return f"opmagent {i['version']}"
    if i["channel"] == "release":
        where = f"release {i['tag']}"
    else:
        where = i["channel"] if i["channel"] == "main" else "development checkout"
        if i["tag"]:
            where += f", {i['ahead']} commit{'s' if i['ahead'] != 1 else ''} after {i['tag']}"
        else:
            where += ", no release before it"
        where += f", {i['commit']}"
    if i["dirty"]:
        where += ", local changes"
    return f"opmagent {i['version']} ({where})"
