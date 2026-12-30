"""Core-side M5.14 packaging, license/dependency hygiene, and live CLI contract subprocess gates (#592 / #445).

Runs with pure Python stdlib (no optional numpy/pandas/opm required).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import arsnt
from arsnt.core import db

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_cli(config_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from arsnt.cli import main; main(sys.argv[1:])",
            "--config",
            str(config_path),
            *args,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_m5_core_packaging_metadata_scripts_and_package_data():
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]

    assert project["name"] == "arsnt"
    assert project["license"] == "GPL-3.0-or-later"
    assert project["requires-python"] == ">=3.11"
    assert project["dynamic"] == ["version"]
    assert isinstance(arsnt.__version__, str) and arsnt.__version__.count(".") >= 2

    scripts = project["scripts"]
    assert scripts["arsnt"] == "arsnt.cli:main"
    for key in ("arsnt-data", "arsnt-pvt", "arsnt-sim", "arsnt-hm"):
        assert key in scripts

    # No commercial, cloud-subscription, or AI-account SDKs in Core runtime dependencies
    deps = [d.lower() for d in project["dependencies"]]
    forbidden = ("openai", "anthropic", "boto3", "google-cloud", "azure-", "petrel", "eclipse")
    for token in forbidden:
        assert not any(token in d for d in deps), f"Unexpected commercial/cloud/AI dependency matching {token!r}"

    assert (REPO_ROOT / "LICENSE").is_file()
    assert (REPO_ROOT / "README.md").is_file()

    # Every declared package-data glob resolves to at least one existing file under arsnt/
    pkg_dir = REPO_ROOT / "arsnt"
    for pattern in pyproject["tool"]["setuptools"]["package-data"]["arsnt"]:
        matches = list(pkg_dir.glob(pattern))
        assert matches, f"Declared package-data pattern {pattern!r} matched no files under arsnt/"


@pytest.mark.parametrize("old_schema", [26, 27])
def test_m5_core_cli_contract_subprocess_current_and_historical_readonly(tmp_path, old_schema):
    # 1. Fresh current-schema workspace -> exit 0, valid strict JSON, unchanged SHA-256
    ws_current = tmp_path / "ws_current"
    db_current = ws_current / "data" / "opm.db"
    store_current = ws_current / "files"
    store_current.mkdir(parents=True)
    cfg_current = ws_current / "arsnt.toml"
    cfg_current.write_text(f'[paths]\ndatabase = "{db_current}"\nfile_store = "{store_current}"\n', encoding="utf-8")

    db.init_db(db_current)
    sha_current_before = hashlib.sha256(db_current.read_bytes()).hexdigest()

    proc_current = _run_cli(cfg_current, "contract", "--json")
    assert proc_current.returncode == 0, proc_current.stderr
    payload_current = json.loads(proc_current.stdout)
    json.dumps(payload_current, allow_nan=False)
    assert payload_current["contract"] == 1
    assert payload_current["schema"] == db.schema_version()
    assert payload_current["workspace"]["state"] == "current"
    assert payload_current["workspace"]["schema"] == db.schema_version()
    assert hashlib.sha256(db_current.read_bytes()).hexdigest() == sha_current_before

    # 2. Un-upgraded historical-schema workspace -> exit 2, state='upgrade', unchanged SHA-256
    ws_old = tmp_path / "ws_old"
    db_old = ws_old / "data" / "opm.db"
    db_old.parent.mkdir(parents=True)
    store_old = ws_old / "files"
    store_old.mkdir(parents=True)
    cfg_old = ws_old / "arsnt.toml"
    cfg_old.write_text(f'[paths]\ndatabase = "{db_old}"\nfile_store = "{store_old}"\n', encoding="utf-8")

    con = db.connect(db_old, upgrade=False, create=True)
    try:
        con.executescript(db.schema_sql())
        for name, sql in db.MIGRATIONS[:old_schema]:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone():
                for stmt in db._statements(sql):
                    con.execute(stmt)
        con.execute(f"PRAGMA user_version = {old_schema}")
        con.execute("INSERT OR REPLACE INTO arsnt_meta(key, value) VALUES ('schema_by', '1.2.0')")
        con.commit()
    finally:
        con.close()

    sha_old_before = hashlib.sha256(db_old.read_bytes()).hexdigest()
    proc_old = _run_cli(cfg_old, "contract", "--json")
    assert proc_old.returncode == 2, proc_old.stderr
    payload_old = json.loads(proc_old.stdout)
    assert payload_old["contract"] == 1
    assert payload_old["schema"] == db.schema_version()
    assert payload_old["workspace"]["state"] == "upgrade"
    assert payload_old["workspace"]["schema"] == old_schema
    assert payload_old["workspace"]["pending"] == [name for name, _ in db.MIGRATIONS[old_schema:]]
    assert hashlib.sha256(db_old.read_bytes()).hexdigest() == sha_old_before
