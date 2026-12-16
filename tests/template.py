"""Test templates: a workspace state built once per test run, and a copy of it for each test that needs it (#79).

Building a study's models and deck (four models with their QC reports, the deck and its initialisation view in Flow)
takes seconds. Many tests start from that state, so the run builds it once, in a folder every pytest-xdist worker
shares (the first worker to need it builds it under a file lock), and each test gets its own copy: the database (an
SQLite backup) and the file store, with the template's folder replaced by the test's in every path the copy holds,
and the sha256 of each registered file that changed recorded again. A test never touches the template, and nothing
a test does reaches another test. tests/spe1_template.py is the suite's (#356).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path
from typing import Callable

_ROOT: Path | None = None          # set once per session by conftest (shared by every xdist worker)
REAL_QC = False                    # --real-qc (conftest): the template's QC notebooks run for real, else stand-ins
TEXT = {".json", ".ipynb", ".log", ".PRT", ".DBG", ".DATA", ".INC", ".txt", ".csv", ".html", ".py", ".md"}


def set_root(root: Path) -> None:
    global _ROOT
    _ROOT = Path(root)


def _with_qc(build: Callable[[Path], dict], folder: Path) -> dict:
    """The template is shared by every test and worker, so its QC reports don't depend on which test asked first:
    stand-ins, or real notebooks with --real-qc (tests/qc_stand_in.py)."""
    from arsnt.notebooks import runner
    from tests.qc_stand_in import stand_in_run_qc
    real = runner.__dict__.get("_real_run_qc") or runner.run_qc
    runner._real_run_qc = real
    before, runner.run_qc = runner.run_qc, (real if REAL_QC else stand_in_run_qc)
    try:
        return build(folder)
    finally:
        runner.run_qc = before


def template(name: str, build: Callable[[Path], dict]) -> tuple[Path, dict]:
    """The template's folder (opm.db, files/) and its build's result; built on first use. build(folder) makes the
    state in a Config(database=folder/"opm.db", file_store=folder/"files") and returns what tests are given."""
    assert _ROOT is not None, "conftest sets the template root"
    folder, done = _ROOT / f"{name}-template", _ROOT / f"{name}-template.json"
    with open(_ROOT / f"{name}-template.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not done.exists():
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            result = _with_qc(build, folder)
            done.write_text(json.dumps(result, default=str))
    return folder, json.loads(done.read_text())


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def clone(cfg, name: str, build: Callable[[Path], dict]) -> dict:
    """Copy the template into cfg's database and file store (cfg from the `cfg` fixture: <tmp>/opm.db, <tmp>/files).
    Returns the build's result as it reads for this copy."""
    src, deck = template(name, build)
    old, new = str(src), str(Path(cfg.database).parent)
    assert Path(cfg.file_store) == Path(new) / "files", "clone needs the cfg fixture's layout"
    shutil.copytree(src / "files", cfg.file_store, dirs_exist_ok=True)
    # old sha256 -> new, for files whose text held the old folder. A file can also hold another's sha256 (a view
    # records the deck's, and a deck INCLUDEs registered files by absolute path, #352): those are replaced too, until
    # nothing changes, as each replacement changes that file's own sha256 (#356)
    texts = [p for p in Path(cfg.file_store).rglob("*") if p.is_file() and p.suffix in TEXT]
    history: dict[Path, list[str]] = {}               # each changed file's sha256s, first (the template's) to last
    pairs = [(old.encode(), new.encode())]
    while pairs:
        for p in texts:
            b = p.read_bytes()
            after = b
            for a, z in pairs:
                after = after.replace(a, z)
            if after != b:
                history.setdefault(p, [hashlib.sha256(b).hexdigest()])
                p.write_bytes(after)
                history[p].append(hashlib.sha256(after).hexdigest())
        pairs = [(h.encode(), shas[-1].encode()) for shas in history.values() for h in shas[:-1]
                 if any(h.encode() in q.read_bytes() for q in texts)]
    changed = {shas[0]: shas[-1] for shas in history.values()}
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
