#!/usr/bin/env python3
"""The study report on a whole study (#150): Troll West after TC-08 (and the forecast scenarios, if made).

  - the report is made from the database: HTML, Word and trace.json in <study folder>/report/
  - every number in trace.json reads back from the database as it is shown
  - each section is there; the narrative is left as placeholders (the terminal alone)
  - the Word file opens, with the same sections and tables

  testing/study_report_check.py [--ws DIR] [--study NAME]

--ws: a workspace with the study (default ~/arsnt-testing/whole-troll; a copy made by forecast_check.py --keep also
has the scenarios). Writes the report into the study's folder and an event; changes nothing else. Prints PASS or FAIL
per check; ends with "PASS study report" or exits 1.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SECTIONS = ("1 Objective", "2 Summary", "3 Data", "4 Models", "5 Review decisions", "6 Deck and runs",
            "7 History match", "8 Forecast scenarios", "9 Discussion", "10 Open issues and assumptions")
results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path.home() / "arsnt-testing" / "whole-troll")
    ap.add_argument("--study", default="TROLL_WEST")
    a = ap.parse_args()
    toml = a.ws.expanduser() / "arsnt.toml"
    if not toml.is_file():
        sys.exit(f"{toml} is missing: give TC-08's workspace (--ws)")
    os.environ["ARSNT_CONFIG"] = str(toml)
    from docx import Document

    from arsnt.core import config, db
    from arsnt.reports import study_report as R
    cfg = config.load()
    con = db.connect(cfg.database)
    r = R.write(cfg, con, a.study, actor="study_report_check")
    con.commit()
    check("the report is made", r["ok"] and Path(r["html"]).is_file() and Path(r["docx"]).is_file(),
          f"{Path(r['html']).name}, {r['numbers']} numbers")
    trace = json.load(open(r["trace"]))
    off = [x for x in trace if not _same(R.read_source(con, x["src"]), x["value"])]
    check("every number reads back from the database", not off and len(trace) == r["numbers"],
          f"{len(trace) - len(off)} of {len(trace)}" + (f"; first off: #{off[0]['n']} {off[0]['source']}" if off else ""))
    tables = sorted({x["src"].get("table") or ("file" if "file" in x["src"] else "query") for x in trace})
    check("the numbers come from across the database", len(tables) >= 5, ", ".join(tables))
    page = open(r["html"]).read()
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", "", page, flags=re.S)))
    missing = [s for s in SECTIONS if s not in text]
    check("every section is there", not missing, f"missing {missing}" if missing else f"{len(SECTIONS)} sections")
    check("the narrative is left as placeholders", text.count("[To be written by the engineer:") == 2)
    d = Document(r["docx"])
    paras = [p.text for p in d.paragraphs]
    check("the Word file has the same sections and tables", all(s in paras for s in SECTIONS) and
          len(d.tables) == page.count("<table>"), f"{len(d.tables)} tables")
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; report {r['html']}")
    if failed:
        print("FAIL study report:\n  " + "\n  ".join(failed))
        return 1
    print("PASS study report")
    return 0


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1)
    return a == b


if __name__ == "__main__":
    sys.exit(main())
