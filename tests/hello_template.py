"""The hello workspace built once per test run, and a copy of it for each test that needs it (#79).

Building the hello models and deck (four models with their QC notebooks, the deck and its initialisation view in
Flow) takes 10-15 s. Many tests start from that state, so the run builds it once, in a folder every pytest-xdist
worker shares (the first worker to need it builds it under a file lock), and each test gets its own copy: the
database (an SQLite backup) and the file store, with the template's folder replaced by the test's in every path
the copy holds, and the sha256 of each registered file that changed recorded again. A test never touches the
template, and nothing a test does reaches another test.
"""
from __future__ import annotations

from pathlib import Path

from tests import template as T


def _build_models(folder: Path) -> dict:
    from arsnt.core import db
    from arsnt.core.config import Config
    from tests.hello_run import hello, latest_demo
    from arsnt.servers.data_server import DataService
    cfg = Config(database=folder / "opm.db", file_store=folder / "files")
    db.init_db(cfg.database)
    for sub in ("inbox", "qc"):
        (cfg.file_store / sub).mkdir(parents=True, exist_ok=True)
    hello(cfg, log=lambda *_: None)
    rv = DataService("reviewer", cfg)
    for kind, m in latest_demo(rv.con).items():
        rid = rv.get_qc_report(kind=kind, version_id=m["version_id"])["qc_report"]["id"]
        assert rv.approve(kind=kind, version_id=m["version_id"], qc_report_file_id=rid)["ok"]
    rv.con.close()
    return hello(cfg, log=lambda *_: None)["deck"]


def template() -> tuple[Path, dict]:
    return T.template("hello", _build_models)


def clone(cfg) -> dict:
    """The four hello models approved, the HELLO deck built and its initial state waiting for acceptance."""
    return T.clone(cfg, "hello", _build_models)
