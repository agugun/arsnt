"""A stand-in for the QC notebook, for tests that build a model but don't read its QC report (#88).

A real QC run starts a Jupyter kernel, runs the kind's notebook and exports it to HTML: about 1 s idle, 3.6 s under
the suite's load, and 109 of them took 39 % of the suite's time. Most of those tests build a model to test something
else (reviews, decks, imports, history matching). For them, `run_qc` is replaced (conftest) by `stand_in_run_qc`: it
writes what the real one writes (the notebook, its HTML, qc_summary.json; real files, so approvals and file
registration tied to their sha256 work as before) without starting a kernel. The summary says "pass" with one n/a
finding, "stand-in: not run", and carries "stand_in": true.

Tests that read the report, its findings or its counts are marked `@pytest.mark.qc` and run the real notebook;
`pytest --real-qc` runs every notebook for real (CI's weekly run does).
"""
from __future__ import annotations

import json
from pathlib import Path

from arsnt.core.errors import NOT_FOUND, ToolError
from arsnt.core.files import sha256_of

NOTE = "QC notebook not run: a test stand-in (tests/qc_stand_in.py). `pytest --real-qc` runs it."


def stand_in_run_qc(kind: str, folder: Path, db_path: Path, version_id: int, *, timeout: int = 600) -> dict:
    """runner.run_qc's result, without the notebook run (same checks on the payload, same files, same keys)."""
    import nbformat
    folder = Path(folder)
    payload = folder / "payload.json"
    if not payload.is_file():
        raise ToolError(NOT_FOUND, f"no QC payload in {folder}; rebuild the model to create one")
    try:
        meta = json.loads(payload.read_text())
    except ValueError:
        meta = {}
    nb_path = folder / f"{kind}_qc.ipynb"
    nb = nbformat.v4.new_notebook(cells=[nbformat.v4.new_markdown_cell(NOTE)])
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    nbformat.write(nb, nb_path)
    html = nb_path.with_suffix(".html")
    html.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>{kind} QC (stand-in)</title></head>"
                    f"<body><p>{NOTE}</p><p>{kind} version {version_id}</p></body></html>\n")
    summary = {"model_name": meta.get("model_name"), "version": meta.get("version"), "version_id": int(version_id),
               "overall": "pass", "counts": {"pass": 0, "warn": 0, "fail": 0, "n/a": 1},
               "findings": [{"area": "test", "check": "QC notebook", "status": "n/a", "detail": "stand-in: not run"}],
               "stand_in": True}
    (folder / "qc_summary.json").write_text(json.dumps(summary, indent=2))
    return {"ok": True, "error": None, "notebook": str(nb_path), "html": str(html),
            "notebook_sha256": sha256_of(nb_path), "html_sha256": sha256_of(html), "payload": str(payload),
            "summary": summary}
