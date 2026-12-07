"""The testing/*_check.py scripts run the test cases' code in arsnt/verify/ (#145), as they did before it moved:
a throwaway workspace (--ws, under ~/arsnt-testing), PASS or FAIL per check, kept on a FAIL or with --keep.
`arsnt verify <case>` runs the same code with a report."""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


def parser(doc: str, slug: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=doc.strip().splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true", help="keep the workspace (always kept on a FAIL)")
    return ap


def start(case: str) -> None:
    from arsnt.verify import core
    core.RUN.case = case
    core.RUN.results.clear()


def finish(label: str, ws: Path, keep: bool, waiting: str = "") -> int:
    from arsnt.verify import core
    res = [r for r in core.RUN.results if not r.report_only]
    failed = [r.check for r in res if not r.ok]
    print(f"\n{len(res) - len(failed)} of {len(res)} checks passed; workspace {ws}")
    if failed:
        print(f"FAIL {label}:\n  " + "\n  ".join(failed))
        return 1
    if waiting:
        print(waiting)
        return 3
    if not keep:
        shutil.rmtree(ws, ignore_errors=True)
    print(f"PASS {label}")
    return 0


def simple(case: str, module: str, label: str, slug: str) -> int:
    """A case with one phase: arsnt/verify/<module>.run(ws)."""
    import importlib
    mod = importlib.import_module(f"arsnt.verify.{module}")
    a = parser(mod.__doc__, slug).parse_args()
    ws = a.ws.expanduser()
    start(case)
    mod.run(ws)
    return finish(label, ws, a.keep)
