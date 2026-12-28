"""File registry: every input and output file is recorded with its sha256."""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from pathlib import Path

from ..wsl import linux_path
from .errors import INVALID_INPUT, NOT_FOUND, ToolError

KINDS = {
    "lab_report", "well_log", "tops", "surface", "core", "scal", "deviation_survey", "production_data",
    "well_test", "other_input", "grid", "property", "vfp", "qc_report", "include", "deck",
}


# Reserved for the internal fluid review registration operation. Generic
# agent file registration cannot assert this receipt type.
FLUID_REVIEW_RECEIPT_PREFIX = "ARSNT fluid review receipt v1: "


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def register_file(con: sqlite3.Connection, path: str | Path, kind: str, note: str | None = None) -> int:
    """Record a file (idempotent on path + content). Returns its file id."""
    if isinstance(note, str) and note.startswith(FLUID_REVIEW_RECEIPT_PREFIX):
        raise ToolError(INVALID_INPUT, "fluid review receipt notes are reserved for Core registration")
    if kind not in KINDS:
        raise ToolError(INVALID_INPUT, f"unknown file kind '{kind}'", {"allowed": sorted(KINDS)})
    p = Path(linux_path(path)).expanduser().resolve()   # a Windows path (C:\\...) too, in WSL (#141)
    if p.parent.name == "fluid-review-v1" and re.fullmatch(r"[0-9a-f]{64}\.json", p.name):
        raise ToolError(INVALID_INPUT, "fluid review bundle paths are reserved for Core registration")
    if not p.is_file():
        raise ToolError(NOT_FOUND, f"file not found: {p}")
    digest = sha256_of(p)
    row = con.execute("SELECT id FROM files WHERE path = ? AND sha256 = ?", (str(p), digest)).fetchone()
    if row:
        return row["id"]
    cur = con.execute(
        "INSERT INTO files(path, sha256, kind, size_bytes, note) VALUES (?,?,?,?,?)",
        (str(p), digest, kind, p.stat().st_size, note),
    )
    return cur.lastrowid


def get_file(con: sqlite3.Connection, file_id: int) -> dict:
    row = con.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    if not row:
        raise ToolError(NOT_FOUND, f"file {file_id} not found")
    return dict(row)


def walk_files(folder: str | Path) -> list[Path]:
    """Every file under folder, sorted, following linked folders (an inbox may link to a folder elsewhere, such as
    Windows exports under /mnt/c, #141), each real folder once (a link back up is not followed again)."""
    found, seen = [], set()
    for root, dirs, names in os.walk(folder, followlinks=True):
        real = os.path.realpath(root)
        if real in seen:
            dirs[:] = []
            continue
        seen.add(real)
        found += [Path(root) / n for n in names if os.path.isfile(os.path.join(root, n))]
    return sorted(found)


def find_in_inbox(inbox: Path, query: str) -> list[str]:
    """Spoken-name file lookup: case-insensitive match of all query words in the file name."""
    words = [w for w in query.lower().replace("_", " ").replace("-", " ").split() if w]
    if not inbox.is_dir():
        return []
    hits = []
    for p in walk_files(inbox):
        name = p.name.lower().replace("_", " ").replace("-", " ")
        if all(w in name for w in words):
            hits.append(str(p))
    return hits
