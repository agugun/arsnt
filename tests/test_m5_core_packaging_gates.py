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


def test_m5_core_cli_contract_subprocess_schema_27_and_26_readonly(tmp_path):
    # 1. Fresh schema-27 workspace -> exit 0, valid strict JSON, unchanged SHA-256
    ws27 = tmp_path / "ws27"
    db27 = ws27 / "data" / "opm.db"
    store27 = ws27 / "files"
    store27.mkdir(parents=True)
    cfg27 = ws27 / "arsnt.toml"
    cfg27.write_text(f'[paths]\ndatabase = "{db27}"\nfile_store = "{store27}"\n', encoding="utf-8")

    db.init_db(db27)
    sha27_before = hashlib.sha256(db27.read_bytes()).hexdigest()

    proc27 = _run_cli(cfg27, "contract", "--json")
    assert proc27.returncode == 0, proc27.stderr
    payload27 = json.loads(proc27.stdout)
    json.dumps(payload27, allow_nan=False)
    assert payload27["contract"] == 1
    assert payload27["schema"] == 27
    assert payload27["workspace"]["state"] == "current"
    assert payload27["workspace"]["schema"] == 27
    assert hashlib.sha256(db27.read_bytes()).hexdigest() == sha27_before

    # 2. Un-upgraded schema-26 workspace -> exit 2, state='upgrade', unchanged SHA-256
    ws26 = tmp_path / "ws26"
    db26 = ws26 / "data" / "opm.db"
    db26.parent.mkdir(parents=True)
    store26 = ws26 / "files"
    store26.mkdir(parents=True)
    cfg26 = ws26 / "arsnt.toml"
    cfg26.write_text(f'[paths]\ndatabase = "{db26}"\nfile_store = "{store26}"\n', encoding="utf-8")

    con = db.connect(db26, upgrade=False, create=True)
    try:
        con.executescript(db.schema_sql())
        for name, sql in db.MIGRATIONS[:-1]:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone():
                for stmt in db._statements(sql):
                    con.execute(stmt)
        con.execute("PRAGMA user_version = 26")
        con.execute("INSERT OR REPLACE INTO arsnt_meta(key, value) VALUES ('schema_by', '1.2.0')")
        con.commit()
    finally:
        con.close()

    sha26_before = hashlib.sha256(db26.read_bytes()).hexdigest()
    proc26 = _run_cli(cfg26, "contract", "--json")
    assert proc26.returncode == 2, proc26.stderr
    payload26 = json.loads(proc26.stdout)
    assert payload26["contract"] == 1
    assert payload26["schema"] == 27
    assert payload26["workspace"]["state"] == "upgrade"
    assert payload26["workspace"]["schema"] == 26
    assert hashlib.sha256(db26.read_bytes()).hexdigest() == sha26_before
