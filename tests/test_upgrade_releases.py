"""Upgrades never lose a study (#157): a workspace made by each earlier release, with a whole study in it (the
end-to-end study: data, the four models with a rejection and a rebuild, approvals, the deck and its initial state,
the run, the history match and its confirmation), upgraded to this release.

Every study, model version, approval, deck, run, request and file reads back as it was, each file still matches its
sha256, and `arsnt data verify` and `arsnt study status` pass.

The workspaces (one .tar.gz per release, tools/upgrade_fixture.sh) are kept as assets of the GitHub release
`upgrade-fixtures`, not in the repository: each holds its QC reports (about 16 MB). The database stores absolute
paths, so each is restored where it was made (the `root` in its manifest).

    gh release download upgrade-fixtures -D /tmp/fixtures
    ARSNT_UPGRADE_FIXTURES=/tmp/fixtures pytest -m upgrade -n 0

Without ARSNT_UPGRADE_FIXTURES the tests are skipped; the release workflow refuses a release whose upgrade fails.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from hashlib import sha256
from pathlib import Path

import pytest

from arsnt import __version__
from arsnt.core import db

pytestmark = pytest.mark.upgrade

FIXTURES = os.environ.get("ARSNT_UPGRADE_FIXTURES")
ARCHIVES = sorted(Path(FIXTURES).glob("arsnt-upgrade-*.tar.gz")) if FIXTURES else []

# what must read back unchanged: every row, every column it had
KEPT = ("studies", "study_tasks", "study_requests", "data_files", "files", "approvals", "decks", "runs",
        "init_reviews", "review_feedback", *(f"{k}_models" for k in ("fluid", "geo", "res", "well")),
        *(f"{k}_model_versions" for k in ("fluid", "geo", "res", "well")))


def _version(s: str) -> tuple:
    return tuple(int(x) for x in s.split("."))


def _rows(con, table) -> dict:
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        return {}
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    return {"cols": cols, "rows": [tuple(r) for r in con.execute(f"SELECT {', '.join(cols)} FROM {table} ORDER BY rowid")]}


def _hashes(root: Path) -> dict:
    """Every file in the workspace but the database, by its sha256."""
    return {str(p): sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*"))
            if p.is_file() and not p.is_symlink() and not p.name.startswith("opm.db")}


def test_fixtures_present():
    if not FIXTURES:
        pytest.skip("ARSNT_UPGRADE_FIXTURES not set (gh release download upgrade-fixtures)")
    assert ARCHIVES, f"no arsnt-upgrade-*.tar.gz in {FIXTURES}"
    made = {_version(json.loads(tarfile.open(a).extractfile("manifest.json").read())["arsnt"]) for a in ARCHIVES}
    assert _version("0.6.0") in made, "the oldest kept release, 0.6.0, is missing"


@pytest.mark.parametrize("archive", ARCHIVES, ids=lambda a: a.name.removeprefix("arsnt-upgrade-").removesuffix(".tar.gz"))
def test_upgrade_keeps_every_study(archive, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))         # the backup before the upgrade goes here
    with tarfile.open(archive) as tar:
        manifest = json.loads(tar.extractfile("manifest.json").read())
        # on main the version stays at the last release until the next is prepared: its own fixture is upgraded too
        assert _version(manifest["arsnt"]) <= _version(__version__), "a fixture from a later release"
        root = Path(manifest["root"])
        shutil.rmtree(root, ignore_errors=True)
        root.parent.mkdir(parents=True, exist_ok=True)
        tar.extractall(root.parent, filter="tar")   # our own asset; history-match cases link to absolute paths in it
    try:
        path = root / "opm.db"
        old = sqlite3.connect(path)
        before = {t: _rows(old, t) for t in KEPT}
        old_version = old.execute("PRAGMA user_version").fetchone()[0]
        old.close()
        files_before = _hashes(root)
        assert before["studies"]["rows"] and before["runs"]["rows"] and before["approvals"]["rows"]

        con = db.connect(path)                                             # the upgrade
        assert not db.pending(con)
        assert con.execute("PRAGMA user_version").fetchone()[0] == db.schema_version()
        for t, b in before.items():
            if not b:
                continue
            now = {tuple(r[:len(b["cols"])]) for r in con.execute(f"SELECT {', '.join(b['cols'])} FROM {t}")}
            lost = [r for r in b["rows"] if r not in now]          # rows a migration adds (a new task) are fine
            assert not lost, f"{t}: {len(lost)} rows changed or lost by the upgrade from {manifest['arsnt']}: {lost[:3]}"
        assert _hashes(root) == files_before, "the upgrade changed files in the workspace"
        missing, changed = [], []
        newest = "SELECT path, sha256 FROM files WHERE id IN (SELECT MAX(id) FROM files GROUP BY path)"
        for r in con.execute(newest):
            p = Path(r["path"])
            if not p.is_file():
                if not p.exists():
                    missing.append(str(p))
                continue
            if sha256(p.read_bytes()).hexdigest() != r["sha256"]:
                changed.append(str(p))
        con.close()
        assert not missing and not changed, (missing[:5], changed[:5])

        cfg = tmp_path / "arsnt.toml"
        cfg.write_text(f'[paths]\ndatabase = "{path}"\nfile_store = "{root / "files"}"\n')
        for study in manifest["studies"]:
            for cmd in (["data", "verify", study], ["study", "status", study, "--json"]):
                r = subprocess.run([sys.executable, "-m", "arsnt.cli", "--config", str(cfg), *cmd],
                                   capture_output=True, text=True)
                assert r.returncode == 0, (cmd, r.stdout[-2000:], r.stderr[-2000:])
        backups = list((tmp_path / "share" / "arsnt" / "backups").glob("*-before-*.tar.gz"))
        # backed up first; a fixture of the current release's schema has nothing to upgrade, so no backup (#290)
        assert bool(backups) == (old_version < db.schema_version()), (old_version, db.schema_version(), backups)
    finally:
        shutil.rmtree(root, ignore_errors=True)
