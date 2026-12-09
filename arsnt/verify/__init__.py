"""arsnt verify (#145): ARSNT's test cases, run on the sample data on your own machine, with a report.

    arsnt verify list                 the cases, what each needs, and whether its data is here
    arsnt verify all                  every case in `all` (TC-02, TC-04 to TC-07, Norne and SPE3 against Eclipse)
    arsnt verify TC-02 TC-08          some cases

Each case runs in its own throwaway workspace under the output folder (kept when it fails, or with --keep) and
records each check: PASS or FAIL, and for a number its value, the reference, the tolerance and why that tolerance
(references.json, versioned with the code: a change that moves a reference says so in its pull request and the
CHANGELOG). The report (report.json and report.md) names the environment that produced it: ARSNT, OPM Flow, NeqSim,
Python and the OS, and each sample file's sha256.

The cases are the Test Cases document's; testing/*_check.py run the same code for developers.
"""
from __future__ import annotations

import importlib
import json
import re
import shutil
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

from . import core


@dataclass(frozen=True)
class Case:
    id: str
    module: str
    in_all: bool = True

    @property
    def mod(self):
        return importlib.import_module(f"{__name__}.{self.module}")


# TC-01 (a PVT lab report) and TC-03 (a SCAL report) were removed in 1.0 (#267): no open report with
# clear terms is in the library; their paths stay on the unit tests. The Volve cases aren't in `all`: Volve comes
# with a person's own Databricks login (#271), so the release's verify job can't fetch it; `arsnt verify volve` runs
# them where it is.
CASES = [Case("TC-02", "tc02_decks"), Case("TC-04", "tc04_geo", in_all=False), Case("TC-05", "tc05_wells", in_all=False),
         Case("TC-06", "tc06_history"), Case("TC-07", "tc07_files", in_all=False),
         Case("TC-08", "tc08_whole", in_all=False),
         Case("NORNE-ECL", "norne_eclipse"), Case("SPE3-ECL", "spe3_eclipse"), Case("SPE10", "spe10", in_all=False),
         Case("TC-09", "tc09_volve", in_all=False), Case("NORNE-HM", "norne_hm", in_all=False)]
REMOVED = {"TC-01": "a PVT lab report", "TC-03": "a SCAL report"}
GROUPS = {"VOLVE": ["TC-04", "TC-05", "TC-07", "TC-08", "TC-09"]}     # the cases on Volve's data
BY_ID = {c.id.upper(): c for c in CASES}


def resolve(names: list[str]) -> list[Case]:
    """The cases named: all, volve (the cases on Volve's data), TC-02, tc2, 2, NORNE-ECL (or norne)."""
    if not names or [n.lower() for n in names] == ["all"]:
        return [c for c in CASES if c.in_all]
    out = []
    for n in names:
        u = n.upper().replace("_", "-")
        if u in GROUPS:
            out += [BY_ID[k] for k in GROUPS[u] if BY_ID[k] not in out]
            continue
        m = re.fullmatch(r"(?:TC-?)?(\d+)", u)
        key = f"TC-{int(m.group(1)):02d}" if m else next((k for k in BY_ID if k.startswith(u)), u)
        if key in REMOVED:
            raise SystemExit(f"{key} ({REMOVED[key]}) was removed in 1.0 (#267): the library holds no open report "
                             "with clear terms for it")
        if key not in BY_ID:
            raise SystemExit(f"no case '{n}': {', '.join(BY_ID)} or all")
        out.append(BY_ID[key])
    return out


def missing_samples(case: Case) -> list[str]:
    from .. import samples
    return [n for n in case.mod.SAMPLES if samples.missing(n)]


def fetch_hint(miss: list[str]) -> str:
    """What to run for the missing data sets: a download, or, for Volve, Equinor's share with the user's own
    Databricks login (#271; --from a copy they have)."""
    from .. import samples
    manual = [n for n in miss if samples.dataset(n).kind == "manual"]
    auto = [n for n in miss if n not in manual]
    out = [f"arsnt samples fetch {' '.join(auto)} --derive"] if auto else []
    if manual:
        out += [f"arsnt samples fetch {' '.join(manual)} --databricks <profile> (Equinor's share: Get instant "
                "access to the Volve Data Village listing first; or --from <a copy you have>)"]
    return "sample data missing: " + "; ".join(out)


def listing() -> list[dict]:
    return [{"case": c.id, "title": c.mod.TITLE, "samples": c.mod.SAMPLES, "in_all": c.in_all,
             "missing": missing_samples(c)} for c in CASES]


def run(names: list[str], out: Path, *, keep: bool = False, quiet: bool = False) -> dict:
    """Run the cases; write out/report.json and out/report.md; return the report."""
    cases = resolve(names)
    out = Path(out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    core.RUN.results.clear()
    core.RUN.notes.clear()
    core.RUN.quiet = quiet
    core.VERIFYING = True
    used = sorted({s for c in cases for s in c.mod.SAMPLES})
    report = {"arsnt_verify": 1, "cases": [], "environment": core.environment(used)}
    for c in cases:
        core.RUN.case = c.id
        entry = {"case": c.id, "title": c.mod.TITLE, "samples": c.mod.SAMPLES}
        miss = missing_samples(c)
        if miss:
            entry.update(status="NOT RUN", why=fetch_hint(miss))
            core.say(f"\n#### {c.id} {c.mod.TITLE}: NOT RUN ({entry['why']})")
            report["cases"].append(entry)
            continue
        ws = out / "work" / c.id.lower()
        core.say(f"\n#### {c.id} {c.mod.TITLE}")
        t0 = time.time()
        try:
            c.mod.run(ws)
        except SystemExit as e:                 # a case that stops (a missing file) is a FAIL, and says why
            core.check(f"{c.id} ran to its end", False, str(e))
        except Exception as e:  # noqa: BLE001 - one case's crash is its FAIL, and the next case runs
            core.check(f"{c.id} ran to its end", False, f"{type(e).__name__}: {e}")
            (out / f"{c.id.lower()}-traceback.txt").write_text(traceback.format_exc())
        results = [r for r in core.RUN.results if r.case == c.id]
        failed = core.RUN.failed(c.id)
        entry.update(status="FAIL" if failed or not results else "PASS", seconds=round(time.time() - t0),
                     checks=[r.as_dict() for r in results], notes=core.RUN.notes.get(c.id, {}),
                     passed=sum(1 for r in results if r.ok and not r.report_only),
                     counted=sum(1 for r in results if not r.report_only))
        if failed or keep:
            entry["workspace"] = str(ws)
        else:
            shutil.rmtree(ws, ignore_errors=True)
        core.say(f"  {entry['status']}  {c.id}: {entry['passed']} of {entry['counted']} checks "
                 f"({entry['seconds']} s)")
        report["cases"].append(entry)
    st = [c["status"] for c in report["cases"]]
    report["status"] = "FAIL" if "FAIL" in st else "INCOMPLETE" if "NOT RUN" in st else "PASS"
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str))
    (out / "report.md").write_text(markdown(report))
    if (out / "work").is_dir() and not any((out / "work").iterdir()):
        (out / "work").rmdir()
    return report


# ------------------------------------------------------------------ the report a person reads
def _n(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:,.4g}" if abs(v) < 1e5 else f"{v:,.0f}"
    return str(v)


def markdown(report: dict) -> str:
    env = report["environment"]
    lines = [f"# ARSNT verify: {report['status']}", "",
             f"ARSNT {env['arsnt']}" + (f" ({env['commit']})" if env.get("commit") else "") + f", {env['date']}", "",
             "| Case | | Checks | Time |", "| --- | --- | --- | --- |"]
    for c in report["cases"]:
        lines.append(f"| {c['case']} {c['title']} | {c['status']} | "
                     + (f"{c['passed']} of {c['counted']}" if "counted" in c else c.get("why", "")) + " | "
                     + (f"{c['seconds']} s" if "seconds" in c else "") + " |")
    lines += ["", "## Environment", "",
              f"- ARSNT {env['arsnt']}" + (f", {env['commit']}" if env.get("commit") else ""),
              f"- OPM Flow: {env['flow']}", f"- NeqSim {env['neqsim']}", f"- Python {env['python']}",
              f"- {env['os']} ({env['machine']}, kernel {env['kernel']}{', WSL' if env['wsl'] else ''})",
              f"- Samples: {env['samples_folder']}", ""]
    for name, d in env["samples"].items():
        lines.append(f"  - {name}: {d['state']}" + (f", commit {d['commit']}" if d.get("commit") else "")
                     + (f"; changed: {', '.join(d['changed'])}" if d["changed"] else ""))
    for c in report["cases"]:
        lines += ["", f"## {c['case']} {c['title']}: {c['status']}", ""]
        if c["status"] == "NOT RUN":
            lines.append(c["why"])
            continue
        checks = [x for x in c["checks"] if "key" not in x]
        nums = [x for x in c["checks"] if "key" in x]
        if nums:
            lines += ["| Value | Measured | Reference | Tolerance | | Why this tolerance |",
                      "| --- | --- | --- | --- | --- | --- |"]
            for x in nums:
                verdict = (("reported" if x["ok"] else "reported: moved past the tolerance") if x.get("report_only")
                           else "PASS" if x["ok"] else "FAIL")
                lines.append(f"| {x['check']} | {_n(x.get('value'))} {x.get('unit', '')} | {_n(x.get('reference'))} | "
                             f"{x.get('tolerance', '—')} | {verdict} | {x.get('why') or x.get('detail', '')} |")
            lines.append("")
        lines += ["| Check | | Detail |", "| --- | --- | --- |"]
        for x in checks:
            lines.append(f"| {x['check']} | {'PASS' if x['ok'] else 'FAIL'} | {x.get('detail', '')[:160]} |")
        for title, rows in (c.get("notes") or {}).items():
            if rows and isinstance(rows, list) and isinstance(rows[0], dict):
                keys = list(rows[0])
                lines += ["", f"**{title.capitalize()}**", "", "| " + " | ".join(keys) + " |",
                          "| " + " | ".join("---" for _ in keys) + " |"]
                lines += ["| " + " | ".join(_n(r.get(k)) for k in keys) + " |" for r in rows]
        if c.get("workspace"):
            lines += ["", f"Workspace kept: `{c['workspace']}`"]
    return "\n".join(lines).replace("|  |", "| |") + "\n"
