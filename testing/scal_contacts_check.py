#!/usr/bin/env python3
"""SCAL workbooks and contacts on real data, through to the res model (#58; testing/data-management.md).

Real data: the SCAL workbooks typed from Sodir's 31/2-5 report (Core Laboratories UK, plugs 9B and 5B; measured
tables, and Corey parameters fitted to them) and Norne's contacts (EQUIL, OPM's opm-tests). The geo model they sit on
is the test suite's synthetic one (tests/study_data.py), moved down 580 m into Norne's EQLNUM 1 depth range: a carrier
for the res model, not data under test.

The measured workbook, as printed, is reported not ready: its gas-oil tables stop before residual oil, and the
required gap asks for the end point (#100). For the Corey workbook and the measured one completed by hand:
  stored:    data_scal with the workbook filed in data/scal/, data_contacts, data_sources for both
  read back: study_data_rows gives the rock types and the contacts as in the source
  consumed:  geo, then res built: SWOF/SGOF per SATNUM from the workbook, EQUIL from the contacts; the assumptions
             list only what was really missing
Then: a workbook with no unit system, and one with Sw not increasing, are reported as required gaps, not filled in;
and contacts per EQLNUM (Norne's five) are tried.

  testing/scal_contacts_check.py [--ws DIR] [--keep]
        SCAL_MEASURED=... SCAL_COREY=... (default: the samples folder, arsnt samples where scal-31-2-5)

Prints PASS or FAIL per check; ends with "PASS SCAL and contacts" or exits 1.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from arsnt import samples   # where the sample data is (arsnt samples where); the env variables override

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
ARSNT = str(REPO / ".venv" / "bin" / "arsnt")
WORKBOOKS = {"measured": Path(os.environ.get("SCAL_MEASURED") or samples.env()["SCAL_MEASURED"]),
             "corey": Path(os.environ.get("SCAL_COREY") or samples.env()["SCAL_COREY"])}
SHIFT = 580.0           # m: the synthetic geo moved into Norne's EQLNUM 1 depth range
# Norne's EQUIL (INCLUDE/PETRO/E3.prop): datum depth m, datum pressure bar, WOC m, GOC m; the note names the region
NORNE_EQUIL = [(1, 2582.0, 268.56, 2692.0, 2582.0, "C+D: Garn"), (2, 2500.0, 263.41, 2585.5, 2500.0, "G: Garn"),
               (3, 2582.0, 269.46, 2618.0, 2582.0, "E: Garn"), (4, 2200.0, 236.92, 2400.0, 2200.0, "G: Ile-Tilje"),
               (5, 2585.0, 268.77, 2693.3, 2585.0, "C+D+E: Ile-Tilje")]
KEYS = ("datum_depth", "datum_pressure", "owc_depth", "goc_depth")

results: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    return bool(ok)


def contacts(eqlnum: int = 1) -> dict:
    e = NORNE_EQUIL[eqlnum - 1]
    return dict(zip(KEYS, e[1:5]))


def inbox(folder: Path, workbook: Path, contacts_value, regions: dict | None = None) -> None:
    """The synthetic geo carrier at Norne's depth, its regions, the contacts and the SCAL workbook."""
    import lasio
    import pandas as pd
    from tests.study_data import write_raw
    tmp = folder.parent / (folder.name + "-raw")
    write_raw(tmp)
    picks = pd.read_csv(tmp / "picks.csv")
    picks["TVDSS"] += SHIFT
    picks.to_csv(folder / "picks.csv", index=False)
    for las_path in tmp.glob("*.las"):
        las = lasio.read(las_path)
        las.index[:] = las.index + SHIFT
        las.write(str(folder / las_path.name))
    spec = json.loads((tmp / "grid.json").read_text())
    spec["contacts"] = contacts_value
    spec["regions"] = {"SATNUM": {"by": "zone", "values": {"TopRes": 1, "MidRes": 2}}, **(regions or {})}
    (folder / "grid.json").write_text(json.dumps(spec, indent=2))
    shutil.copy(workbook, folder / workbook.name)
    shutil.rmtree(tmp)


def completed_by_hand(measured: Path, corey: Path, out: Path) -> Path:
    """The measured workbook with each gas-oil table completed as an engineer would: the report's tests stop before
    residual oil (last kro 0.0044 and 0.008), so one end point is added per SATNUM, kro 0 at Sg = 1 - Swc - Sorg,
    krg = krg_max, with Sorg and krg_max from the Corey fit to the same plug. Fixed by hand, and said so."""
    from openpyxl import load_workbook
    params = {r[0]: r for r in load_workbook(corey, data_only=True)["RockTypes"].iter_rows(min_row=2, values_only=True)
              if r and r[0]}
    shutil.copy(measured, out)
    wb = load_workbook(out)
    for satnum, r in params.items():
        swc, sorg, krg_max = r[4], r[6], r[13]
        wb["SGOF"].append([satnum, round(1 - swc - sorg, 4), krg_max, 0.0, None])
    rows = sorted((tuple(x) for x in wb["SGOF"].iter_rows(min_row=2, values_only=True) if x and x[0]),
                  key=lambda x: (x[0], x[1]))
    wb["SGOF"].delete_rows(2, wb["SGOF"].max_row)
    for x in rows:
        wb["SGOF"].append(list(x))
    for row in wb["RockTypes"].iter_rows(min_row=2):
        if row[0].value:
            row[3].value = f"{row[3].value}; SGOF end point (kro 0 at Sorg) added by hand from the Corey fit"
    wb.save(out)
    return out


def call(cfg, profile, tool, **kw):
    from arsnt.servers.data_server import DataService, wrap
    return wrap(DataService(profile, cfg), tool)(**kw)


def one_workbook(cfg, con, kind: str, workbook: Path) -> None:
    from openpyxl import load_workbook
    name = f"SCAL_{kind.upper()}"
    print(f"\n== {kind}: {workbook.name}")
    folder = Path(call(cfg, "deck", "init_study", name=name, requirement=f"#58: SCAL ({kind}) and contacts")
                  ["study"]["folder"])
    inbox(folder / "inbox", workbook, contacts(1))
    call(cfg, "data", "start_task", name=name)
    m = call(cfg, "data", "load_study_data", name=name)
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]

    wb = load_workbook(workbook, data_only=True)
    satnums = sorted({r[0] for r in wb["RockTypes"].iter_rows(min_row=2, values_only=True) if r and r[0]})
    if kind == "measured":
        # as printed, the gas-oil tests stop before residual oil: not ready, and the gap asks for the end point (#100)
        req = [i["message"] for i in m["issues"] if i["modeler"] == "res" and i["severity"] == "required"]
        asks = [s for s in satnums if any(f"SGOF for SATNUM {s}: the last krog" in x and "Sorg" in x for x in req)]
        check(f"{name}: res is not ready: the SGOF end point is a required gap that asks for Sorg", not m["ready"]["res"]
              and asks == satnums, "; ".join(req)[:160])
        row = con.execute("SELECT 1 FROM data_scal WHERE study_id = ?", (sid,)).fetchone()
        filed = con.execute("SELECT path FROM data_files WHERE study_id = ? AND category = 'scal'", (sid,)).fetchone()
        check(f"{name}: the workbook is filed in data/scal/, not stored as SCAL", not row and filed
              and "/data/scal/" in filed[0])
        return
    row = con.execute("SELECT unit_system, scal_json FROM data_scal WHERE study_id = ?", (sid,)).fetchone()
    scal = json.loads(row[1]) if row else []
    check(f"{name}: stored: data_scal holds the workbook's rock types", row and row[0] == "METRIC"
          and [t["satnum"] for t in scal] == satnums, f"SATNUM {[t['satnum'] for t in scal]}")
    filed = con.execute("SELECT path FROM data_files WHERE study_id = ? AND category = 'scal'", (sid,)).fetchone()
    check(f"{name}: stored: the workbook filed in data/scal/", filed and "/data/scal/" in filed[0]
          and Path(filed[0]).read_bytes() == workbook.read_bytes())
    c = con.execute("SELECT datum_depth, datum_pressure, owc_depth, goc_depth FROM data_contacts WHERE study_id = ?",
                    (sid,)).fetchone()
    check(f"{name}: stored: data_contacts are Norne's EQLNUM 1", c and dict(zip(KEYS, c)) == contacts(1),
          str(tuple(c) if c else None))
    src = {r[0] for r in con.execute("SELECT dataset FROM data_sources WHERE study_id = ?", (sid,))}
    check(f"{name}: stored: data_sources for the SCAL workbook and the spec", {"scal", "geo_spec"} <= src
          or ("scal" in src and any("spec" in s for s in src)), str(sorted(src)))

    rows = call(cfg, "res", "study_data_rows", name=name, dataset="scal").get("rows") or []
    back = [{k: v for k, v in t.items() if k != "unit_system"} for t in rows]
    check(f"{name}: read back: the rock types as in the workbook (study_data_rows scal)", back == scal,
          f"{len(rows)} rock type(s)")
    r = call(cfg, "res", "study_data_rows", name=name, dataset="contacts")
    crow = r.get("rows") or []
    ds = call(cfg, "res", "study_data", name=name)["datasets"].get("contacts") or {}
    got = {k: crow[0].get(k) for k in KEYS} if crow else {k: ds.get(k) for k in KEYS}
    check(f"{name}: read back: the contacts (study_data_rows or study_data)", got == contacts(1),
          r.get("message", "")[:90] if not crow else "" or f"study_data: {ds}")
    check(f"{name}: read back: the contacts' source is named", bool(ds.get("sources")), f"study_data: {ds}")
    req = [i for i in m["issues"] if i["modeler"] == "res" and i["severity"] in ("required", "decision")]
    check(f"{name}: res is ready", m["ready"]["res"] and not req, "; ".join(i["message"] for i in req)[:160])

    # geo, then res, from the study's data. The study holds only geo and res data (no PVT, no wells), so its data
    # task can't complete; res is built as `study build res` builds it, on the geo version just built.
    from arsnt.cli import _study_build
    from arsnt.data import store
    from arsnt.res.pipeline import build_res_model
    r = _study_build(cfg, con, "geo", name)
    if not check(f"{name}: geo model built (the carrier)", r.get("ok"), r.get("status") or r.get("message", "")[:120]):
        return
    try:
        r = build_res_model(cfg, spec=store.res_spec(con, name), name=f"{name}_Res",
                            geo_version_id=int(r["version_id"]), description=f"study {name}",
                            data_source={"study": name}, source_file_ids=store.source_file_ids(con, name, store.FOR["res"]))
    except Exception as e:                      # noqa: BLE001  a crash is a FAIL, the next workbook still runs
        r = {"ok": False, "message": f"{type(e).__name__}: {e}"}
    if not check(f"{name}: res model built from the study's SCAL and contacts", r.get("ok"),
                 (r.get("spoken_summary") or r.get("message") or r.get("status") or "")[:150]):
        return
    vid = r["version_id"]
    got = {s: [(round(a, 6), round(b, 6), round(cc, 6)) for a, b, cc in con.execute(
        "SELECT sw, krw, krow FROM swof WHERE version_id = ? AND satnum = ? ORDER BY sw", (vid, s))] for s in satnums}
    if kind.startswith("measured"):
        want = {s: [(round(r[1], 6), round(r[2], 6), round(r[3], 6)) for r in wb["SWOF"].iter_rows(min_row=2,
                values_only=True) if r and r[0] == s] for s in satnums}
        check(f"{name}: consumed: SWOF per SATNUM is the workbook's points", got == want,
              f"{[len(v) for v in got.values()]} rows")
    else:
        ok = True
        for r in wb["RockTypes"].iter_rows(min_row=2, values_only=True):
            if not r or not r[0]:
                continue
            s, swc, sorw = r[0], r[4], r[5]
            sw = [x[0] for x in got[s]]
            kro0 = [x for x in got[s] if abs(x[0] - (1 - sorw)) < 1e-6]
            ok &= bool(sw) and abs(sw[0] - swc) < 1e-6 and bool(kro0) and kro0[0][2] == 0
        check(f"{name}: consumed: SWOF per SATNUM from the Corey end points (Swc, Sorw)", ok,
              f"{[len(v) for v in got.values()]} rows")
    eq = con.execute("SELECT eqlnum, datum_depth, datum_pressure, owc_depth, goc_depth FROM contacts "
                     "WHERE version_id = ?", (vid,)).fetchall()
    check(f"{name}: consumed: EQUIL is Norne's EQLNUM 1", [tuple(e) for e in eq] == [(1, *contacts(1).values())],
          str([tuple(e) for e in eq]))
    spec_assum = json.loads(con.execute("SELECT assumptions_json FROM res_model_versions WHERE id = ?",
                                        (vid,)).fetchone()[0] or "[]")
    said = "\n".join(map(str, spec_assum))
    invented = [w for w in ("defaults used", "assumed contacts", "default datum") if w in said]
    check(f"{name}: assumptions invent nothing the source gave", not invented, "; ".join(invented))
    pc_said = "capillary" in said.lower() or "pcow" in said.lower() or "pc " in said.lower()
    check(f"{name}: assumptions say the capillary pressure wasn't given (blank in the workbook)",
          kind == "corey" or pc_said, "no mention" if not pc_said else "")


def gaps(cfg, con) -> None:
    """A workbook gap is reported, not filled in: no unit system; Sw not increasing."""
    from openpyxl import load_workbook
    from arsnt.res.scal_excel import read_scal
    print("\n== workbook gaps")
    tmp = Path(cfg.file_store) / "gap-workbooks"
    tmp.mkdir(parents=True, exist_ok=True)
    for what, edit, want in (
            ("no unit system", lambda wb: [r[1].__setattr__("value", None) for r in wb["Info"].iter_rows(min_row=2)
                                           if r[0].value == "unit_system"], "unit_system"),
            ("Sw not increasing", lambda wb: wb["SWOF"].cell(row=3, column=2).__setattr__("value", 0.20),
             "Sw must increase")):
        p = tmp / f"{what}.xlsx"
        shutil.copy(WORKBOOKS["measured"], p)
        wb = load_workbook(p)
        edit(wb)
        wb.save(p)
        _, _, g = read_scal(p)
        req = [x["message"] for x in g if x["severity"] == "required"]
        check(f"workbook gap: {what} is a required gap", any(want in x or want == x for x in req)
              or any(want in str(x) for x in g if x["severity"] == "required"), "; ".join(req)[:160])


def per_eqlnum(cfg, con) -> None:
    """Norne's five EQUIL regions as a contacts list in the geo spec (#102), on the carrier's five layers (EQLNUM by
    layer, 1..5), with the Corey workbook: stored, read back and built as EQUIL per EQLNUM."""
    print("\n== contacts per EQLNUM (Norne's five)")
    name = "SCAL_EQLNUM"
    folder = Path(call(cfg, "deck", "init_study", name=name, requirement="#58: contacts per EQLNUM")["study"]["folder"])
    many = [dict(contacts(e[0]), eqlnum=e[0]) for e in NORNE_EQUIL]
    inbox(folder / "inbox", WORKBOOKS["corey"], many,
          {"EQLNUM": {"by": "layer", "values": {str(k): k for k in range(1, 6)}}})
    call(cfg, "data", "start_task", name=name)
    try:
        m = call(cfg, "data", "load_study_data", name=name)
    except Exception as e:                       # noqa: BLE001
        check(f"{name}: the data manager stores the 5 contacts", False, f"{type(e).__name__}: {str(e)[:140]}")
        return
    sid = con.execute("SELECT id FROM studies WHERE name = ?", (name,)).fetchone()[0]
    stored = [tuple(r) for r in con.execute("SELECT eqlnum, datum_depth, datum_pressure, owc_depth, goc_depth "
                                            "FROM data_contacts WHERE study_id = ? ORDER BY eqlnum", (sid,))]
    want = [(e[0], *e[1:5]) for e in NORNE_EQUIL]
    check(f"{name}: the data manager stores the 5 contacts", stored == want, f"{len(stored)} stored")
    back = call(cfg, "res", "study_data_rows", name=name, dataset="contacts")["rows"]
    check(f"{name}: read back: the 5 contacts per EQLNUM, with their source",
          [(r["eqlnum"], *(r[k] for k in KEYS)) for r in back] == want and all(r["source"] for r in back),
          f"{len(back)} row(s)")
    req = [i["message"] for i in m["issues"] if i["modeler"] == "res" and i["severity"] in ("required", "decision")]
    check(f"{name}: res is ready", m["ready"]["res"] and not req, "; ".join(req)[:160])
    from arsnt.cli import _study_build
    from arsnt.data import store
    from arsnt.res.pipeline import build_res_model
    r = _study_build(cfg, con, "geo", name)
    if not check(f"{name}: geo model built (the carrier)", r.get("ok"), r.get("status") or r.get("message", "")[:120]):
        return
    try:
        r = build_res_model(cfg, spec=store.res_spec(con, name), name=f"{name}_Res",
                            geo_version_id=int(r["version_id"]), description=f"study {name}",
                            data_source={"study": name}, source_file_ids=store.source_file_ids(con, name, store.FOR["res"]))
    except Exception as e:                      # noqa: BLE001
        r = {"ok": False, "message": f"{type(e).__name__}: {e}"}
    if not check(f"{name}: res model built with 5 equilibration regions", r.get("ok"),
                 (r.get("spoken_summary") or r.get("message") or r.get("status") or "")[:150]):
        return
    eq = [tuple(e) for e in con.execute("SELECT eqlnum, datum_depth, datum_pressure, owc_depth, goc_depth FROM "
                                         "contacts WHERE version_id = ? ORDER BY eqlnum", (r["version_id"],))]
    check(f"{name}: consumed: EQUIL per EQLNUM is Norne's five", eq == want, str(eq)[:150])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path,
                    default=Path.home() / "arsnt-testing" / f"scal-contacts-{time.strftime('%Y%m%d-%H%M%S')}")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    for k, p in WORKBOOKS.items():
        if not p.is_file():
            sys.exit(f"{p} is missing (the {k} workbook: arsnt samples fetch scal-31-2-5 --derive)")
    ws = a.ws.expanduser()
    if ws.exists():
        sys.exit(f"{ws} exists: pick a new --ws")
    subprocess.run([ARSNT, "setup", str(ws)], check=True, capture_output=True)
    toml = ws / "arsnt.toml"
    toml.write_text(toml.read_text().replace("auto_approve = false", "auto_approve = true"))
    os.environ["ARSNT_CONFIG"] = str(toml)
    from arsnt.core import config, db
    cfg = config.load()
    con = db.connect(cfg.database)
    for kind, p in WORKBOOKS.items():
        one_workbook(cfg, con, kind, p)
    hand = completed_by_hand(WORKBOOKS["measured"], WORKBOOKS["corey"],
                             Path(cfg.file_store) / "SCAL 31-2-5 measured, SGOF completed by hand.xlsx")
    one_workbook(cfg, con, "measured_by_hand", hand)
    gaps(cfg, con)
    per_eqlnum(cfg, con)
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; workspace {ws}")
    if failed:
        print("FAIL SCAL and contacts:\n  " + "\n  ".join(failed))
        return 1
    if not a.keep:
        shutil.rmtree(ws, ignore_errors=True)
    print("PASS SCAL and contacts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
