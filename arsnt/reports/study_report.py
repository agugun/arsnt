"""The study report (#150): one document a reviewer can follow without ARSNT, written from the database.

    arsnt study report <study>           the terminal (the narrative left as placeholders)
    study_report / study_report_narrative    the results viewer's tools (view profile)

What it holds: the objective; the data used, with sources and sha256; each model's version, QC summary, findings,
key numbers and assumptions; the review decisions (who, when, why); the deck, its initial state and the runs; the
history match; the forecast scenarios (#149); open issues and assumptions. Plots stay in the QC reports and the
forecast comparison, which it links (HTML files in the workspace).

Every number is a Num: its value and where it was read (a table, the row, the column, a key inside a JSON column; or
a registered file's JSON). The report writes them to trace.json beside it, and each number in the HTML carries its
source as a tooltip, so any number can be checked against the database (tests/test_study_report.py samples them).

The narrative (summary, discussion) is the only text not from the database: the agent may write it
(study_report_narrative), marked as written by the agent for the engineer to edit; from the terminal it stays a
placeholder. It is kept in <study folder>/report/narrative.json and survives a rebuild of the report.
"""
from __future__ import annotations

import html
import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..core import studies
from ..core.errors import INVALID_INPUT, ToolError

NARRATIVE = {"summary": "Summary", "discussion": "Discussion"}
PLACEHOLDER = "[To be written by the engineer: {what}]"
KINDS = ("fluid", "geo", "res", "well")
END_VECTORS = ("FOPT", "FWPT", "FGPT", "FWIT", "FGIT", "FOPR", "FWCT", "FPR")
VECTOR_NAMES = {"FOPT": "oil produced", "FWPT": "water produced", "FGPT": "gas produced", "FWIT": "water injected",
                "FGIT": "gas injected", "FOPR": "oil rate", "FWCT": "water cut", "FPR": "average pressure",
                "FOIP": "oil in place", "FGIP": "gas in place", "FWIP": "water in place"}
UNITS = {"METRIC": {"FOPT": "sm3", "FWPT": "sm3", "FGPT": "sm3", "FWIT": "sm3", "FGIT": "sm3", "FOPR": "sm3/d",
                    "FWCT": "", "FPR": "bar", "FOIP": "sm3", "FGIP": "sm3", "FWIP": "sm3"},
         "FIELD": {"FOPT": "stb", "FWPT": "stb", "FGPT": "Mscf", "FWIT": "stb", "FGIT": "Mscf", "FOPR": "stb/d",
                   "FWCT": "", "FPR": "psia", "FOIP": "stb", "FGIP": "Mscf", "FWIP": "stb"}}
AUTO = "auto (approval disabled)"


# ------------------------------------------------------------------ the document
@dataclass
class Num:
    """A number in the report, with where it was read."""
    value: float | int | None
    src: dict
    fmt: str = ",.6g"
    unit: str = ""
    n: int = 0

    def shown(self) -> str:
        if self.value is None:
            return "n/a"
        v, fmt = self.value, self.fmt
        if fmt == ",.6g" and isinstance(v, float) and abs(v) >= 1e5:
            fmt = ",.0f"                       # 6,351,320,596 rm3, not 6.35132e+09
        s = f"{v:{fmt}}" if isinstance(v, (int, float)) else str(v)
        return f"{s} {self.unit}".strip()


@dataclass
class Link:
    text: str
    path: str


@dataclass
class Doc:
    title: str
    blocks: list = field(default_factory=list)
    nums: list = field(default_factory=list)

    def num(self, value, src: dict, fmt: str = ",.6g", unit: str = "") -> Num:
        x = Num(value, src, fmt, unit, len(self.nums) + 1)
        self.nums.append(x)
        return x

    def h(self, level: int, text: str):
        self.blocks.append(("h", level, text))

    def p(self, *runs):
        self.blocks.append(("p", list(runs)))

    def table(self, headers: list[str], rows: list[list]):
        self.blocks.append(("table", headers, rows))

    def items(self, rows: list):
        self.blocks.append(("list", rows))

    def narrative(self, key: str, entry: dict | None):
        self.blocks.append(("narrative", key, entry))


def where(src: dict) -> str:
    """A number's source, for people: 'decks 3 spec_json.end_date', 'results run 2 FOPT at day 5113'."""
    if "sql" in src:
        return f"{src['sql']} {src.get('args', [])}"
    if "file" in src:
        return f"file {src['file']}" + (f" {'.'.join(map(str, src['path']))}" if src.get("path") else "")
    w = ", ".join(f"{k} {v}" for k, v in src["where"].items())
    return f"{src['table']} ({w}) {src['column']}" + (f".{'.'.join(map(str, src['path']))}" if src.get("path") else "")


def read_source(con, src: dict):
    """The value a source points at, read again from the database (or the registered file): the trace check."""
    if "sql" in src:
        return con.execute(src["sql"], tuple(src.get("args", []))).fetchone()[0]
    if "file" in src:
        r = con.execute("SELECT path FROM files WHERE id = ?", (src["file"],)).fetchone()
        v = json.loads(Path(r["path"]).read_text())
    else:
        cond = " AND ".join(f"{k} = ?" for k in src["where"])
        r = con.execute(f"SELECT {src['column']} FROM {src['table']} WHERE {cond}", tuple(src["where"].values())).fetchone()
        v = r[0] if r else None
        if src.get("path"):
            v = json.loads(v) if v else None
    for k in src.get("path") or []:
        v = None if v is None else v[k]
    return v


# ------------------------------------------------------------------ gathering
def _rows(con, sql, *a) -> list[dict]:
    return [dict(r) for r in con.execute(sql, a)]


def _j(v, default=None):
    try:
        return json.loads(v) if v else default
    except ValueError:
        return default


def _version(con, kind: str, vid: int) -> dict | None:
    r = con.execute(f"SELECT v.*, m.name AS model_name FROM {kind}_model_versions v JOIN {kind}_models m "
                    f"ON m.id = v.{kind}_model_id WHERE v.id = ?", (vid,)).fetchone()
    return dict(r) if r else None


def _final_deck(con, s: dict, tasks: dict) -> tuple[int | None, str]:
    """The deck the study ends on: the confirmed match's, else the deck task's."""
    r = con.execute("SELECT p.id, r.deck_id FROM hm_proposals p JOIN hm_studies h ON h.id = p.hm_id JOIN runs r "
                    "ON r.id = p.confirm_run_id WHERE h.study = ? AND p.status = 'confirmed' ORDER BY p.id DESC "
                    "LIMIT 1", (s["name"],)).fetchone()
    if r:
        return r["deck_id"], f"the deck of the confirmed history match (proposal {r['id']})"
    d = (tasks.get("deck") or {}).get("result") or {}
    if d.get("deck_id"):
        return d["deck_id"], "the study's deck"
    rid = ((tasks.get("run") or {}).get("result") or {}).get("run_id")
    r = con.execute("SELECT deck_id FROM runs WHERE id = ?", (rid,)).fetchone() if rid else None
    return (r["deck_id"], "the deck of the study's run") if r else (None, "")


def _qc_summary(con, v: dict) -> tuple[dict | None, int | None]:
    """The QC notebook's findings (qc_summary.json beside the version's QC report), and its file id."""
    if not v.get("qc_report_file_id"):
        return None, None
    r = con.execute("SELECT path FROM files WHERE id = ?", (v["qc_report_file_id"],)).fetchone()
    if not r:
        return None, None
    p = Path(r["path"]).parent / "qc_summary.json"
    f = con.execute("SELECT id FROM files WHERE path = ? ORDER BY id DESC LIMIT 1", (str(p),)).fetchone()
    if not p.is_file():
        return None, None
    return json.loads(p.read_text()), (f["id"] if f else None)


def _imported_pvt_counts(doc: Doc, metrics: dict, vsrc: dict):
    """Deck builds record table sizes, not measured properties or notebook results."""
    counts = metrics.get("tables")
    if not isinstance(counts, dict) or not counts:
        doc.p("Imported PVT table row counts unavailable.")
        return
    rows = []
    for key, count in counts.items():
        src = {**vsrc, "column": "qc_json", "path": ["metrics", "tables", key]}
        value = doc.num(count, src, "d") if type(count) is int and count >= 0 else "unavailable"
        rows.append([key.upper(), value])
    doc.p("Imported PVT tables (row counts, not measured properties)")
    doc.table(["Deck keyword", "Rows"], rows)


def _last(con, run_id: int, vector: str) -> dict | None:
    r = con.execute("SELECT time_days, value FROM results WHERE run_id = ? AND vector = ? ORDER BY time_days DESC "
                    "LIMIT 1", (run_id, vector)).fetchone()
    return dict(r) if r else None


def _link(path: str | None, base: Path, text: str) -> Link | str:
    if not path:
        return "none"
    try:
        rel = os.path.relpath(path, base)
    except ValueError:
        rel = path
    return Link(text, rel)


def build(cfg, con, study: str) -> Doc:
    import arsnt
    s = studies._study(con, study)
    st = studies.status(con, study, cfg)          # the run as the gate sees it (#347)
    tasks = {t["task"]: t for t in st["tasks"]}
    spec = s["spec"]
    units = UNITS.get((spec.get("unit_system") or "METRIC").upper(), UNITS["METRIC"])
    folder = Path(s["folder"])
    out_dir = folder / "report"
    narrative = _j((out_dir / "narrative.json").read_text() if (out_dir / "narrative.json").is_file() else None, {})
    doc = Doc(f"Study report: {s['name']}")
    sid = {"table": "studies", "where": {"id": s["id"]}}

    # 1. objective
    doc.h(1, doc.title)
    doc.p(f"ARSNT {arsnt.__version__}, written {datetime.now():%Y-%m-%d %H:%M} from the workspace database. "
          "Every number in it comes from the database; hover over one in the HTML report to see where, or look it "
          "up in trace.json beside it. The narrative sections are not from the database: each says who wrote it.")
    doc.h(2, "1 Objective")
    doc.p(s["requirement"])
    dates = [["Study", s["name"]], ["Status", s["status"]], ["Created", f"{s['created_at']} by {s['created_by'] or '-'}"],
             ["Start date", spec.get("start_date") or "-"]]
    if spec.get("years") is not None:
        dates.append(["Forecast length", doc.num(spec["years"], {**sid, "column": "spec_json", "path": ["years"]},
                                                 "d", "years")])
    if spec.get("end_date"):
        dates.append(["End date", spec["end_date"]])
    dates += [["Report steps", spec.get("report") or "-"], ["Unit system", spec.get("unit_system") or "METRIC"]]
    doc.table(["", ""], dates)
    doc.p("Tasks: " + "; ".join(f"{t['task']} {t['status']}" for t in st["tasks"]) + ".")

    doc.h(2, "2 Summary")
    doc.narrative("summary", narrative.get("summary"))

    # 3. data
    doc.h(2, "3 Data")
    src = _rows(con, "SELECT d.id, d.label, d.dataset, d.rows, d.path, d.loaded_at, f.id AS file_id, f.sha256, "
                     "f.kind FROM data_sources d LEFT JOIN files f ON f.id = d.file_id WHERE d.study_id = ? "
                     "ORDER BY d.dataset, d.id", s["id"])
    if src:
        doc.p(f"{len(src)} source(s) loaded by the data manager. The sha256 is the file's as it was loaded; the data "
              "manager refuses a file changed after loading.")
        doc.table(["Dataset", "Source", "Rows", "File", "sha256"],
                  [[r["dataset"], r["label"] or "-",
                    doc.num(r["rows"], {"table": "data_sources", "where": {"id": r["id"]}, "column": "rows"}, ",d")
                    if r["rows"] is not None else "-", Path(r["path"] or "").name or "-",
                    (r["sha256"] or "-")[:16] + ("…" if r["sha256"] else "")] for r in src])
    else:
        doc.p("No data sources are recorded for this study (an imported deck, or the models were built outside the "
              "data manager).")
    reqs = _rows(con, "SELECT * FROM study_requests WHERE study_id = ? ORDER BY id", s["id"])
    if reqs:
        doc.p("Requests between the agents about the data:")
        doc.table(["#", "From", "To", "Request", "Status", "Resolution"],
                  [[r["id"], r["from_task"], r["to_task"], r["message"], r["status"], r["resolution"] or "-"]
                   for r in reqs])

    # 4. models
    deck_id, deck_why = _final_deck(con, s, tasks)
    deck = dict(con.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()) if deck_id else None
    doc.h(2, "4 Models")
    if deck:
        doc.p(f"The models of deck {deck['name']} (deck {deck['id']}), {deck_why}.")
    versions = {}
    for k in KINDS:
        vid = deck[f"{k}_version_id"] if deck else ((tasks.get(k) or {}).get("result") or {}).get("version_id")
        v = _version(con, k, vid) if vid else None
        versions[k] = v
        doc.h(3, f"4.{KINDS.index(k) + 1} {k.capitalize()}: " + (f"{v['model_name']} v{v['version']}" if v else "none"))
        if not v:
            doc.p(f"No {k} model version in the study.")
            continue
        vsrc = {"table": f"{k}_model_versions", "where": {"id": v["id"]}}
        qc = _j(v["qc_json"], {})
        m = qc.get("metrics") or {}
        doc.table(["", ""], [
            ["Version", f"{v['model_name']} v{v['version']} (version {v['id']}), {v['status']}"],
            ["Built", f"{v['created_at']} by {v['created_by'] or '-'}" + (f", from a deck ({v['origin']})"
                                                                          if v.get("origin") not in (None, "built")
                                                                          else "")],
            ["Decided", v.get("decided_at") or "-"],
            ["QC overall", m.get("qc_overall") or "-"],
            ["QC findings", [x for c, n in (m.get("qc_findings") or {}).items()
                             for x in (", " if c != next(iter(m["qc_findings"])) else "",
                                       doc.num(n, {**vsrc, "column": "qc_json", "path": ["metrics", "qc_findings", c]},
                                               "d"), f" {c}")] or "-"],
            ["QC report", _link(_file_path(con, v.get("qc_report_file_id")), out_dir, "open the QC report")]])
        if k == "fluid" and ("from_deck" in m or v.get("source_deck_file_id")):
            _imported_pvt_counts(doc, m, vsrc)
            # A malformed scalar in the table-count field is not a QC metric.
            m = {key: val for key, val in m.items() if key not in ("tables", "from_deck")}
        keys = [(key, val) for key, val in m.items() if isinstance(val, (int, float)) and not isinstance(val, bool)]
        if keys:
            doc.p("Fluid model metrics (notebook QC):" if k == "fluid" and m.get("qc_notebook_sha256")
                  else "Key numbers (the QC metrics):")
            doc.table(["Metric", "Value"], [[key.replace("_", " "),
                                             doc.num(val, {**vsrc, "column": "qc_json", "path": ["metrics", key]})]
                                            for key, val in keys])
        summ, fid = _qc_summary(con, v)
        bad = [f for f in (summ or {}).get("findings") or [] if f.get("status") in ("fail", "warn")]
        if bad:
            doc.p("QC findings that aren't a pass:")
            doc.table(["Status", "Area", "Check", "Detail"],
                      [[f["status"], f.get("area", ""), f["check"], f.get("detail", "")] for f in bad])
        assumptions = _j(v["assumptions_json"], [])
        if assumptions:
            doc.p("Assumptions the modeler recorded:")
            doc.items([str(a) for a in assumptions])

    # 5. review decisions
    from ..core.warning_review import describe, recorded
    doc.h(2, "5 Review decisions")
    dec = []
    names = {k: (versions[k] or {}).get("model_name") or (spec.get("models") or {}).get(k) for k in KINDS}
    for k in KINDS:
        for a in _rows(con, f"SELECT a.*, v.version FROM approvals a JOIN {k}_model_versions v ON v.id = a.version_id "
                            f"JOIN {k}_models m ON m.id = v.{k}_model_id WHERE a.model_kind = ? AND m.name = ? "
                            "ORDER BY a.id", k, names[k]):
            why = [a["comment"]] if a["comment"] else []
            why += [f"{describe(j)}: {j['justification']}" for j in recorded(con, a["id"])]       # #815
            dec.append([a["decided_at"], f"{k} {names[k]} v{a['version']}", a["decision"], a["reviewer"],
                        "; ".join(why) or "-"])
    decks = _study_decks(con, s, tasks, deck_id)
    for r in _rows(con, f"SELECT r.*, d.name FROM init_reviews r JOIN decks d ON d.id = r.deck_id WHERE r.deck_id IN "
                        f"({','.join('?' * len(decks)) or 'NULL'}) ORDER BY r.id", *decks):
        dec.append([r["decided_at"], f"initial state of deck {r['name']} ({r['deck_id']})", r["decision"],
                    r["reviewer"], r["comment"] or "-"])
    for p in _rows(con, "SELECT p.*, h.name AS hm FROM hm_proposals p JOIN hm_studies h ON h.id = p.hm_id "
                        "WHERE h.study = ? AND p.reviewer IS NOT NULL ORDER BY p.id", s["name"]):
        dec.append([p["decided_at"] or p["created_at"], f"history match proposal {p['id']} ({p['hm']})", p["status"],
                    p["reviewer"], p["comment"] or "-"])
    dec.sort(key=lambda r: str(r[0]))
    if dec:
        doc.table(["When", "What", "Decision", "Who", "Why"], dec)
    else:
        doc.p("No review decisions recorded.")
    auto = [r for r in dec if str(r[3]).startswith(("auto", "carried over"))]
    if auto:
        doc.p(f"{len(auto)} of these {len(dec)} decisions were not made by a person: approved automatically "
              f"([study] auto_approve) or carried over from another deck's accepted initial state. A reviewer may "
              "want to look at those versions' QC reports.")
    fb = _rows(con, "SELECT * FROM review_feedback WHERE (model_kind, model_name) IN (" +
               ",".join("(?, ?)" for _ in KINDS) + ") ORDER BY id", *[x for k in KINDS for x in (k, names[k])])
    if fb:
        doc.p("Review comments:")
        doc.table(["#", "Model", "On", "Comment", "By", "Status", "Answer"],
                  [[f["id"], f"{f['model_kind']} {f['model_name']}", f["item"] or "-", f["comment"], f["reviewer"],
                    f["status"], f["response"] or "-"] for f in fb])

    # 6. deck and runs
    doc.h(2, "6 Deck and runs")
    if deck:
        dsrc = {"table": "decks", "where": {"id": deck["id"]}}
        dspec = _j(deck["spec_json"], {})
        doc.table(["", ""], [["Deck", f"{deck['name']} (deck {deck['id']}), {deck['status']}"],
                             ["Built", deck["created_at"]],
                             ["Start date", dspec.get("start_date") or "-"], ["End date", dspec.get("end_date") or "-"],
                             ["Deck file", _link(_file_path(con, deck["deck_file_id"]), out_dir, "the deck")]])
        ir = con.execute("SELECT * FROM init_reviews WHERE deck_id = ? ORDER BY id DESC LIMIT 1", (deck["id"],)).fetchone()
        if ir:
            ip = (_j(ir["view_json"], {}) or {}).get("in_place") or {}
            isrc = {"table": "init_reviews", "where": {"id": ir["id"]}, "column": "view_json"}
            doc.p(f"Initial state {ir['decision']} by {ir['reviewer']} on {ir['decided_at']}:")
            doc.table(["", "Value"], [[VECTOR_NAMES.get(k, k), doc.num(ip[k], {**isrc, "path": ["in_place", k]},
                                                                         ",.0f" if k != "FPR" else ",.1f",
                                                                         units.get(k, ""))]
                                      for k in ("FOIP", "FGIP", "FWIP", "FPR") if k in ip])
            checks = (_j(ir["view_json"], {}) or {}).get("checks") or []
            if checks:
                doc.table(["Initialisation check", "Status", "Detail"],
                          [[c["check"], c["status"], c.get("detail") or ""] for c in checks])
    runs = _rows(con, f"SELECT r.*, d.name FROM runs r JOIN decks d ON d.id = r.deck_id WHERE r.deck_id IN "
                      f"({','.join('?' * len(decks)) or 'NULL'}) ORDER BY r.id", *decks)
    if runs:
        doc.p("The study's runs, at their last report step:")
        hdr = ["Run", "Deck", "Status", "Finished"] + [f"{VECTOR_NAMES[v]} ({units.get(v) or '-'})"
                                                        for v in ("FOPT", "FWPT", "FWIT", "FPR")]
        rows = []
        for r in runs:
            row = [r["id"], r["name"], r["status"], r["finished_at"] or "-"]
            for v in ("FOPT", "FWPT", "FWIT", "FPR"):
                x = _last(con, r["id"], v)
                row.append(doc.num(x["value"], {"table": "results", "where": {"run_id": r["id"], "vector": v,
                                                                              "time_days": x["time_days"]},
                                                "column": "value"}, ",.0f" if v != "FPR" else ",.1f")
                           if x else "-")
            rows.append(row)
        doc.table(hdr, rows)
    else:
        doc.p("No runs yet.")

    # 7. history match
    doc.h(2, "7 History match")
    hms = _rows(con, "SELECT * FROM hm_studies WHERE study = ? ORDER BY id", s["name"])
    if not hms:
        doc.p("No history match in this study" + (" (the match task is optional)." if "match" in tasks else "."))
    for h in hms:
        doc.h(3, f"{h['name']} (revision {h['revision']}), {h['status']}")
        base = con.execute("SELECT id, misfit, points FROM hm_cases WHERE hm_id = ? AND case_no = 0", (h["id"],)).fetchone()
        best = con.execute("SELECT id, case_no, misfit, points FROM hm_cases WHERE hm_id = ? AND misfit IS NOT NULL "
                           "ORDER BY misfit LIMIT 1", (h["id"],)).fetchone()
        n = con.execute("SELECT COUNT(*) FROM hm_cases WHERE hm_id = ?", (h["id"],)).fetchone()[0]
        rows = [["Cases run", doc.num(n, {"sql": "SELECT COUNT(*) FROM hm_cases WHERE hm_id = ?", "args": [h["id"]]},
                                      "d")]]
        if base and base["misfit"] is not None:
            rows.append(["Base case misfit", doc.num(base["misfit"], {"table": "hm_cases", "where": {"id": base["id"]},
                                                                      "column": "misfit"}, ",.4g")])
        if best:
            rows.append([f"Best case misfit (case {best['case_no']})",
                         doc.num(best["misfit"], {"table": "hm_cases", "where": {"id": best["id"]}, "column": "misfit"},
                                 ",.4g")])
        doc.table(["", ""], rows)
        props = _rows(con, "SELECT * FROM hm_proposals WHERE hm_id = ? ORDER BY id", h["id"])
        for p in props:
            vals = _j(p["values_json"], {}) or {}
            psrc = {"table": "hm_proposals", "where": {"id": p["id"]}}
            doc.p(f"Proposal {p['id']}: {p['status']}" + (f", decided by {p['reviewer']} on {p['decided_at']}"
                                                         if p["reviewer"] else "") +
                  (f" ({p['comment']})" if p["comment"] else "") + ".")
            if vals:
                doc.table(["Parameter", "Value"], [[k, doc.num(v, {**psrc, "column": "values_json", "path": [k]})]
                                                   for k, v in vals.items() if isinstance(v, (int, float))])
            c = _j(p["confirm_json"], None)
            if c:
                doc.p("Confirmed by run ", doc.num(c.get("run_id"), {**psrc, "column": "confirm_json",
                                                                    "path": ["run_id"]}, "d"),
                      " on ", doc.num(c.get("compared"), {**psrc, "column": "confirm_json", "path": ["compared"]}, ",d"),
                      " monthly values, largest relative difference ",
                      doc.num(c.get("max_rel_diff"), {**psrc, "column": "confirm_json", "path": ["max_rel_diff"]},
                              ".1e"), ".")
            if p.get("report_path"):
                doc.p(_link(p["report_path"], out_dir, f"the match report of proposal {p['id']}"))

    # 8. forecast scenarios
    doc.h(2, "8 Forecast scenarios")
    scs = _rows(con, "SELECT * FROM scenarios WHERE study_id = ? ORDER BY id", s["id"]) if _has(con, "scenarios") else []
    if scs:                                       # their status as the gate sees it (#347)
        from ..forecast.scenarios import refresh
        scs = [refresh(cfg, con, c) for c in scs]
    if not scs:
        doc.p("No forecast scenarios" + (" (the forecast task is optional)." if "forecast" in tasks else "."))
    else:
        hdr = ["Scenario", "What it tries", "End", "Status", "Run"] + [
            f"{VECTOR_NAMES[v]} ({units.get(v) or '-'})" for v in ("FOPT", "FWIT", "FPR")]
        rows = []
        for c in scs:
            row = [c["name"], c["description"] or "-", c["end_date"], c["status"], c["run_id"] or "-"]
            for v in ("FOPT", "FWIT", "FPR"):
                x = _last(con, c["run_id"], v) if c["run_id"] and c["status"] == "run" else None
                row.append(doc.num(x["value"], {"table": "results", "where": {"run_id": c["run_id"], "vector": v,
                                                                              "time_days": x["time_days"]},
                                                "column": "value"}, ",.0f" if v != "FPR" else ",.1f") if x else "-")
            rows.append(row)
        doc.table(hdr, rows)
        ev = con.execute("SELECT detail FROM study_events WHERE study_id = ? AND task = 'forecast' AND event = "
                         "'compared' ORDER BY id DESC LIMIT 1", (s["id"],)).fetchone()
        rep = (_j(ev["detail"], {}) or {}).get("report") if ev else None
        if rep:
            doc.p("Plots of the scenarios side by side: ", _link(rep, out_dir, "the forecast comparison"), ".")

    doc.h(2, "9 Discussion")
    doc.narrative("discussion", narrative.get("discussion"))

    # 10. open issues and assumptions
    doc.h(2, "10 Open issues and assumptions")
    issues = []
    for t in st["tasks"]:
        if t["status"] not in ("done",) and t["task"] not in studies.OPTIONAL:
            issues.append(f"Task {t['task']} is {t['status']}.")
    issues += [f"Open request {r['id']} from {r['from_task']} to {r['to_task']}: {r['message']}" for r in reqs
               if r["status"] == "open"]
    issues += [f"Open review comment {f['id']} on {f['model_kind']} {f['model_name']}: {f['comment']}" for f in fb
               if f["status"] == "open"]
    for k, v in versions.items():
        m = (_j(v["qc_json"], {}) or {}).get("metrics") or {} if v else {}
        if m.get("qc_overall") == "fail":
            issues.append(f"The {k} model {v['model_name']} v{v['version']} is {v['status']} with QC findings that "
                          "fail (section 4).")
    for r in _rows(con, "SELECT * FROM data_issues WHERE study_id = ? ORDER BY severity, id", s["id"]):
        issues.append(f"Data, {r['severity']} for {r['modeler']}: {r['item']}: {r['message']}")
    doc.items(issues or ["None recorded."])
    doc.p("The models' own assumptions are listed with each model in section 4.")

    doc.h(2, "Where the numbers come from")
    doc.p(f"The report holds {len(doc.nums)} numbers from the database, each with its source: the table, the row, "
          "the column, and the key inside a JSON column. trace.json, beside this report, lists them; the plots are "
          "in the QC reports and the forecast comparison linked above.")
    return doc


def _has(con, table: str) -> bool:
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone())


def _file_path(con, file_id) -> str | None:
    if not file_id:
        return None
    r = con.execute("SELECT path FROM files WHERE id = ?", (file_id,)).fetchone()
    return r["path"] if r else None


def _study_decks(con, s: dict, tasks: dict, final: int | None) -> list[int]:
    rid = ((tasks.get("run") or {}).get("result") or {}).get("run_id")
    ids = {final, ((tasks.get("deck") or {}).get("result") or {}).get("deck_id")}
    ids |= {r[0] for r in con.execute("SELECT deck_id FROM runs WHERE id = ?", (rid,))} if rid else set()
    ids |= {r[0] for r in con.execute("SELECT deck_id FROM hm_studies WHERE study = ?", (s["name"],))}
    ids |= {r[0] for r in con.execute("SELECT r.deck_id FROM hm_proposals p JOIN hm_studies h ON h.id = p.hm_id "
                                      "JOIN runs r ON r.id = p.confirm_run_id WHERE h.study = ?", (s["name"],))}
    if _has(con, "scenarios"):
        ids |= {r[0] for r in con.execute("SELECT deck_id FROM scenarios WHERE study_id = ?", (s["id"],))}
    return sorted(i for i in ids if i)


# ------------------------------------------------------------------ rendering
CSS = """body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;max-width:1050px;margin:28px auto;padding:0 18px;
color:#1f2328;line-height:1.5}h1{font-size:24px}h2{font-size:19px;margin-top:34px;border-bottom:1px solid #d0d7de}
h3{font-size:16px;margin-top:22px}table{border-collapse:collapse;margin:8px 0 14px;width:100%}
td,th{border-bottom:1px solid #eaeef2;padding:5px 8px;text-align:left;vertical-align:top}th{background:#f6f8fa}
.num{border-bottom:1px dotted #8c959f;cursor:help}.narr{border-left:4px solid #bf8700;background:#fff8c5;
padding:8px 12px}.placeholder{border-left:4px solid #8c959f;background:#f6f8fa;padding:8px 12px;color:#59636e}
.by{font-size:12px;color:#59636e}@media print{.num{border:none}}"""


def _run_html(r) -> str:
    if isinstance(r, list):
        return "".join(_run_html(x) for x in r)
    if isinstance(r, Num):
        return (f"<span class='num' title='{html.escape(where(r.src))} (#{r.n})'>{html.escape(r.shown())}</span>")
    if isinstance(r, Link):
        return f"<a href='{html.escape(r.path)}'>{html.escape(r.text)}</a>"
    return html.escape(str(r))


def to_html(doc: Doc) -> str:
    out = []
    for b in doc.blocks:
        if b[0] == "h":
            out.append(f"<h{b[1]}>{html.escape(b[2])}</h{b[1]}>")
        elif b[0] == "p":
            out.append("<p>" + "".join(_run_html(r) for r in b[1]) + "</p>")
        elif b[0] == "list":
            out.append("<ul>" + "".join(f"<li>{_run_html(x)}</li>" for x in b[1]) + "</ul>")
        elif b[0] == "table":
            head = "".join(f"<th>{html.escape(h)}</th>" for h in b[1]) if any(b[1]) else ""
            body = "".join("<tr>" + "".join(f"<td>{_run_html(c)}</td>" for c in r) + "</tr>" for r in b[2])
            out.append(f"<table>{'<tr>' + head + '</tr>' if head else ''}{body}</table>")
        elif b[0] == "narrative":
            e = b[2]
            if e:
                out.append(f"<div class='narr'><p class='by'>Written by {html.escape(e['by'])} on "
                           f"{html.escape(e['at'])}, not from the database: check it and edit it.</p>" +
                           "".join(f"<p>{html.escape(x)}</p>" for x in e["text"].split("\n\n")) + "</div>")
            else:
                out.append(f"<div class='placeholder'>{html.escape(PLACEHOLDER.format(what=NARRATIVE[b[1]].lower()))}"
                           "</div>")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(doc.title)}</title>"
            f"<style>{CSS}</style></head><body>{''.join(out)}</body></html>")


def _text(r) -> str:
    if isinstance(r, list):
        return "".join(_text(x) for x in r)
    if isinstance(r, Num):
        return r.shown()
    if isinstance(r, Link):
        return f"{r.text} ({r.path})"
    return str(r)


def to_docx(doc: Doc, path: Path) -> Path:
    from docx import Document
    from docx.shared import Pt, RGBColor
    d = Document()
    d.core_properties.title = doc.title
    d.styles["Normal"].font.size = Pt(10)
    for b in doc.blocks:
        if b[0] == "h":
            d.add_heading(b[2], level=min(b[1] - 1, 3) if b[1] > 1 else 0)
        elif b[0] == "p":
            d.add_paragraph("".join(_text(r) for r in b[1]))
        elif b[0] == "list":
            for x in b[1]:
                d.add_paragraph(_text(x), style="List Bullet")
        elif b[0] == "table":
            has_head = any(b[1])
            t = d.add_table(rows=0, cols=len(b[1]))
            t.style = "Light Grid Accent 1"
            if has_head:
                cells = t.add_row().cells
                for i, h in enumerate(b[1]):
                    cells[i].text = h
                    for p in cells[i].paragraphs:
                        for run in p.runs:
                            run.bold = True
            for r in b[2]:
                cells = t.add_row().cells
                for i, c in enumerate(r):
                    cells[i].text = _text(c)
        elif b[0] == "narrative":
            e = b[2]
            if e:
                p = d.add_paragraph()
                run = p.add_run(f"Written by {e['by']} on {e['at']}, not from the database: check it and edit it.")
                run.italic = True
                run.font.color.rgb = RGBColor(0x9A, 0x67, 0x00)
                for x in e["text"].split("\n\n"):
                    d.add_paragraph(x)
            else:
                p = d.add_paragraph()
                run = p.add_run(PLACEHOLDER.format(what=NARRATIVE[b[1]].lower()))
                run.italic = True
                run.font.color.rgb = RGBColor(0x59, 0x63, 0x6E)
    d.save(path)
    return path


# ------------------------------------------------------------------ the commands
def write(cfg, con, study: str, actor: str | None = None) -> dict:
    """Build the report and write report_<time>.html, .docx and trace.json into <study folder>/report/."""
    from ..core.files import sha256_of
    doc = build(cfg, con, study)
    s = studies._study(con, study)
    out = Path(s["folder"]) / "report"
    out.mkdir(parents=True, exist_ok=True)
    stem = f"report_{datetime.now():%Y%m%d_%H%M%S}"
    h = out / f"{stem}.html"
    h.write_text(to_html(doc))
    w = to_docx(doc, out / f"{stem}.docx")
    t = out / f"{stem}_trace.json"
    t.write_text(json.dumps([{"n": x.n, "value": x.value, "shown": x.shown(), "source": where(x.src), "src": x.src}
                             for x in doc.nums], indent=1, default=str))
    narr = [k for k, b in ((b[1], b) for b in doc.blocks if b[0] == "narrative") if b[2]]
    studies._event(con, s["id"], "view", "report", {"html": str(h), "docx": str(w), "trace": str(t),
                                                   "html_sha256": sha256_of(h), "numbers": len(doc.nums),
                                                   "narrative": narr}, actor)
    left = [NARRATIVE[k].lower() for k in NARRATIVE if k not in narr]
    say = (f"Study report of {study}: {h} (and the Word file {w.name} beside it), {len(doc.nums)} numbers from the "
           "database, each traced in " + t.name + ". " +
           (f"The {' and '.join(left)} {'is' if len(left) == 1 else 'are'} left for the engineer to write."
            if left else "The narrative was written by the agent: the engineer checks and edits it."))
    return {"ok": True, "html": str(h), "docx": str(w), "trace": str(t), "numbers": len(doc.nums),
            "narrative": narr, "spoken_summary": say}


def set_narrative(cfg, con, study: str, section: str, text: str, author: str) -> dict:
    """The agent's draft of a narrative section, kept for the next report (an empty text clears it)."""
    if section not in NARRATIVE:
        raise ToolError(INVALID_INPUT, f"section must be one of {sorted(NARRATIVE)}")
    s = studies._study(con, study)
    p = Path(s["folder"]) / "report" / "narrative.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    d = _j(p.read_text() if p.is_file() else None, {})
    if (text or "").strip():
        d[section] = {"text": text.strip(), "by": author, "at": f"{datetime.now():%Y-%m-%d %H:%M}"}
    else:
        d.pop(section, None)
    p.write_text(json.dumps(d, indent=1))
    return {"ok": True, "section": section, "path": str(p),
            "spoken_summary": f"The {NARRATIVE[section].lower()} of study {study}'s report is "
                              + ("drafted, marked as written by " + author if section in d else "cleared")
                              + ": make the report again (study_report) to include it."}
