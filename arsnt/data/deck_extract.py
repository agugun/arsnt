"""A deck's study data as a portable package for another workspace's inbox (#329).

`arsnt data export-deck <study> <folder>` writes what a study read from a deck (arsnt.data.deck_source) as files:

    <name>.deck-extract/
      manifest.json         format and version, the source deck (name, SHA-256), the deck spec and coverage, every
                            file with its SHA-256, and where each item came from: extracted from the deck by OPM's
                            parser, never a field or lab measurement
      fluid/ res/ well/     one JSON file per table, its rows exactly as stored (PVTO, SWOF, contacts, completions...)
      geo/ res/             GRID.GRDECL and one include file per cell array
      source/               the source deck and its include files (unless --no-source): only `study compare` runs
                            it; no model is built from it. Includes from outside the deck's folder (a deck Core
                            built names its registered files by absolute path) are in source/outside/, and the
                            package's copy of the deck names them there (manifest: source.relocated, #361)

Copied into a study's inbox in any workspace, `arsnt data load` checks every file against the manifest and fills the
same records `arsnt data from-deck` does, so `study build`, `run` and `compare` work as for a deck read directly.

Why not the ordinary raw formats: the forward modelers build from measurements (a lab report, tops and logs,
perforations by measured depth), and a deck holds their results (PVT tables, a corner-point grid, completions by
cell). Writing those back as lab reports or logs would invent data, so the package keeps them as extracted and says
so.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .. import __version__
from ..core import files as filesmod
from ..core import studies
from ..core.errors import INVALID_INPUT, ToolError
from . import deck_source, store
from .deck_source import KINDS, RES_PROPS

FORMAT = "arsnt-deck-extract"
FORMAT_VERSION = 1
SUFFIX = ".deck-extract"
FOLDER, SOURCE = "{folder}", "{source}"     # tokens for the load folder and the source deck's folder in the texts
ORIGIN = ("Extracted from the source deck by OPM's parser (arsnt.deck.importer): tables row for row, cell arrays "
          "as the parser reads them after the deck's own edits. Derived simulation input, not field or lab "
          "measurements: the lab reports, logs and tops the deck was made from can't be recovered from it.")
_INCLUDE = re.compile(r"^\s*INCLUDE\b[^\n]*\n(?:\s*--[^\n]*\n)*\s*(?:'([^']+)'|\"([^\"]+)\"|(\S+))", re.M | re.I)


class ExtractError(ToolError):
    def __init__(self, problems: list[str]):
        super().__init__("EXTRACT_INVALID", "; ".join(problems))
        self.problems = problems


# ---------------------------------------------------------------- export
def _source_files(deck: Path) -> tuple[dict[Path, tuple[str, str | None]], list[dict], list[str]]:
    """The deck and every file it INCLUDEs (recursively), each with its path in the package's source/ folder and, when
    its INCLUDEs had to be rewritten, its text for the package; the rewrites; and the includes that can't be copied
    (a PATHS alias, a file not found). A file outside the deck's folder (an absolute path, ../: a deck Core built
    includes its registered files that way) goes to source/outside/, and what includes it names it there (#361)."""
    import os
    root = deck.parent.resolve()
    rel: dict[Path, str] = {deck.resolve(): deck.name}
    texts: dict[Path, str | None] = {}
    relocated, missing, todo = [], [], [deck.resolve()]

    def place(f: Path) -> str:
        if f not in rel:
            if f.is_relative_to(root):
                rel[f] = str(f.relative_to(root))
            else:
                name, n = f.name, 1
                while f"outside/{name}" in rel.values():
                    n += 1
                    name = f"{n}-{f.name}"
                rel[f] = f"outside/{name}"
        return rel[f]

    while todo:
        f = todo.pop()
        if f in texts:
            continue
        text = f.read_text(encoding="latin-1")
        texts[f] = None
        out, last = [], 0
        for m in _INCLUDE.finditer(re.sub(r"--[^\n]*", lambda c: " " * len(c.group()), text)):
            g = next(i for i in (1, 2, 3) if m.group(i))
            name = m.group(g)
            if "$" in name:
                missing.append(f"{name} (a PATHS alias)")
                continue
            cand = next((c for c in ((f.parent / name).resolve(), (root / name).resolve()) if c.is_file()), None)
            if cand is None:
                missing.append(f"{Path(name).name} (not found)")
                continue
            to = place(cand)
            todo.append(cand)
            new = os.path.relpath(to, os.path.dirname(rel[f]) or ".")
            if new != name and (Path(name).is_absolute() or not cand.is_relative_to(root) or not f.is_relative_to(root)):
                start, end = m.span(g)
                out += [text[last:start], new if g < 3 else f"'{new}'"]
                last = end
                relocated.append({"file": rel[f], "include": Path(name).name, "as": new})
        if out:
            texts[f] = "".join(out) + text[last:]
    return {f: (rel[f], texts[f]) for f in sorted(texts)}, relocated, missing


def _tokens(text: str, folder: Path, source_dir: Path | None) -> str:
    text = text.replace(str(folder), FOLDER)
    return text.replace(str(source_dir), SOURCE) if source_dir else text


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, default=deck_source._json_default) + "\n")


def export_deck(con, study: str, out_dir: str | Path, *, with_source: bool = True) -> dict:
    """Write study's deck data as <out_dir>/<study>.deck-extract/. Every file is checked against what was loaded
    first; nothing in the study changes."""
    info = deck_source.deck_info(con, study)
    sid = store.study_id(con, study)
    out_dir = Path(out_dir).expanduser().resolve()
    pkg = out_dir / (re.sub(r"[^A-Za-z0-9_.-]+", "_", study) + SUFFIX)
    if pkg.exists():
        raise ToolError(INVALID_INPUT, f"{pkg} already exists: remove it or choose another folder")
    folder = Path(info["folder"])
    src = Path(info["source_path"])
    src_row = con.execute("SELECT id, sha256, size_bytes FROM data_files WHERE study_id = ? AND category = 'decks' "
                          "ORDER BY id LIMIT 1", (sid,)).fetchone()
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=pkg.name + ".", dir=out_dir))
    try:
        # the grid and arrays, each checked against the file that was loaded
        arrays = {r["id"]: store.verified_path(con, r["id"]) for r in
                  con.execute("SELECT id FROM data_files WHERE study_id = ? AND category = 'deck'", (sid,))}
        by_keyword = {x["data_file_id"]: x["keyword"] for x in info["props"] if "data_file_id" in x}
        grid_id = info["headers"]["geo"].get("grid_data_file_id")
        rel = {}
        for fid, p in arrays.items():
            sub = "res" if by_keyword.get(fid) in RES_PROPS else "geo"
            rel[fid] = f"{sub}/{p.name}"
            (tmp / sub).mkdir(exist_ok=True)
            shutil.copy2(p, tmp / rel[fid])
        props = []
        for x in info["props"]:
            what = f"cell array {x['keyword']}"
            props.append({"keyword": x["keyword"], "file": rel[x["data_file_id"]], "origin": what}
                         if "data_file_id" in x else
                         {"keyword": x["keyword"], "const_value": x["const_value"], "origin": what + " (constant)"})
        headers = json.loads(json.dumps(info["headers"]))
        headers["geo"].pop("grid_data_file_id", None)
        tables = {}
        for kind, tabs in deck_source.deck_tables(con, study).items():
            for tbl, rows in tabs.items():
                _write_json(tmp / kind / f"{tbl}.json", rows)
                tables.setdefault(kind, {})[tbl] = {"file": f"{kind}/{tbl}.json", "rows": len(rows),
                                                    "origin": f"deck table {tbl.upper()}"}
        source = {"name": src.name, "sha256": src_row["sha256"] if src_row else None,
                  "size_bytes": src_row["size_bytes"] if src_row else None, "included": False, "missing": []}
        source_dir = None
        if with_source:
            if src_row is None or not src.is_file() or filesmod.sha256_of(src) != src_row["sha256"]:
                raise ToolError("INTEGRITY", f"the source deck {src} changed or is gone since it was loaded: export "
                                             f"with --no-source, or load the deck again")
            source_dir = src.parent.resolve()
            files, relocated, missing = _source_files(src)
            for f, (to, text) in files.items():
                dst = tmp / "source" / to
                dst.parent.mkdir(parents=True, exist_ok=True)
                if text is None:
                    shutil.copy2(f, dst)
                else:                   # its INCLUDEs name the copies in the package (#361)
                    dst.write_text(text, encoding="latin-1")
            source.update(included=True, missing=missing, relocated=relocated)
        texts = {k: json.loads(_tokens(json.dumps(info[k], default=str), folder, source_dir))
                 for k in ("spec", "coverage")}
        texts["spec"]["source_deck"] = f"{SOURCE}/{src.name}" if with_source else src.name
        manifest = {
            "format": FORMAT, "format_version": FORMAT_VERSION, "arsnt": __version__,
            "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "study": study,
            "origin": ORIGIN, "source": source, "grid": info["grid"], "grid_file": rel.get(grid_id),
            "headers": headers, "props": props, "tables": tables, **texts,
            "files": {str(p.relative_to(tmp)): {"sha256": filesmod.sha256_of(p), "size_bytes": p.stat().st_size}
                      for p in sorted(tmp.rglob("*")) if p.is_file()},
        }
        _write_json(tmp / "manifest.json", manifest)
        tmp.rename(pkg)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    n_rows = sum(t["rows"] for k in tables.values() for t in k.values())
    n_inc = sum(1 for r in manifest["files"] if r.startswith("source/")) - 1
    say = (f"Wrote {pkg.name}: {n_rows} table rows, {len(arrays)} grid and array files"
           + (f", the source deck and {n_inc} include file(s)" if with_source else
              ", without the source deck (study compare needs it)")
           + (f". Not copied: {', '.join(source['missing'])}" if source["missing"] else "")
           + f". Copy it into a study's inbox and run arsnt data load.")
    studies._event(con, sid, "data", "exported", {"package": str(pkg), "rows": n_rows,
                                                  "source_included": with_source}, "data")
    return {"ok": True, "package": str(pkg), "rows": n_rows, "files": len(manifest["files"]),
            "source": source, "spoken_summary": say}


# ---------------------------------------------------------------- load
def find(inbox: Path) -> list[Path]:
    """The deck-extract packages in an inbox: folders whose manifest.json says so."""
    out = []
    for m in filesmod.walk_files(inbox) if inbox.is_dir() else []:
        if m.name != "manifest.json":
            continue
        try:
            data = json.loads(m.read_text())
        except (ValueError, OSError):
            continue
        if isinstance(data, dict) and data.get("format") == FORMAT:
            out.append(m.parent)
    return out


def check(pkg: Path) -> dict:
    """The manifest, after checking the format and every file it lists; ExtractError says what is wrong."""
    try:
        m = json.loads((pkg / "manifest.json").read_text())
    except (ValueError, OSError) as e:
        raise ExtractError([f"{pkg.name}/manifest.json can't be read: {e}"]) from None
    if m.get("format") != FORMAT:
        raise ExtractError([f"{pkg.name} is not a deck-extract package"])
    if m.get("format_version") != FORMAT_VERSION:
        raise ExtractError([f"{pkg.name} is format version {m.get('format_version')}, written by ARSNT "
                            f"{m.get('arsnt', 'unknown')}; this ARSNT ({__version__}) reads version {FORMAT_VERSION}"])
    bad = []
    for rel, f in m["files"].items():
        p = pkg / rel
        if not p.is_file():
            bad.append(f"{rel} is missing")
        elif p.stat().st_size != f["size_bytes"] or filesmod.sha256_of(p) != f["sha256"]:
            bad.append(f"{rel} isn't the file that was exported (SHA-256 differs)")
    if bad:
        raise ExtractError([f"{pkg.name}: {b}" for b in bad])
    return m


def _refuse(con, st: dict, problems: list[str], write: bool) -> dict:
    """The study's data cleared and the reasons recorded as required data issues, so readiness says why."""
    from .load import STUDY_TABLES
    con.execute("BEGIN IMMEDIATE")
    try:
        for t in STUDY_TABLES:
            con.execute(f"DELETE FROM {t} WHERE study_id = ?", (st["id"],))
        con.executemany("INSERT INTO data_issues(study_id, modeler, severity, item, message) VALUES (?,?,?,?,?)",
                        [(st["id"], "data", "required", "deck-extract", p) for p in problems])
        summary = store.inventory(con, st["name"])
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT" if write else "ROLLBACK")
    summary.update(loaded=write, spoken_summary="The deck-extract package was not loaded: " + "; ".join(problems))
    return summary


def _relocated(rows: list[dict] | None) -> str:
    """The provenance note's word on the source deck's includes from outside its folder (#361)."""
    if not rows:
        return ""
    names = sorted({r["include"] for r in rows})
    return (f". The source deck included {len(names)} file(s) from outside its folder ({', '.join(names)}): they came "
            f"with it, and the package's copy of the deck names them in its source/outside folder")


def load(con, name: str, pkg: Path, *, write: bool = True, others: list[str] | None = None) -> dict:
    """A checked package into study `name`'s data, as `data from-deck` would load its deck. others: files in the
    inbox outside the package, which a deck-sourced study doesn't read (said, not loaded)."""
    st = studies._study(con, name)
    try:
        m = check(pkg)
    except ExtractError as e:
        return _refuse(con, st, e.problems, write)
    folder = deck_source._next_folder(Path(st["folder"]) / "data" / "deck") if write else Path(tempfile.mkdtemp())
    try:
        for rel in m["files"]:
            if rel.split("/")[0] in ("geo", "res"):
                shutil.copy2(pkg / rel, folder / Path(rel).name)
        source_dir = folder / "source"
        if m["source"]["included"]:
            shutil.copytree(pkg / "source", source_dir)
            deck_path = source_dir / m["source"]["name"]
        else:     # no deck to run: the manifest stands for it (study compare says it needs the source)
            deck_path = folder / f"{m['source']['name']}{SUFFIX}.json"
            shutil.copy2(pkg / "manifest.json", deck_path)

        def back(v):
            return json.loads(json.dumps(v).replace(FOLDER, str(folder)).replace(SOURCE, str(source_dir)))
        spec, coverage = back(m["spec"]), back(m["coverage"])
        spec["source_deck"] = str(deck_path)
        coverage.pop("extract", None)
        imp = {kind: {"header": dict(m["headers"][kind]), "tables": {}} for kind in KINDS}
        for kind, tabs in m["tables"].items():
            for tbl, t in tabs.items():
                imp[kind]["tables"][tbl] = json.loads((pkg / t["file"]).read_text())
        if m.get("grid_file"):
            imp["geo"]["header"]["grid_file"] = str(folder / Path(m["grid_file"]).name)
        props = [{"keyword": x["keyword"], "file": str(folder / Path(x["file"]).name)} if "file" in x else
                 {"keyword": x["keyword"], "const_value": x["const_value"]} for x in m["props"]]
        imp["geo"]["props"] = [p for p in props if p["keyword"] not in RES_PROPS]
        imp["res"]["props"] = [p for p in props if p["keyword"] in RES_PROPS]
        imp.update(spec=spec, coverage=coverage, grid=m["grid"],
                   files=[str(folder / Path(r).name) for r in m["files"] if r.split("/")[0] in ("geo", "res")])
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    extract = {"package": pkg.name, "format_version": m["format_version"], "exported_by": m["arsnt"],
               "exported_at": m["exported_at"], "exported_from_study": m["study"], "source_name": m["source"]["name"],
               "source_sha256": m["source"]["sha256"], "source_included": m["source"]["included"],
               "source_missing": m["source"]["missing"], "origin": m["origin"]}
    extra = [("data", "warning", "provenance",
              f"read from the deck-extract package {pkg.name} (exported by ARSNT {m['arsnt']} from study "
              f"{m['study']}): every table and array was extracted from the deck {m['source']['name']}; none is "
              f"a field or lab measurement" + _relocated(m["source"].get("relocated")))]
    if not m["source"]["included"]:
        extra.append(("data", "warning", "source deck", f"{pkg.name} came without its source deck: the models and "
                                                        f"deck build from it, but study compare can't run the source"))
    elif m["source"]["missing"]:
        extra.append(("data", "warning", "source deck", f"{pkg.name}'s source deck is incomplete (not copied: "
                                                        f"{', '.join(m['source']['missing'])}): study compare may "
                                                        f"fail to run it"))
    for o in others or []:
        extra.append(("data", "warning", o, f"{o} is outside the deck-extract package: a study rebuilt from a deck "
                                            f"doesn't read it"))
    return deck_source._store_deck(con, st, imp, deck_path, folder, write=write, extract=extract,
                                   label=f"{pkg.name} ({m['source']['name']})", extra_issues=extra)


def load_inbox(con, name: str, inbox: Path, pkgs: list[Path], *, write: bool = True) -> dict:
    """`arsnt data load` on an inbox holding a package: the package, alone."""
    st = studies._study(con, name)
    if len(pkgs) > 1:
        return _refuse(con, st, [f"the inbox holds {len(pkgs)} deck-extract packages "
                                 f"({', '.join(p.name for p in pkgs)}): keep one"], write)
    pkg = pkgs[0]
    others = [str(p.relative_to(inbox)) for p in filesmod.walk_files(inbox) if not p.is_relative_to(pkg)]
    return load(con, name, pkg, write=write, others=others)
