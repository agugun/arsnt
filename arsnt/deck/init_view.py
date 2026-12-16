"""Initialisation view of a deck: the dynamic model (fluid + geo + res + well) at time zero, for ResInsight.

The deck is copied with its SUMMARY replaced by the fluids-in-place vectors and its SCHEDULE by one tiny time step
without wells, and run in the release OPM Flow. Report step 0 of the restart file is the equilibrated initial state
(PRESSURE, SWAT, SGAS, RS / RV) and the summary at time 0 holds the fluids in place, for the field and per FIPNUM
region. Nothing flows: no well is opened and the one step is 1e-4 day. The view never changes the deck or its runs.

    <file_store>/init_views/<deck>_deck<id>/INIT_<DECK>.DATA  (+ .EGRID .INIT .UNRST .SMSPEC, run.log, init_view.json)

The view records what it was made from (#341): the file a run starts from (its ID and sha256), the sha256 of every
file a run can read beside it (the deck's folder, linked into each run: its includes), the study's Flow options, and
the sha256 of each initial-state case file (EGRID, INIT, UNRST; OPM Flow writes them byte for byte the same for the
same deck). The initialisation gate (init_review.require) runs a deck only while these are still the ones accepted.

Checks, when the deck's res model has contacts: cells clearly below the OWC hold water only, and cells clearly below
the GOC hold no free gas.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from ..core.errors import INVALID_INPUT, NOT_FOUND, ToolError
from ..sim.runner import prepare

FIELD_VECTORS = ["FOIP", "FGIP", "FWIP", "FPR"]
REGION_VECTORS = ["ROIP", "RGIP", "RWIP", "RPR"]
STEP_DAYS = 1e-4
SW_TOL = 0.01         # below the OWC: water saturation within this of the table's maximum
SGAS_NONE = 1e-3      # below the GOC: no more free gas than this


CASE_FILES = ("EGRID", "INIT", "UNRST")      # the initial state the engineer looks at in ResInsight (#341)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def case_stem(folder: Path) -> str | None:
    """The initialisation case in a view's folder: the stem of its restart file (the viewer and the gate both)."""
    unrst = sorted(folder.glob("*.UNRST")) if folder.is_dir() else []
    return unrst[0].stem if unrst else None


def case_files(folder: Path) -> dict[str, str | None]:
    """The sha256 of each initial-state case file in a view's folder, by name; None for one missing."""
    stem = case_stem(folder)
    if stem is None:
        return {}
    return {f"{stem}.{x}": sha256_of(folder / f"{stem}.{x}") if (folder / f"{stem}.{x}").is_file() else None
            for x in CASE_FILES}


def _input_files(deck_path: Path):
    """Every file a run can read beside its deck file: the deck's folder, linked into each run (sim.runner.prepare),
    but for simulation output and a run.log at its top. Yields (path relative to the folder, path, None) for a file,
    and (path + "/", None, its target) for a symlink, a key no file's path has: a link pointed elsewhere changes what
    a run reads, whatever path it takes through it (#343 review). Each real folder is walked once, from the first
    path that reaches it, and listed by its real path (a chain of links can't grow), without recursion. A link back
    to the deck's folder reaches what is left out at its top: then that is recorded too. A folder that can't be
    listed raises (OSError): a run could still read a file in it."""
    from collections import deque
    from ..sim.runner import LOG, OUTPUTS
    deck = Path(deck_path).resolve()
    root = deck.parent
    seen, todo, left, back = {str(root)}, deque([(root, "")]), [], False

    def entry(e, folder, rel):
        nonlocal back
        p = folder / e.name
        if e.is_symlink():
            yield f"{rel}{e.name}/", None, os.readlink(p)
        if e.is_dir():
            real = os.path.realpath(p)
            back = back or real == str(root)
            if real not in seen:
                seen.add(real)
                todo.append((Path(real), f"{rel}{e.name}/"))
        elif e.is_file():
            yield f"{rel}{e.name}", p, None
    while todo:
        folder, rel = todo.popleft()
        for e in sorted(os.scandir(folder), key=lambda e: e.name):
            if not rel and e.name != deck.name and (Path(e.name).suffix.upper() in OUTPUTS or e.name == LOG):
                left.append(e)
                continue
            yield from entry(e, folder, rel)
        if not todo and back and left:          # reached again through a link: what its top left out is read
            for e in left:
                yield from entry(e, root, "")
            left = []


_INCLUDE = re.compile(rb"^[ \t]*INCLUDE\b[^\n]*\n(?:[ \t]*(?:--[^\n]*)?\r?\n)*[ \t]*"
                      rb"(?:'([^'\n]+)'|\"([^\"\n]+)\"|([^\s/']+))", re.M)
_PATHS = re.compile(rb"^[ \t]*PATHS\b[^\n]*\n(.*?)^[ \t]*/", re.M | re.S)
_ALIAS = re.compile(rb"'([^'\n]+)'\s+'([^'\n]+)'")
OUTSIDE = "outside the deck's folder by a relative path"     # what such an include is recorded as (#352)
MISSING = "missing"


def _scan(path: Path) -> tuple[list[tuple[bytes, bytes]], list[str]]:
    """A file's PATHS aliases and INCLUDE paths, read through a memory map (an include can be a large grid file)."""
    import mmap
    with open(path, "rb") as fh:
        if os.fstat(fh.fileno()).st_size == 0:
            return [], []
        with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as text:
            aliases = [kv for m in _PATHS.finditer(text) for kv in _ALIAS.findall(m.group(1))]
            names = [next(g for g in m.groups() if g).decode("latin-1") for m in _INCLUDE.finditer(text)]
    return aliases, names


def _includes(deck_path: Path):
    """The files the deck INCLUDEs that the walk of its folder (_input_files) doesn't reach, followed: an included
    file's own includes too (#352). A path is read as Flow reads it: a relative one against the deck's folder (an
    included file's too), a PATHS alias ($NAME) put in. Yields (its path, the file or None, what it is if not a file):
    an absolute path as written, a relative one that leaves the deck's folder (a run reads it from its own folder,
    so it can't be checked: OUTSIDE). Relative paths inside the folder are the walk's, and only followed."""
    deck = Path(deck_path).resolve()
    root = deck.parent
    aliases, todo, seen = {}, [deck], set()
    while todo:
        f = todo.pop()
        if str(f) in seen:
            continue
        seen.add(str(f))
        found, names = _scan(f)
        for k, v in found:
            aliases[k.decode("latin-1").upper()] = v.decode("latin-1")
        for name in names:
            name = re.sub(r"\$(\w+)", lambda a: aliases.get(a.group(1).upper(), a.group(0)), name)
            if os.path.isabs(name):
                key, path = name, Path(name)
            elif os.path.normpath(name).startswith(".."):
                yield str(root / name), None, OUTSIDE
                continue
            else:
                key, path = None, root / name
            if key is not None:
                if path.is_file():
                    yield key, path, None
                else:
                    yield key, None, MISSING
            if path.is_file():
                todo.append(path)


def inputs(deck_path: Path) -> dict[str, str]:
    """The sha256 of every file a run can read beside its deck file, by path relative to the folder, and the target
    of every link there (by its path and "/")."""
    out = {rel: target if p is None else sha256_of(p) for rel, p, target in _input_files(deck_path)}
    out.update((key, what if p is None else sha256_of(p)) for key, p, what in _includes(deck_path))   # #352
    return dict(sorted(out.items()))


def stamps(deck_path: Path) -> dict[str, tuple[int, int]]:
    """The size and modification time of the files inputs() hashes: cheap enough to read again just before a
    decision's transaction, to see one changed since they were hashed (#349)."""
    out = {}
    for rel, p, target in _input_files(deck_path):
        if p is None:
            out[rel] = target
        else:
            st = p.stat()
            out[rel] = (st.st_size, st.st_mtime_ns)
    for key, p, what in _includes(deck_path):                       # the includes outside the folder (#352)
        st = None if p is None else p.stat()
        out[key] = what if st is None else (st.st_size, st.st_mtime_ns)
    return dict(sorted(out.items()))


def _section_index(lines: list[str], name: str) -> int | None:
    pat = re.compile(rf"^\s*{name}\s*(--.*)?$")
    return next((i for i, ln in enumerate(lines) if pat.match(ln)), None)


def init_deck_text(text: str) -> str:
    """The deck up to its SUMMARY (or SCHEDULE) section, then our SUMMARY and a one-step SCHEDULE without wells."""
    lines = text.splitlines()
    i_sum, i_sch = _section_index(lines, "SUMMARY"), _section_index(lines, "SCHEDULE")
    if i_sch is None:
        raise ToolError(INVALID_INPUT, "the deck has no SCHEDULE section")
    head = lines[:i_sum if i_sum is not None and i_sum < i_sch else i_sch]
    i_grid = _section_index(head, "GRID")
    if i_grid is not None and _section_index(head, "INIT") is None:   # INIT holds DEPTH, PORV, the regions
        head = head[:i_grid + 1] + ["INIT"] + head[i_grid + 1:]
    tail = ["-- Initialisation view (arsnt): the deck at time zero. SUMMARY and SCHEDULE replaced:",
            "-- fluids in place, no wells, one 1e-4 day step so Flow writes the initial state. Not for simulation.",
            "SUMMARY", *FIELD_VECTORS, *[x for v in REGION_VECTORS for x in (v, "/")],
            "SCHEDULE", "RPTRST", " 'BASIC=2' /", "TSTEP", f" {STEP_DAYS:g} /", "END"]
    return "\n".join(head + tail) + "\n"


def _run(deck_path: Path, out: Path, flow_bin: str, timeout: int, options=()) -> Path:
    exe = shutil.which(flow_bin)
    if not exe:
        raise ToolError(INVALID_INPUT, f"the initialisation view needs the OPM Flow binary ([paths] flow_bin = "
                                       f"{flow_bin} is not on PATH)")
    if out.exists():
        shutil.rmtree(out)
    copy = prepare(deck_path, out)                  # the deck copied, its sibling include files linked
    name = re.sub(r"[^A-Za-z0-9_]+", "_", f"INIT_{deck_path.stem}").upper()
    deck = out / f"{name}.DATA"
    deck.write_text(init_deck_text(copy.read_text(errors="replace")))
    copy.unlink()
    log = out / "run.log"
    with open(log, "w") as fh:
        r = subprocess.run([exe, str(deck), f"--output-dir={out}", *options], stdout=fh, stderr=subprocess.STDOUT, cwd=out,
                           timeout=timeout)
    if r.returncode != 0 or not (out / f"{name}.UNRST").is_file():
        tail = log.read_text(errors="replace").strip().splitlines()[-8:]
        raise ToolError("INIT_VIEW_FAILED", "OPM Flow could not initialise the deck: " + " | ".join(tail),
                        {"deck": str(deck), "log": str(log)})
    return deck


def initial_state(folder: Path) -> dict:
    """Report step 0 and the fluids in place at time 0 of an initialisation (or any) run folder."""
    from opm.io.ecl import EclFile, ERst, ESmry
    folder = Path(folder)
    stem = next(folder.glob("*.UNRST")).stem
    rst = ERst(str(folder / f"{stem}.UNRST"))
    step = rst.report_steps[0]
    names = [a[0] for a in rst.arrays(step)]
    state = {k: np.asarray(rst[k, step], dtype=float) for k in ("PRESSURE", "SWAT", "SGAS", "RS", "RV") if k in names}
    init = EclFile(str(folder / f"{stem}.INIT"))
    # PORV covers every cell; DEPTH, DZ and the region arrays only the active ones, as the restart arrays do
    static = {a[0]: np.asarray(init[a[0]], dtype=float) for a in init.arrays
              if a[0] in ("PORV", "DEPTH", "DZ", "EQLNUM", "FIPNUM", "SATNUM")}
    smry = ESmry(str(folder / f"{stem}.SMSPEC"))
    keys = set(smry.keys())
    in_place = {k: float(smry[k][0]) for k in FIELD_VECTORS if k in keys}
    units = {}
    for k in FIELD_VECTORS:
        try:
            units[k] = smry.units(k)
        except Exception:  # noqa: BLE001
            pass
    regions: dict[int, dict] = {}
    for k in sorted(keys):
        m = re.match(r"^(ROIP|RGIP|RWIP|RPR):(\d+)$", k)
        if m:
            regions.setdefault(int(m.group(2)), {})[m.group(1)] = float(smry[k][0])
    return {"stem": stem, "state": state, "static": static, "in_place": in_place, "units": units, "regions": regions}


def _table_ends(swof: list[dict]) -> dict[int, tuple[float, float]]:
    """Per SATNUM: the SWOF table's maximum water saturation and its capillary pressure there."""
    out = {}
    for r in swof:
        s = int(r.get("satnum", 1))
        if s not in out or r["sw"] > out[s][0]:
            out[s] = (float(r["sw"]), float(r.get("pcow") or 0.0))
    return out


def checks(s: dict, contacts: list[dict], swof: list[dict] | None = None) -> list[dict]:
    """The initial state against the contacts (per EQLNUM): cells clearly below the OWC at the saturation table's
    maximum water saturation, and no free gas in cells clearly below the GOC. Below the OWC the check is n/a for
    tables whose capillary pressure at maximum Sw is not zero (a transition zone reaches below the contact)."""
    ends = _table_ends(swof or [])
    out = []
    st, sta = s["state"], s["static"]
    porv = sta.get("PORV")
    if porv is None or "DEPTH" not in sta:
        return out
    active = porv > 0
    n = int(active.sum())
    depth = sta["DEPTH"][active] if sta["DEPTH"].size == porv.size else sta["DEPTH"]
    half = (sta["DZ"][active] if "DZ" in sta and sta["DZ"].size == porv.size else np.zeros(n)) / 2
    eql = (sta["EQLNUM"][active] if "EQLNUM" in sta and sta["EQLNUM"].size == porv.size else
           sta["EQLNUM"] if "EQLNUM" in sta else np.ones(n)).astype(int)
    sat = (sta["SATNUM"] if "SATNUM" in sta and sta["SATNUM"].size == n else np.ones(n)).astype(int)
    swmax = np.array([ends.get(k, (1.0, 0.0))[0] for k in sat]) if ends else np.ones(n)
    pc_end = np.array([ends.get(k, (1.0, 0.0))[1] for k in sat]) if ends else np.zeros(n)
    for c in contacts:
        sel = eql == int(c.get("eqlnum", 1))
        e = c.get("eqlnum", 1)
        if c.get("owc_depth") is not None and "SWAT" in st:
            below = sel & (depth - half > c["owc_depth"])
            with_pc = below & (np.abs(pc_end) > 1e-9)
            judged = below & ~with_pc
            badm = judged & (st["SWAT"] < swmax - SW_TOL)
            bad = int(badm.sum())
            if judged.sum() == 0 and with_pc.sum():
                out.append({"check": f"water below the OWC (EQLNUM {e})", "status": "n/a",
                            "detail": f"{int(below.sum())} cells below {c['owc_depth']:g}; their SWOF capillary "
                                      "pressure at maximum Sw is not zero, so a transition zone reaches below the contact"})
            else:
                deep = float((depth[badm] - c["owc_depth"]).max()) if bad else 0.0
                out.append({"check": f"water below the OWC (EQLNUM {e})", "status": "pass" if bad == 0 else "warn",
                            "detail": f"{int(judged.sum())} cells below {c['owc_depth']:g}" +
                                      (f"; {bad} below the table's maximum Sw, the deepest {deep:.1f} below the contact "
                                       "(a capillary transition or end-point scaling can explain cells near it)"
                                       if bad else ", all at the table's maximum Sw")})
        if c.get("goc_depth") is not None and "SGAS" in st:
            below = sel & (depth - half > c["goc_depth"])
            badm = below & (st["SGAS"] > SGAS_NONE)
            bad = int(badm.sum())
            deep = float((depth[badm] - c["goc_depth"]).max()) if bad else 0.0
            out.append({"check": f"no free gas below the GOC (EQLNUM {e})", "status": "pass" if bad == 0 else "warn",
                        "detail": f"{int(below.sum())} cells below {c['goc_depth']:g}" +
                                  (f"; {bad} hold free gas, the deepest {deep:.1f} below the contact (a capillary "
                                   "transition can explain cells near it)" if bad else ", none hold free gas")})
    return out


def _deck_row(con, deck_id: int) -> dict:
    from ..core.models import run_file
    r = con.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if not r:
        raise ToolError(NOT_FOUND, f"deck {deck_id} not found")
    f = run_file(con, deck_id) or {}                 # the file runs start from (#341)
    if not f.get("path") or not Path(f["path"]).is_file():
        raise ToolError(NOT_FOUND, f"deck {deck_id} has no deck file on disk")
    return {**dict(r), "path": f["path"], "run_file_id": f["id"]}


def folder_of(cfg, con, deck_id: int) -> Path:
    d = _deck_row(con, deck_id)
    # outside the deck's folder: the init run links the deck's sibling files into its own folder
    return cfg.file_store / "init_views" / f"{d['name']}_deck{deck_id}"


def build_init_view(cfg, con, deck_id: int, *, timeout: int = 1800) -> dict:
    """Initialise a built deck in OPM Flow and report its initial state. Writes files in the deck's folder only."""
    d = _deck_row(con, deck_id)
    out = folder_of(cfg, con, deck_id)
    g = con.execute("SELECT nx, ny, nz FROM geo_model_versions WHERE id = ?", (d["geo_version_id"],)).fetchone()
    if g and all(g[k] for k in ("nx", "ny", "nz")):
        from ..sim.memory import check_flow_memory
        check_flow_memory(int(g["nx"]) * int(g["ny"]) * int(g["nz"]), "The initialisation view",
                          f"Make it where there is more memory (arsnt deck init {deck_id}).")
    from ..core.studies import deck_flow_options
    options = deck_flow_options(con, deck_id)
    deck_sha, read = sha256_of(Path(d["path"])), inputs(Path(d["path"]))      # the deck as run (#341)
    away = sorted(k for k, v in read.items() if v in (OUTSIDE, MISSING))
    if away:                              # its runs would read another file, or none (#352)
        raise ToolError(INVALID_INPUT, f"deck {deck_id} INCLUDEs files that can't be checked: "
                                       + ", ".join(f"{k} ({read[k]})" for k in away[:5])
                                       + ". Give an absolute path, or keep the file beside the deck")
    deck = _run(Path(d["path"]), out, cfg.flow_bin, timeout, options)
    after = sha256_of(Path(d["path"])), inputs(Path(d["path"]))
    if after != (deck_sha, read):         # Flow may have read either: the view would be of neither (#343 review)
        off = sorted(k for k in set(read) | set(after[1]) if read.get(k) != after[1].get(k))
        if after[0] != deck_sha:
            off.insert(0, Path(d["path"]).name)
        raise ToolError(INVALID_INPUT, f"files deck {deck_id} reads changed while its initial state was made "
                                       f"({', '.join(off[:5])}); make it again (arsnt deck init {deck_id})")
    s = initial_state(out)
    contacts = [dict(r) for r in con.execute("SELECT * FROM contacts WHERE version_id = ? ORDER BY eqlnum",
                                             (d["res_version_id"],))] if d.get("res_version_id") else []
    sat = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE version_id = ?", (d["res_version_id"],))]
           for t in ("swof", "swfn")} if d.get("res_version_id") else {}
    swof = sat.get("swof") or sat.get("swfn") or []     # the water table's ends: SWOF's, or SWFN's (#169)
    found = checks(s, contacts, swof)
    st, porv = s["state"], s["static"].get("PORV")
    act = porv > 0 if porv is not None else None
    hc = None
    if act is not None and "SWAT" in st and st["SWAT"].size == int(act.sum()):
        hc = float((porv[act] * (1 - st["SWAT"])).sum() / porv[act].sum())
    summary = {"deck_id": deck_id, "deck": d["name"], "res_version_id": d.get("res_version_id"),
               "in_place": s["in_place"], "units": s["units"], "regions": s["regions"],
               "pressure": [float(st["PRESSURE"].min()), float(st["PRESSURE"].max())] if "PRESSURE" in st else None,
               "hydrocarbon_pv_fraction": hc, "checks": found,
               "made_from": {"deck_file_id": d["run_file_id"], "deck_sha256": deck_sha, "inputs": read,
                             "flow_options": list(options), "case": case_files(out)}}
    text = json.dumps(summary, indent=1)
    (out / "init_view.json").write_text(text)
    sha = hashlib.sha256(text.encode()).hexdigest()   # of this view, as written: accept/reject check it (#336)
    ip, u = s["in_place"], s["units"]
    warn = [c for c in found if c["status"] == "warn"]
    say = (f"Deck {d['name']} initialises: oil in place {ip.get('FOIP', 0):,.0f} {u.get('FOIP', '')}, gas "
           f"{ip.get('FGIP', 0):,.0f} {u.get('FGIP', '')}, water {ip.get('FWIP', 0):,.0f} {u.get('FWIP', '')}, "
           f"average pressure {ip.get('FPR', 0):,.1f} {u.get('FPR', '')}" +
           (f", {len(s['regions'])} fluid-in-place regions" if len(s["regions"]) > 1 else "") + ". " +
           (f"{len(warn)} check(s) to look at: " + "; ".join(c['check'] for c in warn) + ". " if warn else "") +
           f"Open it in ResInsight with: arsnt results open --deck {deck_id} --init.")
    return {"ok": True, **summary, "view_sha256": sha, "folder": str(out), "init_deck": str(deck),
            "egrid": str(out / f"{s['stem']}.EGRID"), "spoken_summary": say}


def init_case(cfg, con, deck_id: int) -> Path | None:
    """The EGRID of a deck's initialisation view, if it has been made."""
    f = folder_of(cfg, con, deck_id)
    stem = case_stem(f)                              # the case the gate checks (#341)
    return f / f"{stem}.EGRID" if stem and (f / f"{stem}.EGRID").is_file() else None


def after_build(cfg, con, deck_id: int) -> dict:
    """Make the initialisation view right after a deck build; never fails the build."""
    try:
        v = build_init_view(cfg, con, deck_id)
        return {"init_view": {k: v[k] for k in ("folder", "in_place", "units", "checks", "hydrocarbon_pv_fraction",
                                                "view_sha256")},     # auto_accept compares it (#336, #341 review)
                "init_view_say": " " + v["spoken_summary"]}
    except Exception as e:  # noqa: BLE001
        msg = getattr(e, "message", None) or f"{type(e).__name__}: {e}"
        from ..sim.memory import NOT_ENOUGH_MEMORY
        return {"init_view_error": msg,
                "init_view_say": f" {msg}" if getattr(e, "code", None) == NOT_ENOUGH_MEMORY else ""}
