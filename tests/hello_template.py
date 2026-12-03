"""The hello workspace built once per test run, and a copy of it for each test that needs it (#79).

Building the hello models and deck (four models with their QC notebooks, the deck and its initialisation view in
Flow) takes 10-15 s. Many tests start from that state, so the run builds it once, in a folder every pytest-xdist
worker shares (the first worker to need it builds it under a file lock), and each test gets its own copy: the
database (an SQLite backup) and the file store, with the template's folder replaced by the test's in every path
the copy holds, and the sha256 of each registered file that changed recorded again. A test never touches the
template, and nothing a test does reaches another test.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

_ROOT: Path | None = None          # set once per session by conftest (shared by every xdist worker)
REAL_QC = False                    # --real-qc (conftest): the template's QC notebooks run for real, else stand-ins
TEXT = {".json", ".ipynb", ".log", ".PRT", ".DBG", ".DATA", ".INC", ".txt", ".csv", ".html", ".py", ".md"}


def set_root(root: Path) -> None:
    global _ROOT
    _ROOT = Path(root)


def _build(folder: Path) -> dict:
    """The template is shared by every test and worker, so its QC reports don't depend on which test asked first:
    stand-ins, or real notebooks with --real-qc (tests/qc_stand_in.py)."""
    from arsnt.notebooks import runner
    from tests.qc_stand_in import stand_in_run_qc
    real = runner.__dict__.get("_real_run_qc") or runner.run_qc
    runner._real_run_qc = real
    before, runner.run_qc = runner.run_qc, (real if REAL_QC else stand_in_run_qc)
    try:
        return _build_models(folder)
    finally:
        runner.run_qc = before


def _build_models(folder: Path) -> dict:
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.hello.run import hello, latest_demo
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
    """The template folder (opm.db, files/) and the deck build's result; built on first use."""
    assert _ROOT is not None, "conftest sets the template root"
    folder, done = _ROOT / "hello-template", _ROOT / "hello-template.json"
    with open(_ROOT / "hello-template.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not done.exists():
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            deck = _build(folder)
            done.write_text(json.dumps(deck, default=str))
    return folder, json.loads(done.read_text())


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def clone(cfg) -> dict:
    """Copy the template into cfg's database and file store (cfg from the `cfg` fixture: <tmp>/opm.db, <tmp>/files).
    Returns the deck build's result as it reads for this copy: the four hello models approved, the HELLO deck built
    and its initial state waiting for acceptance."""
    src, deck = template()
    old, new = str(src), str(Path(cfg.database).parent)
    assert Path(cfg.file_store) == Path(new) / "files", "clone needs the cfg fixture's layout"
    shutil.copytree(src / "files", cfg.file_store, dirs_exist_ok=True)
    changed = {}                                      # old sha256 -> new, for files whose text held the old folder
    for p in Path(cfg.file_store).rglob("*"):
        if p.is_file() and p.suffix in TEXT:
            b = p.read_bytes()
            if old.encode() in b:
                before = hashlib.sha256(b).hexdigest()
                p.write_bytes(b.replace(old.encode(), new.encode()))
                changed[before] = _sha(p)
    left = [p for p in Path(cfg.file_store).rglob("*") if p.is_file() and old.encode() in p.read_bytes()]
    assert not left, f"files that still point at the template (add their suffix to TEXT): {left}"
    with sqlite3.connect(src / "opm.db") as s, sqlite3.connect(cfg.database) as d:
        s.backup(d)
    con = sqlite3.connect(cfg.database)
    try:
        con.execute("PRAGMA foreign_keys = OFF")
        triggers = con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
        for name, _ in triggers:                      # append-only guards: this is a copy being placed, not an edit
            con.execute(f'DROP TRIGGER "{name}"')
        pairs = [(old, new), *changed.items()]
        for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            for col in [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]:
                for a, b in pairs:
                    con.execute(f'UPDATE "{table}" SET "{col}" = replace("{col}", ?, ?) '
                                f'WHERE typeof("{col}") = \'text\' AND instr("{col}", ?) > 0', (a, b, a))
        for _, sql in triggers:
            con.execute(sql)
        con.commit()
    finally:
        con.close()
    text = json.dumps(deck)
    for a, b in [(old, new), *changed.items()]:
        text = text.replace(a, b)
    return json.loads(text)
