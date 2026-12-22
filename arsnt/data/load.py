"""Data manager: file everything in a study's inbox, convert the tabular data into the study data tables, catalog
the rest, check the two together, and say what is missing.

    <study>/inbox/**   anything the engineer drops: lab report workbooks, LAS logs, tops and well tables (CSV or
                       Excel, any sheet), Volve production data, a geo.json grid spec, SEG-Y, surfaces, PDFs ...

           │  arsnt data load <study>
           ▼
    <study>/data/<category>/...   every recognised file as it came (logs/, seismic/, surfaces/, grids/,
                                  documents/, images/, tables/, pvt/, specs/): the originals other software opens
    data_files                    their catalog: format, path, checksum, well, metadata
    data_log_curves               each LAS curve: unit, depth range, samples, min / mean / max (samples stay in the file)
    data_sources                       every file (and sheet) the tables came from, with its row count
    data_pvt_samples / _composition / _tests      the lab report(s): fluid modeler
    data_tops                                     tops picks: geo modeler
    data_contacts, data_geo_spec                  contacts and the grid spec (engineer's choices): res and geo modelers
    data_scal                                     the SCAL workbook's rock types (arsnt res template): res modeler
    data_wells, data_surveys, data_perforations,  well modeler (and geo, for the surveys)
    data_controls, data_production
    data_issues                        what is still missing or doubtful, per modeler

Files are recognised by their content, not their names. Column names are matched case-insensitively with common
variants (WELL / WELLNAME, EASTING / X, TVDSS / TVD, MD_TOP / TOP_MD ...). A load replaces the study's rows, so
it can be re-run whenever the inbox changes. The loaded data is then read back the way each modeler reads it
(arsnt.data.store), so 'ready' means the modeler will accept it. Nothing is invented: a missing item is
recorded as an issue for the data manager to chase, never filled in. Checks that need both the tables and the
files (arsnt.data.checks) run last.
"""
from __future__ import annotations

import json
import math
import re
import shutil
from pathlib import Path

import pandas as pd

from ..core import files as filesmod
from ..core import studies
from . import formats

# canonical column -> accepted variants (lower case, spaces/dashes as underscores)
SYN = {
    "well_name": ["well_name", "well", "wellname", "wellbore", "well_bore", "uwi", "borehole", "well_identifier",
                  "wellbore_name"],
    "surface": ["surface", "horizon", "marker", "top_name", "formation", "pick"],
    "x": ["x", "easting", "utm_x", "x_coord", "xcoord", "east"],
    "y": ["y", "northing", "utm_y", "y_coord", "ycoord", "north"],
    "tvd": ["tvd", "tvdss", "tvd_m", "z", "depth_tvd"],
    "md": ["md", "measured_depth", "md_m", "depth_md", "depth"],
    "inc": ["inc", "incl", "inclination", "dev"],
    "azi": ["azi", "azim", "azimuth"],
    "type": ["type", "well_type", "purpose"],
    "phase": ["phase", "preferred_phase", "fluid"],
    "ref_depth": ["ref_depth", "datum", "datum_depth", "bhp_depth"],
    "kb": ["kb", "rkb", "kb_m", "kb_(m)", "rkb_(m)", "kb_elevation", "rkb_elevation", "kelly_bushing", "datum_elevation",
           "rte", "rt_elevation"],     # the rig floor above sea level (#119)
    "date": ["date", "event_date", "start_date", "dateprd", "month", "period", "production_month", "prod_month",
             "report_date"],
    "top_md": ["top_md", "md_top", "perf_top", "top_perf", "from_md", "md_from"],
    "bottom_md": ["bottom_md", "md_bottom", "base_md", "perf_bottom", "bottom_perf", "to_md", "md_to"],
    "control": ["control", "mode", "control_mode"],
    "rate": ["rate", "target_rate", "target"],
    "bhp": ["bhp", "bhp_limit", "min_bhp", "max_bhp"],
    "oil": ["oil", "oil_vol", "oil_rate", "qo"], "water": ["water", "water_vol", "water_rate", "qw"],
    "gas": ["gas", "gas_vol", "gas_rate", "qg"], "water_inj": ["water_inj", "wi", "winj", "water_injected"],
    "gas_inj": ["gas_inj", "gi", "ginj", "gas_injected"],
    "hours": ["hours", "hours_on", "producing_hours", "on_stream_hours", "hrs"],
    "days_on": ["days_on", "producing_days", "days_online", "on_stream_days", "days_producing", "prod_days"],  # x 24 h
}
# a unit after the name: "Oil (Sm3)", "Gas [Sm3]", or a known unit after an underscore, "oil_sm3" (#123)
UNITS = {"sm3", "m3", "stb", "bbl", "scf", "mscf", "mmscf", "sm3/d", "m3/d", "stb/d", "bbl/d", "scf/d", "mscf/d", "bar",
         "bara", "barg", "barsa", "psi", "psia", "psig", "m", "ft", "days", "d", "h", "hr", "hrs", "%"}
ROLES = [   # checked in this order: the first role whose columns a table has wins
    ("tops", {"well_name", "surface", "x", "y", "tvd"}),
    ("perforations", {"well_name", "date", "top_md", "bottom_md"}),
    ("controls", {"well_name", "date", "control"}),
    ("surveys", {"well_name", "md"}),
    ("wells", {"well_name", "type", "phase"}),
    ("history", {"well_name", "date"}),
    ("wells", {"well_name", "x", "y"}),     # a wellhead list: positions, type and phase only if completed (#118)
]
GEO_SPEC_KEYS = ("surfaces", "layers", "areal")    # required; optional: horizons, petro, curves, contacts,
# scal, rock, regions, aquifers, units (#156), tie_surveys_to_tops (#156)
CONTACT_KEYS = ("datum_depth", "datum_pressure", "owc_depth", "goc_depth")
from ..geo.build import CURVES as _CURVES   # the mnemonics the geo modeler takes, so the two agree
POROSITY, PERMEABILITY, SHALE = set(_CURVES["phi"]), set(_CURVES["perm"]), set(_CURVES["vsh"])
# dataset -> (table, file kind, columns written)
DATASETS = {
    "tops": ("data_tops", "tops", ["well_name", "surface", "x", "y", "tvd", "md"]),
    "wells": ("data_wells", "other_input",
              ["well_name", "well_type", "phase", "group_name", "x", "y", "ref_depth", "i", "j", "kb"]),
    "surveys": ("data_surveys", "deviation_survey", ["well_name", "md", "x", "y", "tvd", "inc", "azi", "x0", "y0"]),
    "perforations": ("data_perforations", "other_input",
                     ["well_name", "date", "top_md", "bottom_md", "state", "skin", "diameter"]),
    "controls": ("data_controls", "other_input", ["well_name", "date", "control", "rate", "bhp"]),
    "history": ("data_production", "production_data",
                ["well_name", "date", "oil", "water", "gas", "water_inj", "gas_inj", "bhp", "thp", "hours"]),
}
STUDY_TABLES = ["data_issues", "data_scal", "data_geo_spec", "data_contacts", "data_pvt_samples", "data_production",
                "data_controls", "data_perforations", "data_log_curves", "data_surveys", "data_tops", "data_wells",
                "data_sources", "data_deck_rows", "data_deck", "data_files"]


def _norm(c) -> str:
    return str(c).strip().lower().replace(" ", "_").replace("-", "_")


def _unit(n: str) -> tuple[str, str | None]:
    """A normalised column name -> (the name without its unit, the unit): 'oil_(sm3)' -> ('oil', 'sm3')."""
    m = re.search(r"_*[(\[]([^)\]]*)[)\]]$", n)
    if m and n[:m.start()]:
        return n[:m.start()], m.group(1).strip() or None
    head, _, tail = n.rpartition("_")
    return (head, tail) if head and tail in UNITS else (n, None)


def canonical(df: pd.DataFrame) -> pd.DataFrame:
    """Rename variant column names to the modelers' names; unknown columns are kept as they are. A name that matches
    only without its unit ("Oil (Sm3)") is taken too, and the unit kept in attrs["units"] (#123)."""
    rename, taken, units, twice = {}, set(), {}, []
    for col in df.columns:
        n = _norm(col)
        base, unit = _unit(n)
        m = re.search(r"[(\[]([^)\]]*)[)\]]\s*$", str(col))      # the unit as written: "Sm3", not "sm3"
        unit = m.group(1).strip() if unit and m else unit
        for name, u in ((n, unit), (base, unit)):
            canon = next((c for c, variants in SYN.items() if name in variants and c not in taken), None)
            if canon:
                rename[col] = canon
                taken.add(canon)
                if u:
                    units[canon] = u
                break
        else:
            again = next((x for x in (n, base) if x in taken), None)   # a name already given to another column
            if again:     # a second column for one already taken (Petrel's TVD after its Z): kept, not used (#156)
                twice.append((str(col), again))
                n = f"{n}_not_used"
            rename[col] = n
    out = df.rename(columns=rename)
    out.attrs["from"] = {v: str(k) for k, v in rename.items()}     # canonical -> the column as it came
    out.attrs["units"] = units
    out.attrs["twice"] = [f"{c} is not used: {out.attrs['from'][canon]} is read as {canon}" for c, canon in twice]
    return out


def _closest(df: pd.DataFrame) -> str:
    """For a table no role takes: the role it comes closest to, and the columns that role still needs."""
    cols = set(df.columns)
    role, need = max(ROLES, key=lambda r: (len(r[1] & cols), -len(r[1])))
    return f"closest to {role}, which needs {', '.join(sorted(need - cols))}"


def _role(df: pd.DataFrame) -> str | None:
    cols = set(df.columns)
    if {"dateprd", "npd_well_bore_name"} <= {_norm(c) for c in df.columns}:
        return "volve"
    for role, need in ROLES:
        if need <= cols:
            if role == "surveys" and not ({"x", "y", "tvd"} <= cols or {"inc", "azi"} <= cols):
                continue
            if role == "history" and not cols & {"oil", "water", "gas", "water_inj"}:
                continue
            return role
    return None


def _tables(path: Path) -> list[tuple[str, pd.DataFrame]]:
    """(label, raw table) for a CSV or every sheet of a workbook."""
    if path.suffix.lower() == ".csv":
        return [(path.name, pd.read_csv(path))]
    sheets = pd.read_excel(path, sheet_name=None)
    return [(f"{path.name}[{s}]", df) for s, df in sheets.items() if not df.empty]


def _lab_report(path: Path):
    """(fluid_input, gaps) if the workbook is a lab report in the template format, else None."""
    from ..fluid.excel import read_lab_report
    try:
        fi, gaps = read_lab_report(path)
    except Exception:  # noqa: BLE001  (not a workbook the fluid reader understands)
        return None
    if any("missing sheets" in g["message"] for g in gaps):
        return None
    return fi, gaps


_VSP = re.compile(r"vsp|checkshot", re.I)


def survey_inbox(inbox: Path) -> dict:
    """Classify every file in the inbox (recursively). Nothing is written."""
    found = {"lab_reports": [], "scal": [], "las": [], "tables": {}, "volve": [], "geo_spec": [], "decks": [],
             "files": [], "other": [], "provenance": []}
    for p in filesmod.walk_files(inbox):            # linked folders too (Windows exports under /mnt/c, #141)
        suf = p.suffix.lower()
        fmt = formats.format_of(p)
        if suf == ".las" and _VSP.search(str(p.relative_to(inbox))):
            found["files"].append((p, formats.BY_NAME["vsp_las"]))
        elif suf == ".las":
            found["las"].append(p)
        elif fmt:
            found["files"].append((p, fmt))
        elif suf == ".json":
            try:
                spec = json.loads(p.read_text())
            except ValueError:
                spec = None
            if _is_provenance(p, spec):                 # a Remaster dataset's record (#389)
                found["provenance"].append(p)
            else:   # a geo spec: the grid's surfaces, or only the contacts beside a grid imported whole (#391)
                is_spec = isinstance(spec, dict) and ("surfaces" in spec or "contacts" in spec)
                (found["geo_spec"] if is_spec else found["other"]).append(p)
        elif suf == ".data":
            found["decks"].append(p)
        elif suf in (".xlsx", ".xlsm", ".xls", ".csv"):
            if suf != ".csv":
                from ..fluid.excel import is_template_example
                from ..res.scal_excel import is_scal_workbook
                if is_template_example(p):              # demo values, never a study's data (#252)
                    found.setdefault("examples", []).append((p, "res" if is_scal_workbook(p) else "fluid"))
                    continue
                if is_scal_workbook(p):
                    found["scal"].append(p)
                    continue
                lab = _lab_report(p)
                if lab is not None:
                    found["lab_reports"].append((p, *lab))
                    continue
            try:
                tables = _tables(p)
            except Exception as e:  # noqa: BLE001
                found["other"].append(p)
                found.setdefault("unreadable", []).append(f"{p.name}: {e}")
                continue
            hit, near = False, None
            for label, raw in tables:
                if _role(raw) == "volve":
                    found["volve"].append(p)
                    hit = True
                    break
                role = _role(canonical(raw))
                if role:
                    found["tables"].setdefault(role, []).append((p, label, canonical(raw)))
                    hit = True
                elif near is None:
                    near = (label, list(map(str, raw.columns)), _closest(canonical(raw)))
            if not hit:
                found["other"].append(p)
                if near:     # say what the table lacked, rather than only that it wasn't recognised (#123)
                    found.setdefault("unmatched", []).append(
                        f"{near[0]}: not recognised as a table (columns {', '.join(near[1][:10])}): {near[2]}")
        elif suf == ".xml" and _edm(p, found):
            continue
        elif suf == ".dat" and _openworks(p, found):
            continue
        elif suf == ".dat" and (fmt := _interpretation(p)):
            found["files"].append((p, fmt))
        else:
            found["other"].append(p)
    return found


def _is_provenance(p: Path, spec) -> bool:
    """A Remaster dataset's PROVENANCE.json (arsnt/remaster_datasets.py): the files beside it, and where they came
    from."""
    return (p.name == "PROVENANCE.json" and isinstance(spec, dict) and {"dataset", "status", "source", "files"} <= set(spec)
            and isinstance(spec["files"], dict))


def _load_provenance(L: "_Loader", f: dict) -> None:
    """A dataset copied from a Remaster: its PROVENANCE.json is filed, and each file it lists carries the record in
    the catalog (dataset, status, source deck and SHA-256, derivation), so the study knows those files were
    reconstructed from a deck, not measured, after the Remaster is gone (#389). A listed file that isn't the one the
    Remaster wrote (another SHA-256), or isn't there, is said."""
    for p in f["provenance"]:
        prov = json.loads(p.read_text())
        rec = {k: prov.get(k) for k in ("dataset", "status", "source", "unit_system", "derivation", "depends_on")}
        pf = L.filed(p, "provenance", "other_input", "provenance", meta=rec)
        rec["provenance_file"] = L.rel(p)
        rec["provenance_data_file_id"] = pf["data_file_id"]
        src = prov.get("source") or {}
        said = []
        for name, want in prov["files"].items():
            q = p.parent / name
            if not q.is_file():
                L.issue("data", "warning", L.rel(p), f"{L.rel(p)} lists {name}, which isn't beside it: copy the "
                                                     f"dataset's folder whole")
                continue
            if filesmod.sha256_of(q) != (want or {}).get("sha256"):
                L.issue("data", "warning", L.rel(q), f"{L.rel(q)} isn't the file the Remaster wrote (SHA-256 "
                                                     f"differs from {L.rel(p)}): it was changed after the copy")
            hit = L._filed.get(q)
            if hit is None:
                continue
            row = L.con.execute("SELECT meta_json FROM data_files WHERE id = ?", (hit["data_file_id"],)).fetchone()
            meta = json.loads(row[0]) if row and row[0] else {}
            meta["provenance"] = rec
            L.con.execute("UPDATE data_files SET meta_json = ? WHERE id = ?",
                          (json.dumps(meta, default=str), hit["data_file_id"]))
            said.append(name)
        if said:
            L.issue("data", "warning", L.rel(p.parent),
                    f"{', '.join(L.rel(p.parent / n) for n in said)}: {prov['dataset']} {prov['status']} "
                    f"({src.get('name')}, sha256 {(src.get('sha256') or '')[:12]}); recorded with each file")


def _edm(p: Path, found: dict) -> bool:
    """A Landmark EDM export (Volve's well technical data): its wellbores as a wells table, their definitive surveys
    as a surveys table (#192)."""
    from . import edm
    try:
        if not edm.is_edm(p):
            return False
        r = edm.read_edm(p)
    except Exception as e:  # noqa: BLE001  (said, and left in the inbox)
        found.setdefault("unreadable", []).append(f"{p.name}: an EDM export, but {e}")
        return False
    found_ = ", ".join(f"{n} {k}" for k, n in r["counts"].items())
    w, notes = r["wells"], r["notes"]
    said = ("; ".join(notes[:3]) + (f"; and {len(notes) - 3} more" if len(notes) > 3 else "")
            + (f"; it also holds {found_}: not used yet" if found_ else "")).strip("; ")
    if said:
        found.setdefault("read_notes", []).append(("well", p.name, f"{p.name}: {said}"))
    w.attrs["units"] = {"x": f"m ({r['crs']})", "kb": "m above sea level"}
    found["tables"].setdefault("wells", []).append((p, f"{p.name} (EDM wellbores)", w))
    if not r["surveys"].empty:
        sv = r["surveys"]
        sv.attrs["units"] = {"md": "m", "tvd": "m (TVDSS)"}
        found["tables"].setdefault("surveys", []).append((p, f"{p.name} (EDM definitive surveys)", sv))
    return True


def _interpretation(p: Path):
    """An OpenWorks horizon, fault sticks or fault polygons export: the format it is filed as (#191)."""
    from . import horizons
    for test, name in ((horizons.is_horizon, "ow_horizon"), (horizons.is_fault_polygons, "ow_fault_polygons"),
                       (horizons.is_fault_sticks, "ow_fault_sticks")):
        try:
            if test(p):
                return formats.BY_NAME[name]
        except Exception:  # noqa: BLE001  (not this format)
            continue
    return None


def _openworks(p: Path, found: dict) -> bool:
    """An OpenWorks well picks or perforations export (Volve's): read as a tops or perforations table (#189, #190)."""
    from . import openworks
    try:
        if openworks.is_picks(p):
            found["tables"].setdefault("tops", []).append((p, f"{p.name} (OpenWorks well picks)",
                                                           openworks.read_picks(p)))
        elif openworks.is_perforations(p):
            found["tables"].setdefault("perforations", []).append((p, f"{p.name} (OpenWorks perforations)",
                                                                   openworks.read_perforations(p)))
        else:
            return False
    except Exception as e:  # noqa: BLE001  (said, and left in the inbox)
        found.setdefault("unreadable", []).append(f"{p.name}: looks like an OpenWorks export, but {e}")
        return False
    return True


def _notes(L: "_Loader", modeler: str, label: str, df: pd.DataFrame) -> None:
    """What a reader left out of a table (df.attrs['notes']), said once per file."""
    for t in df.attrs.get("twice") or []:
        L.issue(modeler, "warning", label, f"{label}: {t}")
    notes = df.attrs.get("notes") or []
    if notes:
        more = f"; and {len(notes) - 3} more" if len(notes) > 3 else ""
        L.issue(modeler, "warning", label, f"{label}: {len(notes)} row(s) left out or changed: "
                                           f"{'; '.join(notes[:3])}{more}")


def _val(v):
    """A table cell as SQLite takes it: NaN -> NULL, timestamps -> ISO date, numpy -> Python."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, pd.Timestamp):
        return v.date().isoformat()
    if hasattr(v, "item"):
        v = v.item()
        if isinstance(v, float) and math.isnan(v):
            return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def _dates(s: pd.Series) -> pd.Series:
    d = pd.to_datetime(s)
    return d.dt.date.astype(str).where(d.notna(), None)      # no date stays empty, not 'NaT' (#190)


_NO_PREFIX = re.compile(r"^NO[\s_]+(?=\d+/\d+)", re.I)


def well_name(name) -> str:
    """A well name as the study keeps it: the country prefix of Norwegian well names dropped, 'NO 15/9-F-12' and
    'NO_15/9-F-12' are 15/9-F-12 (#187)."""
    return _NO_PREFIX.sub("", str(name).strip())


class _Loader:
    def __init__(self, con, study: dict, inbox: Path, write: bool):
        self.con, self.sid, self.inbox, self.write = con, study["id"], inbox, write
        self.name = study["name"]
        self.unit_system = (study["spec"].get("unit_system") or "METRIC").upper()   # of data that says no unit (#156)
        self.store = Path(study["folder"]) / "data"
        self.issues: list[dict] = []
        self._filed: dict[Path, dict] = {}
        self._renamed: dict[str, str] = {}
        self.spec = study["spec"]
        self.keep = studies.well_selection(study["spec"])      # the study's wells, None for all (#232)
        self.left_out: set[str] = set()

    def selected(self, df: pd.DataFrame, where: str) -> pd.DataFrame:
        """A well table's rows of the study's wells (#232); the rows of other wells are left out, said per file."""
        if self.keep is None or df.empty:
            return df
        mask = df["well_name"].map(self.keep).astype(bool)
        if mask.all():
            return df
        out = sorted(set(df.loc[~mask, "well_name"]))
        self.left_out.update(out)
        more = f" and {len(out) - 8} more" if len(out) > 8 else ""
        self.issue("well", "warning", where, f"{where}: {int((~mask).sum())} row(s) of {len(out)} well(s) not among "
                                             f"the study's wells left out: {', '.join(out[:8])}{more}")
        return df[mask]

    def wells(self, names: pd.Series, where: str) -> pd.Series:
        """Well names without the NO prefix; each name changed is said once (#187)."""
        names = names.astype(str).str.strip()
        out = names.map(well_name)
        new = [(a, b) for a, b in sorted(set(zip(names, out))) if a != b and a not in self._renamed]
        self._renamed.update(new)
        if new:     # once per file, not once per well: a field's picks rename dozens (#156)
            more = f" and {len(new) - 4} more" if len(new) > 4 else ""
            self.issue("data", "warning", where, f"{where}: {len(new)} well name(s) read without the NO prefix: "
                                                 f"{', '.join(f'{a} is read as {b}' for a, b in new[:4])}{more}")
        return out

    def filed(self, p: Path, category: str, kind: str, fmt: str, well: str | None = None,
              meta: dict | None = None) -> dict:
        """File the original under <study>/data/<category>/ (as it came) and catalog it; once per file.
        In a check only (write=False) nothing is copied: the inbox file is catalogued, and rolled back."""
        p = Path(p)
        if p in self._filed:
            return self._filed[p]
        dest = self.store / category / self.rel(p)
        if self.write:
            if not dest.exists() or filesmod.sha256_of(dest) != filesmod.sha256_of(p):
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
        else:
            dest = p
        fid = filesmod.register_file(self.con, dest, kind)
        st = dest.stat()
        sha = self.con.execute("SELECT sha256 FROM files WHERE id = ?", (fid,)).fetchone()[0]
        did = self.con.execute(
            "INSERT INTO data_files(study_id, file_id, format, category, path, original, well_name, sha256, "
            "size_bytes, mtime, meta_json) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (self.sid, fid, fmt, category, str(dest), self.rel(p), well, sha, st.st_size, st.st_mtime,
             json.dumps(meta, default=str) if meta else None)).lastrowid
        self._filed[p] = {"data_file_id": did, "file_id": fid, "path": dest}
        return self._filed[p]

    def issue(self, modeler, severity, item, message):
        i = {"modeler": modeler, "severity": severity, "item": item, "message": message}
        if i not in self.issues:                 # once: a reader may say the same of each row
            self.issues.append(i)

    def source(self, dataset: str, path: Path, label: str, kind: str, rows: int | None = None) -> int:
        """A dataset converted into tables, from a filed original (one per file and sheet)."""
        category, fmt = {"pvt": ("pvt", "lab_report"), "geo_spec": ("specs", "json"),
                         "scal": ("scal", "scal_workbook")}.get(dataset, ("tables", "table"))
        f = self.filed(path, category, kind, fmt)
        return self.con.execute("INSERT INTO data_sources(study_id, file_id, path, label, dataset, rows) "
                                "VALUES (?,?,?,?,?,?)",
                                (self.sid, f["file_id"], str(f["path"]), label, dataset, rows)).lastrowid

    def metric(self, modeler: str, df: pd.DataFrame, where: str, phases: dict | None = None) -> pd.DataFrame | None:
        """The table in METRIC, what was converted said; None (and said) when a unit can't be converted (#156)."""
        from .units import to_metric
        out, notes, problems = to_metric(df, self.unit_system, where, phases)
        for n in notes:
            self.issue(modeler, "warning", where, n)
        for m in problems:
            self.issue(modeler, "required", where, m)
        return None if problems else out

    def rel(self, p: Path) -> str:
        try:
            return str(Path(p).relative_to(self.inbox))
        except ValueError:
            return str(p)

    def insert(self, table: str, cols: list[str], df: pd.DataFrame, source_id: int, replace: bool = False) -> int:
        df = df[[c for c in cols if c in df.columns]]
        names = ["study_id", "source_id", *df.columns]
        sql = f"INSERT {'OR REPLACE ' if replace else ''}INTO {table}({', '.join(names)}) VALUES ({', '.join('?' * len(names))})"
        rows = [(self.sid, source_id, *(_val(v) for v in r)) for r in df.itertuples(index=False, name=None)]
        self.con.executemany(sql, rows)
        return len(rows)


def _elevation(L: "_Loader", modeler: str, df: pd.DataFrame, z: str, label: str) -> pd.DataFrame | None:
    """A Z column read as tvd: negative throughout, it is an elevation (as the FactPages and Petrel give it), read as TVDSS
    positive down and said (#109, #156); with both signs it is refused (None)."""
    if _norm(_unit(_norm(z))[0]) != "z" or "tvd" not in df or not df["tvd"].notna().any():
        return df
    t = pd.to_numeric(df["tvd"], errors="coerce")
    if (t <= 0).all():
        L.issue(modeler, "warning", label, f"{label}: {z} is negative throughout, an elevation: read as TVDSS "
                                           f"positive down (tvd = -{z})")
        return df.assign(tvd=-t)
    if (t < 0).any():
        L.issue(modeler, "required", label, f"{label}: {z} has both signs, so it is neither an elevation nor a "
                                            "depth: give tvd (TVDSS, positive down)")
        return None
    return df


def _well_table(role: str, df: pd.DataFrame, L: "_Loader | None" = None, where: str = "") -> pd.DataFrame:
    """A canonical table -> the columns of its data_* table."""
    df = df.copy()
    df["well_name"] = L.wells(df["well_name"], where) if L else df["well_name"].astype(str).str.strip().map(well_name)
    if role == "wells":
        df = df.rename(columns={"type": "well_type", "group": "group_name"})
        for c in ("well_type", "phase"):    # a wellhead list may have neither (#118)
            df[c] = (df[c].where(df[c].notna()).astype(object).map(lambda v: str(v).strip().upper() if pd.notna(v)
                                                                   else None) if c in df else None)
    if "date" in df.columns:
        df["date"] = _dates(df["date"])
    if "days_on" in df.columns and ("hours" not in df.columns or df["hours"].isna().all()):
        df["hours"] = pd.to_numeric(df["days_on"], errors="coerce") * 24.0    # producing days -> hours (#123)
    if role == "controls":
        df["control"] = df["control"].astype(str).str.strip().str.upper()
    return df


def load(con, name: str, *, write: bool = True, geo_spec: dict | None = None) -> dict:
    """Convert the study's inbox into its data tables and check them with the modelers' readers.
    write=False only reports (arsnt data check): everything is rolled back. Returns the summary."""
    st = studies._study(con, name)
    inbox = Path(st["folder"]) / "inbox"
    from . import deck_extract
    pkgs = deck_extract.find(inbox)
    if pkgs:        # a deck's data exported from another study (#329): loaded as that deck, alone
        return deck_extract.load_inbox(con, name, inbox, pkgs, write=write)
    geo_spec = geo_spec if geo_spec is not None else st["spec"].get("geo")
    f = survey_inbox(inbox)
    L = _Loader(con, st, inbox, write)
    con.execute("BEGIN IMMEDIATE")
    try:
        for t in STUDY_TABLES:
            con.execute(f"DELETE FROM {t} WHERE study_id = ?", (st["id"],))
        _load_fluid(L, f)
        _load_geo(L, f, geo_spec)
        _load_res(L, f)
        _load_well(L, f)
        _tie_surveys(L)
        _load_files(L, f)
        _load_provenance(L, f)
        from .checks import run_checks
        for i in run_checks(con, st["id"]):
            L.issue(*i)
        for p in f["decks"]:
            L.issue("data", "warning", L.rel(p), f"{L.rel(p)} is a deck: to rebuild the study from it, load it with "
                                                 f"arsnt data from-deck {name} {L.rel(p)} (it replaces this data)")
        for u in f.get("unreadable", []):
            L.issue("data", "warning", "unreadable", u)
        for p, modeler in f.get("examples", []):
            kind = "SCAL" if modeler == "res" else "PVT lab"
            L.issue(modeler, "required", L.rel(p),
                    f"{L.rel(p)} is the template's example (made with --example): demo values, not measured, so it "
                    f"isn't loaded. Put the study's own {kind} report in the template, or ask the engineer for it.")
        for modeler, item, u in f.get("read_notes", []):     # what a reader left out of a file (#192)
            L.issue(modeler, "warning", item, u)
        for u in f.get("unmatched", []):
            L.issue("data", "warning", "not recognised", u)
        con.executemany("INSERT INTO data_issues(study_id, modeler, severity, item, message) VALUES (?,?,?,?,?)",
                        [(st["id"], i["modeler"], i["severity"], i["item"], i["message"]) for i in L.issues])
        from . import store
        summary = store.inventory(con, name)
        summary.update({"unrecognised": [L.rel(p) for p in f["other"]], "decks": [L.rel(p) for p in f["decks"]]})
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT" if write else "ROLLBACK")
    summary["loaded"] = write
    if write:
        studies._event(con, st["id"], "data", "loaded",
                       {k: v["rows"] for k, v in summary["datasets"].items() if v["rows"]}, "data")
    return summary


# ---------------------------------------------------------------- fluid
def _load_fluid(L: _Loader, f: dict) -> None:
    from ..fluid.excel import COMPONENT_NAMES
    lab = {v: k for k, v in COMPONENT_NAMES.items()}   # NeqSim name -> lab name
    if not f["lab_reports"]:
        L.issue("fluid", "required", "lab report",
                "no PVT lab report workbook in the template format (arsnt fluid template lab.xlsx); "
                "a PDF report must be typed into the template")
        return
    if len(f["lab_reports"]) > 1:
        L.issue("fluid", "decision", "lab report",
                f"{len(f['lab_reports'])} lab reports: {', '.join(p.name for p, *_ in f['lab_reports'])}; "
                f"using {f['lab_reports'][0][0].name} - say which one if not")
    for n, (p, fi, gaps) in enumerate(f["lab_reports"]):
        src = L.source("pvt", p, L.rel(p), "lab_report")
        m = fi.get("measured") or {}
        sid = L.con.execute(
            "INSERT INTO data_pvt_samples(study_id, source_id, sample_name, temperature_c, psat_bar, unit_system, "
            "salinity_ppm, p_min_bar, p_max_bar, gor_sm3_sm3, bo_fb, api, selected) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (L.sid, src, fi.get("sample_name"), fi.get("temperature_c"), fi.get("psat_lab"), fi.get("unit_system"),
             fi.get("salinity_ppm"), fi.get("p_min"), fi.get("p_max"), m.get("measured_gor_sm3_sm3"),
             m.get("measured_bo_fb"), m.get("measured_api"), int(n == 0))).lastrowid
        comp = [(sid, lab.get(c, c), mol, None, None) for c, mol in (fi.get("composition") or {}).items()]
        comp += [(sid, r["name"], r["mol_percent"], r.get("mw_g_mol"), r.get("sg"))  # as the lab gave them
                 for r in fi.get("scn_fractions") or []]
        if fi.get("plus_fraction"):
            pf = fi["plus_fraction"]
            comp.append((sid, pf["name"] + "+", pf["mol_percent"], pf.get("mw_g_mol"), pf.get("sg")))
        L.con.executemany("INSERT INTO data_pvt_composition VALUES (?,?,?,?,?)", comp)
        tests = [(sid, "separator", i + 1, s["pressure"], s["temperature"], None, None, None, None, None)
                 for i, s in enumerate(fi.get("separator_stages") or [])]
        tests += [(sid, "cce", None, r["pressure"], None, r["relative_volume"], None, None, None, None)
                  for r in fi.get("cce") or []]
        tests += [(sid, "dl", None, r["pressure"], None, None, r["rs"], r["bo"], r["oil_density"], None)
                  for r in fi.get("dl") or []]
        tests += [(sid, "viscosity", None, r["pressure"], None, None, None, None, None, r["mu_o"])
                  for r in fi.get("viscosity") or []]
        L.con.executemany("INSERT INTO data_pvt_tests(sample_id, test, stage, pressure, temperature, "
                          "relative_volume, rs, bo, oil_density, mu_o) VALUES (?,?,?,?,?,?,?,?,?,?)", tests)
        L.con.execute("UPDATE data_sources SET rows = ? WHERE id = ?", (len(comp) + len(tests), src))
        if n == 0:
            for g in gaps:
                L.issue("fluid", "required" if g["severity"] == "required" else "warning", g["item"], g["message"])


# ---------------------------------------------------------------- geo
def _importable_grids(f: dict) -> list[Path]:
    """The inbox's grid files `study build geo --import` reads on their own: an EGRID, a RESQML package, or a GRDECL
    with COORD and ZCORN (one of DX/DY/DZ/TOPS isn't: arsnt geo build makes that grid)."""
    out = []
    for p, fmt in f["files"]:
        if fmt.name != "grid":
            continue
        suf = p.suffix.lower()
        if suf in (".egrid", ".epc") or (suf == ".grdecl" and _corner_point(p)):
            out.append(p)
    return out


def _corner_point(p: Path) -> bool:
    found = set()
    with open(p, errors="replace") as fh:
        for line in fh:
            k = line.split(None, 1)[0].upper() if line.strip() else ""
            if k in ("COORD", "ZCORN"):
                found.add(k)
                if len(found) == 2:
                    return True
    return False


def _load_geo(L: _Loader, f: dict, geo_spec: dict | None) -> None:
    """Geo's data. With a grid the import reads in the inbox, tops, logs and a geo spec aren't needed for geo: what
    they would have required is said as a warning, and the grid is named (#391). What other modelers take from the
    geo spec (res's contacts) is still required."""
    first = len(L.issues)
    _load_geo_inputs(L, f, geo_spec)
    grids = _importable_grids(f)
    if not grids:
        return
    names = ", ".join(L.rel(p) for p in grids)
    for i in L.issues[first:]:
        if i["modeler"] == "geo" and i["severity"] == "required":
            i["severity"] = "warning"
            i["message"] += f" (not needed for geo: its model can be imported from {names})"
    L.issue("geo", "warning", "grid", f"the geo model can be imported from {names}: arsnt study build geo "
                                      f"{L.name} --import. Tops, logs and a geo spec given are still checked")


def _load_geo_inputs(L: _Loader, f: dict, geo_spec: dict | None) -> None:
    tops = f["tables"].get("tops", [])
    surfaces: set[str] = set()
    if not tops:
        L.issue("geo", "required", "tops", "no tops table (columns well_name, surface, x, y, tvd)")
    seen = {}
    for p, label, df in tops:
        _notes(L, "geo", label, df)
        z = df.attrs.get("from", {}).get("tvd", "tvd")
        df = L.metric("geo", df[[c for c in DATASETS["tops"][2] if c in df]].copy(), label)
        if df is None:
            continue
        df = _elevation(L, "geo", df, z, label)
        if df is None:
            continue
        df["well_name"], df["surface"] = L.wells(df["well_name"], label), df["surface"].astype(str).str.strip()
        for key in zip(df["well_name"], df["surface"]):
            seen[key] = seen.get(key, 0) + 1
        src = L.source("tops", p, label, "tops", len(df))
        L.insert("data_tops", DATASETS["tops"][2], df, src, replace=True)   # a later pick replaces an earlier one
        surfaces |= set(df["surface"])
    dup = sum(n - 1 for n in seen.values() if n > 1)
    if dup:
        L.issue("geo", "warning", "tops", f"{dup} duplicate well/surface picks; the last one is kept")

    if not f["las"]:
        L.issue("geo", "required", "logs", "no LAS well logs (porosity, permeability, shale volume)")
    else:
        for p in f["las"]:
            try:
                meta = formats.las_inspect(p)
            except Exception as e:  # noqa: BLE001  (a broken LAS is reported, not loaded)
                L.issue("geo", "required", p.name, f"can't read this LAS file: {e}")
                continue
            _catalog_las(L, p, meta)
        _curves_per_well(L)
        _duplicate_curves(L)

    spec = geo_spec
    spec_src = None
    if spec is None and f["geo_spec"]:
        p = f["geo_spec"][0]
        spec = json.loads(p.read_text())
        spec_src = L.source("geo_spec", p, L.rel(p), "other_input", 1)
    if spec:
        from .units import spec_to_metric
        spec, notes = spec_to_metric(spec, L.unit_system)
        for n in notes:
            L.issue("geo", "warning", "grid spec", n)
    if not spec:
        L.issue("geo", "required", "grid spec",
                "no geo spec (geo.json: surfaces in order, layers per zone, areal grid x0/y0/dx/dy/nx/ny, contacts "
                "datum_depth/datum_pressure/owc_depth): the engineer gives the grid and contacts")
        L.issue("res", "required", "contacts", "no contacts (geo.json 'contacts': datum_depth, datum_pressure, "
                                               "owc_depth, goc_depth): the engineer gives them")
        return
    miss = [k for k in GEO_SPEC_KEYS if k not in spec]
    if miss:
        L.issue("geo", "required", "grid spec", f"geo spec lacks {', '.join(miss)}")
    if tops and "surfaces" in spec:
        unknown = sorted(set(spec["surfaces"]) - surfaces)
        if unknown:
            L.issue("geo", "required", "grid spec", f"surfaces with no tops picks: {', '.join(unknown)}")
    _load_contacts(L, spec.get("contacts"), spec_src)
    L.con.execute("INSERT INTO data_geo_spec(study_id, source_id, spec_json) VALUES (?,?,?)",
                  (L.sid, spec_src, json.dumps({k: v for k, v in spec.items() if k != "contacts"})))


def _load_contacts(L: _Loader, given, spec_src) -> None:
    """The geo spec's contacts: one set, or a list with one set per equilibration region (each with its `eqlnum`,
    else numbered in order) (#102). Each region needs datum_depth and datum_pressure; EQLNUM runs 1..n."""
    if not given:
        L.issue("res", "required", "contacts", "geo spec lacks contacts (datum_depth, datum_pressure, owc_depth, "
                                               "goc_depth): the res modeler needs them for the initial state")
        return
    sets = given if isinstance(given, list) else [given]
    if not all(isinstance(c, dict) for c in sets):
        L.issue("res", "required", "contacts", "contacts must be one set {datum_depth, datum_pressure, owc_depth, "
                                               "goc_depth} or a list of them, one per EQLNUM")
        return
    seen = []
    for n, c in enumerate(sets, start=1):
        e = c.get("eqlnum", n)
        if not isinstance(e, int) or isinstance(e, bool) or e < 1 or e in seen:
            L.issue("res", "required", "contacts", f"contacts: EQLNUM {e!r} is not a new whole number from 1")
            continue
        seen.append(e)
        L.con.execute("INSERT INTO data_contacts(study_id, eqlnum, source_id, datum_depth, datum_pressure, owc_depth, "
                      "goc_depth) VALUES (?,?,?,?,?,?,?)", (L.sid, e, spec_src, *(c.get(k) for k in CONTACT_KEYS)))
        if c.get("datum_depth") is None or c.get("datum_pressure") is None:
            L.issue("res", "required", "contacts", "contacts need datum_depth and datum_pressure"
                    + (f" (EQLNUM {e})" if len(sets) > 1 else ""))
    if seen and sorted(seen) != list(range(1, len(seen) + 1)):
        L.issue("res", "required", "contacts", f"contacts: EQLNUM must run 1..{len(seen)}; found {sorted(seen)}")


# ---------------------------------------------------------------- res (SCAL)
def _load_res(L: _Loader, f: dict) -> None:
    """The SCAL workbook into data_scal. Without one, the res modeler takes the geo spec's 'scal' or Corey defaults."""
    from ..res.lab_scal import read_lab
    from ..res.scal_excel import read_scal
    if not f["scal"]:
        return
    if len(f["scal"]) > 1:
        L.issue("res", "decision", "scal", f"{len(f['scal'])} SCAL workbooks: "
                f"{', '.join(L.rel(p) for p in f['scal'])}; using {L.rel(f['scal'][0])} - say which one if not")
    p = f["scal"][0]
    try:
        types, unit, gaps = read_scal(p)
        lab, lab_gaps = read_lab(p, unit, {t["satnum"] for t in types}) if types else (None, [])
        gaps = gaps + lab_gaps
    except Exception as e:  # noqa: BLE001
        L.issue("res", "required", L.rel(p), f"{L.rel(p)}: could not read the SCAL workbook ({e})")
        return
    for g in gaps:
        L.issue("res", "required" if g["severity"] == "required" else "warning", f"{L.rel(p)}: {g['item']}",
                f"{L.rel(p)}: {g['message']}")
    g = L.con.execute("SELECT spec_json FROM data_geo_spec WHERE study_id = ?", (L.sid,)).fetchone()
    if g and "scal" in json.loads(g[0]):
        L.issue("res", "warning", "scal", f"both geo.json and {L.rel(p)} give SCAL: the workbook is used")
    if unit == "FIELD" and types:    # Pc in psi -> bar: the models are METRIC (#156)
        from .units import scal_to_metric
        types = scal_to_metric(types)
        L.issue("res", "warning", L.rel(p), f"{L.rel(p)} is in FIELD: Pc in psi, converted to bar")
    if any(g["severity"] == "required" for g in gaps) or not types:
        L.filed(p, "scal", "scal", "scal_workbook")
        return
    src = L.source("scal", p, L.rel(p), "scal", len(types))
    L.con.execute("INSERT INTO data_scal(study_id, source_id, unit_system, scal_json, lab_json) VALUES (?,?,?,?,?)",
                  (L.sid, src, "METRIC", json.dumps(types), json.dumps(lab) if lab else None))   # lab: own units


def _catalog_las(L: _Loader, p: Path, meta: dict) -> None:
    """File the LAS as it came; the catalog gets its well, depth index and per-curve statistics."""
    well = meta["well"] = L.wells(pd.Series([meta["well"]]), L.rel(p))[0]
    f = L.filed(p, "logs", "well_log", "las", well,
                {"depth": meta["depth"], "header": meta["header"], "curves": [c["mnemonic"] for c in meta["curves"]]})
    L.con.execute("INSERT INTO data_sources(study_id, file_id, path, label, dataset, rows) VALUES (?,?,?,?,?,?)",
                  (L.sid, f["file_id"], str(f["path"]), L.rel(p), "logs", sum(c["samples"] for c in meta["curves"])))
    L.con.executemany(
        "INSERT OR REPLACE INTO data_log_curves(study_id, data_file_id, well_name, mnemonic, unit, description, "
        "samples, top, base, min, mean, max) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(L.sid, f["data_file_id"], well, c["mnemonic"], c["unit"], c["description"], c["samples"], c["top"],
          c["base"], c["min"], c["mean"], c["max"]) for c in meta["curves"]])


def _curves_per_well(L: _Loader) -> None:
    """Porosity, permeability and shale volume are looked for per well, over all its LAS files: a well's raw logs
    and its interpretation often come in separate files (#188)."""
    per: dict[str, tuple[set, list]] = {}
    for r in L.con.execute("SELECT f.well_name, c.mnemonic, f.original FROM data_files f LEFT JOIN data_log_curves c "
                           "ON c.data_file_id = f.id AND c.samples > 0 WHERE f.study_id = ? AND f.format = 'las' "
                           "ORDER BY f.original", (L.sid,)):
        m, files = per.setdefault(r["well_name"], (set(), []))
        if r["mnemonic"]:
            m.add(r["mnemonic"])
        if Path(r["original"]).name not in files:
            files.append(Path(r["original"]).name)
    for well, (mnems, files) in sorted(per.items()):
        where = f"{well} ({', '.join(files)})"
        if not mnems & POROSITY:
            L.issue("geo", "required", well, f"{where}: no porosity curve (PHIE, PHIF, PHIT or PORO) in its LAS files")
        if not mnems & PERMEABILITY:
            L.issue("geo", "warning", well, f"{where}: no permeability curve; perm from a transform")
        if not mnems & SHALE:
            L.issue("geo", "warning", well, f"{where}: no shale volume curve; no net-to-gross cut-off")


def _duplicate_curves(L: _Loader) -> None:
    for r in L.con.execute("SELECT well_name, mnemonic, COUNT(*) AS n FROM data_log_curves WHERE study_id = ? "
                           "GROUP BY well_name, mnemonic HAVING n > 1", (L.sid,)):
        L.issue("geo", "warning", "logs", f"{r['well_name']}: curve {r['mnemonic']} is in {r['n']} files; "
                                          f"where they overlap the later file is used")


def _well_key(name: str) -> str:
    """A well name as an inbox folder may write it: '15/9-F-5', '15_9-F-5' and '15 9-F-5' are one well."""
    return re.sub(r"[\s/_]+", "_", well_name(name)).upper()


def _well_tokens(name: str) -> tuple[str, ...]:
    """A name's digit and letter runs: '15_9_F_15A_VSP' is 15 9 F 15 A VSP, '15/9-F-15 A' is 15 9 F 15 A."""
    return tuple(re.findall(r"\d+|[A-Z]+", well_name(name).upper()))


def _folder_well(part: str, known: dict[str, str]) -> str | None:
    """The well an inbox folder names: its key, or a well's name followed by a word (15_9_F_15A_VSP), the longest
    such well (#193)."""
    if _well_key(part) in known:
        return known[_well_key(part)]
    t = _well_tokens(part)
    hits = [(len(k), w) for w in known.values() for k in [_well_tokens(w)]
            if k and t[:len(k)] == k and (len(t) == len(k) or (t[len(k)].isalpha() and len(t[len(k)]) > 1))]
    return max(hits)[1] if hits else None


def _known_wells(L: _Loader) -> dict[str, str]:
    """The study's well names (wells, tops, logs, surveys, history) by their folder key."""
    q = " UNION ".join(f"SELECT well_name FROM {t} WHERE study_id = ?" for t in
                       ("data_wells", "data_tops", "data_log_curves", "data_surveys", "data_production"))
    return {_well_key(w): w for (w,) in L.con.execute(q, (L.sid,) * 5) if w}


def _load_files(L: _Loader, f: dict) -> None:
    """Other file-native data (SEG-Y, surfaces, grids, documents, images): filed and catalogued, not converted. A file
    in an inbox folder named after one of the study's wells is that well's (#128)."""
    known, unmatched = _known_wells(L), set()
    for p, fmt in f["files"]:
        try:
            meta = fmt.inspect(p) if fmt.inspect else {}
        except Exception as e:  # noqa: BLE001  (catalogued as it came, and said: #129)
            meta = {}
            L.issue("data", "warning", L.rel(p), f"{L.rel(p)}: not inspected, catalogued as it came ({e})")
        parts = Path(L.rel(p)).parts[:-1]
        well = next((w for x in reversed(parts) for w in [_folder_well(x, known)] if w), None)     # the nearest
        if well is None and fmt.name == "vsp_las" and meta.get("well"):
            well = _folder_well(meta["well"], known)
        if well is None:
            unmatched |= {x for x in parts if any(ch.isdigit() for ch in x)}   # looks like a well (categories don't)
        L.filed(p, fmt.category, fmt.file_kind, fmt.name, well, meta or None)
    for part in sorted(unmatched):
        L.issue("data", "warning", part, f"inbox folder {part} names no well of the study (wells, tops, logs): its "
                                         "files are kept without a well")


# ---------------------------------------------------------------- well
def _undated_perforations(L: _Loader, df: pd.DataFrame, src: int) -> set[str]:
    """Perforations with no date (Volve's producers) are open from the well's first day of production or injection;
    with no history they can't be placed in time: left out, and said (#190). Returns the wells whose were stored."""
    done = set()
    for w, rows in df.groupby("well_name"):
        first = L.con.execute("SELECT MIN(date) FROM data_production WHERE study_id = ? AND well_name = ? AND "
                              "(COALESCE(oil, 0) + COALESCE(water, 0) + COALESCE(gas, 0) + COALESCE(water_inj, 0) "
                              "+ COALESCE(gas_inj, 0)) > 0", (L.sid, w)).fetchone()[0]
        if not first:
            L.issue("well", "warning", w, f"{w}: {len(rows)} perforation(s) with no date, and no production or "
                                          "injection to date them from: left out (give the date to keep them)")
            continue
        L.insert("data_perforations", DATASETS["perforations"][2], rows.assign(date=first), src)
        L.issue("well", "warning", w, f"{w}: {len(rows)} perforation(s) with no date, open from its first production "
                                      f"or injection, {first}")
        done.add(w)
    return done


def _volve_types(L: _Loader, p: Path) -> None:
    """A well the wells table gives no type or phase gets them from the Volve workbook's WELL_TYPE, its last: OP is a
    PRODUCER of OIL, WI an INJECTOR of WATER; a well whose type changed is said (#203)."""
    from ..well.ingest import volve_well_types
    t = volve_well_types(p)
    if t.empty:
        return
    t["well_name"] = L.wells(t["well_name"], L.rel(p))
    for r in t.itertuples(index=False):
        # the phase only with the type it goes with: a type the wells table gives is kept, and so is its phase
        cur = L.con.execute("UPDATE data_wells SET phase = COALESCE(phase, CASE WHEN well_type IS NULL OR "
                            "well_type = ? THEN ? END), well_type = COALESCE(well_type, ?) WHERE study_id = ? AND "
                            "well_name = ? AND (well_type IS NULL OR phase IS NULL)",
                            (r.type, r.phase, r.type, L.sid, r.well_name))
        if cur.rowcount and r.changes:
            seq = ", ".join(f"{k} from {d}" for d, k in r.changes[:4]) + (
                f" and {len(r.changes) - 4} more" if len(r.changes) > 4 else "")
            L.issue("well", "warning", r.well_name,
                    f"{r.well_name}: its type in {L.rel(p)} (WELL_TYPE) changed {len(r.changes)} time(s) ({seq}): read as "
                    f"{r.type}, its last; the well model holds one type per well")


def _tie_surveys(L: _Loader) -> None:
    """geo.json "tie_surveys_to_tops": true: each wellbore's survey shifted in TVDSS onto its own picks (the median
    offset at the picks' MD), for surveys and picks from databases that disagree in depth (Volve's EDM and OpenWorks,
    up to 45 m). Each shift is said; a wellbore with no pick with an MD is left as it is (#156)."""
    g = L.con.execute("SELECT spec_json FROM data_geo_spec WHERE study_id = ?", (L.sid,)).fetchone()
    if not g or not json.loads(g[0]).get("tie_surveys_to_tops"):
        return
    from .checks import survey_offsets
    off = survey_offsets(L.con, L.sid)
    if not off:
        L.issue("well", "warning", "surveys", "tie_surveys_to_tops: no picks with an MD to tie the surveys to")
        return
    L.con.executemany("UPDATE data_surveys SET tvd = tvd + ? WHERE study_id = ? AND well_name = ?",
                      [(o["offset"], L.sid, w) for w, o in off.items()])
    shifts = ", ".join(f"{w} {o['offset']:+.1f} m ({o['picks']} picks)" for w, o in sorted(off.items()))
    L.issue("well", "warning", "surveys", f"surveys tied to the tops (geo.json tie_surveys_to_tops), each shifted in "
                                          f"TVDSS by its picks' median offset at their MD: {shifts}")


def _combine_wells(L: _Loader, df: pd.DataFrame, loaded: set) -> pd.DataFrame:
    """A well in more than one wells table (EDM's wellheads, and a table with the types) is one row: where both give
    a value the later table's is kept, and what only one gives is kept too (#156)."""
    again = sorted(set(df.loc[df["well_name"].isin(loaded) | df["well_name"].duplicated(), "well_name"]))
    if not again:
        return df
    L.issue("well", "warning", "wells", f"{len(again)} well(s) in more than one wells table, combined (where both "
                                        f"give a value, the later table's): {', '.join(again[:8])}"
                                        + (f" and {len(again) - 8} more" if len(again) > 8 else ""))
    df = df.groupby("well_name", sort=False, as_index=False).last()      # the last value given, per column
    old = pd.read_sql_query("SELECT * FROM data_wells WHERE study_id = ? AND well_name IN "
                            f"({', '.join('?' * len(again))})", L.con, params=[L.sid, *again])
    if len(old):
        old = old.set_index("well_name")
        df = df.set_index("well_name")
        for c in old.columns.intersection(DATASETS["wells"][2]):
            have = df[c] if c in df else pd.Series(None, index=df.index, dtype=object)
            df[c] = have.where(have.notna(), old[c].reindex(df.index))
        df = df.reset_index()
        L.con.executemany("DELETE FROM data_wells WHERE study_id = ? AND well_name = ?", [(L.sid, w) for w in old.index])
    return df


def _load_well(L: _Loader, f: dict) -> None:
    from ..well.ingest import volve_history
    names: dict[str, set] = {}
    undated: list[tuple[pd.DataFrame, int]] = []
    for role in ("wells", "surveys", "perforations", "controls", "history"):
        table, kind, cols = DATASETS[role]
        for p, label, df in f["tables"].get(role, []):
            _notes(L, "well", label, df)
            units = {k: v for k, v in (df.attrs.get("units") or {}).items() if k in cols or k == "days_on"}
            df = L.selected(_well_table(role, df, L, label), label)
            if role == "surveys":
                df = _elevation(L, "well", df, df.attrs.get("from", {}).get("tvd", "tvd"), label)
                if df is None:
                    continue
            phases = dict(L.con.execute("SELECT well_name, phase FROM data_wells WHERE study_id = ?", (L.sid,)).fetchall())
            df = L.metric("well", df, label, phases)
            if df is None:
                continue
            if units:                          # the units the table gave, with its source (#123)
                label = f"{label} (units: {', '.join(f'{k} {v}' for k, v in units.items())})"
            src = L.source(role, p, label, kind, len(df))
            if role == "wells":
                df = _combine_wells(L, df, names.get("wells", set()))
            if role == "perforations" and "date" in df and df["date"].isna().any():
                undated.append((df[df["date"].isna()], src))      # dated once the history is in (#190)
                df = df[df["date"].notna()]
            L.insert(table, cols, df, src)
            names.setdefault(role, set()).update(df["well_name"])
    if f["volve"] and not f["tables"].get("history"):
        for p in f["volve"]:
            df = volve_history(p)
            df["date"] = _dates(df["date"])
            df["well_name"] = L.wells(df["well_name"], L.rel(p))
            df = L.selected(df, L.rel(p))
            src = L.source("history", p, f"{L.rel(p)} (Volve daily production)", "production_data", len(df))
            L.insert("data_production", DATASETS["history"][2], df, src)
            names.setdefault("history", set()).update(df["well_name"])
            _volve_types(L, p)
    for df, src in undated:
        names.setdefault("perforations", set()).update(_undated_perforations(L, df, src))
    if L.keep is not None and not names.get("wells") and L.left_out:
        L.issue("well", "required", "wells", f"the study's wells ({studies.describe_wells(L.spec)}) match no well in "
                                             "the wells tables: change them with arsnt study wells")
        return
    if not names.get("wells"):
        L.issue("well", "required", "wells", "no wells table (columns well_name and x, y; type and phase for the "
                                             "wells that are completed)")
        return
    for role in ("surveys", "perforations", "controls"):
        extra = sorted(names.get(role, set()) - names["wells"])
        if extra:
            L.issue("well", "required", role, f"wells not in the wells table: {', '.join(extra[:8])}")
    from . import store
    from ..well.ingest import read_inputs
    try:   # the well modeler's own reader decides what is still missing
        r = read_inputs(store.well_inputs(L.con, L.sid))
        for g in r.get("gaps", []):
            L.issue("well", g["severity"] if g["severity"] in ("required", "warning") else "warning",
                    g["item"], g["message"])
    except (ValueError, KeyError) as e:
        L.issue("well", "required", "well tables", str(e))
