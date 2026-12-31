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

Fluid in place from the cells (#608): Flow is also asked for its per-cell formation volume factors (BO, BG, BW) and the
pore volume at pressure it uses for its own fluids in place (RPORV), and for its split in-place vectors. Core sums
PV·S/B per phase (with Rs and Rv for dissolved gas and vaporized oil) over the field and each FIPNUM region and sets
the sums beside Flow's: differences reported, never judged. Flow's PVT evaluation is not checked.

Pressure and saturations against depth (#609): per EQLNUM region, the active cells binned by depth, one bin the
region's median cell thickness, with each bin's minimum, maximum and pore-volume-weighted mean, beside the region's
datum and contacts as stored; phase densities, saturation pressures and a hydrostatic profile beside them (#751).

Region and table references (#618): each SATNUM, PVTNUM, EQLNUM and ROCKNUM value the active cells hold, beside the
tables the deck's stored fluid and res versions hold for that number. A value with cells but a missing table fails; a
table no cell uses is reported only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

from ..core.errors import INVALID_INPUT, NOT_FOUND, ToolError
from ..sim.runner import prepare

FIELD_VECTORS = ["FOIP", "FGIP", "FWIP", "FPR"]
REGION_VECTORS = ["ROIP", "RGIP", "RWIP", "RPR"]
SPLIT_FIELD = ["FOIPL", "FOIPG", "FGIPG", "FGIPL"]      # Flow's liquid / vaporized oil, free / dissolved gas (#608)
SPLIT_REGION = ["ROIPL", "ROIPG", "RGIPG", "RGIPL"]
# the initial state, Flow's FVFs and its pore volume (#608), its phase densities and saturation pressures (#751)
RESTART_ASK = " 'BASIC=2' 'BO' 'BG' 'BW' 'RPORV' 'DEN' 'PBPD' /"
# What Flow writes for 'BO' etc.: 1OVERBO (OPM 2026.10 and before), and BO as well from later versions (#608)
FVF_ARRAYS = ("BO", "BG", "BW", "1OVERBO", "1OVERBG", "1OVERBW")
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


MISSING = "missing"     # what a recorded file gone is recorded as (#352)
_READERS = ("INCLUDE", "IMPORT", "GDFILE", "RESTART")    # the keywords whose record names a file Flow reads
_WATCH = tuple(k.encode() for k in (*_READERS, "PATHS"))
_KEYWORD = re.compile(r"[A-Za-z][A-Za-z0-9_+-]{0,7}")
_FLAGS = ("UNIFIN", "FMTIN")          # RUNSPEC: which restart file RESTART reads


def _names_files(path: Path) -> bool:
    """Whether a file names any keyword that reads a file (or PATHS), case ignored: read in chunks, so a large grid
    file without one costs a pass at disk speed and nothing more (#352 review)."""
    tail = b""
    with open(path, "rb") as fh:
        while block := fh.read(1 << 23):
            chunk = (tail + block).upper()
            if any(w in chunk for w in _WATCH):
                return True
            tail = chunk[-8:]
    return False


def _tokens(line: str) -> list[tuple[str, bool]]:
    """A line's tokens, its comment ('--' outside quotes) left out: (text, quoted); '/' ends a record."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c.isspace():
            i += 1
        elif line.startswith("--", i):
            break
        elif c in "'\"":
            k = line.find(c, i + 1)
            k = n if k < 0 else k
            out.append((line[i + 1:k], True))
            i = k + 1
        elif c == "/":
            out.append(("/", False))
            i += 1
        else:
            k = i
            while k < n and not line[k].isspace() and line[k] not in "/'\"" and not line.startswith("--", k):
                k += 1
            out.append((line[i:k], False))
            i = k
    return out


def _events(path: Path):
    """A deck file's keywords and records, in order, as OPM reads them (#352 review): ("keyword", NAME) for a line
    that holds one keyword alone (its first 8 characters, case ignored), ("record", [token, ...]) for each record
    after a keyword that reads a file or PATHS (a record ends at '/', and an empty one ends PATHS). It reads all of
    the file, SKIP blocks and what follows END too: it only adds to what OPM lists (_written)."""
    text = path.read_text(encoding="latin-1")
    current, record = None, []
    for line in text.splitlines():
        toks = _tokens(line)
        if not toks:
            continue
        if len(toks) == 1 and not toks[0][1] and _KEYWORD.fullmatch(toks[0][0]) and not record:
            name = toks[0][0][:8].upper()
            current = name if name in (*_READERS, "PATHS") else None
            if current or name in _FLAGS:
                yield "keyword", name
            continue
        if current is None:
            continue
        for text_, quoted in toks:
            if text_ == "/" and not quoted:
                if current != "PATHS":           # the keyword's one record
                    yield "record", record
                    current = None
                elif record:                      # an alias
                    yield "record", record
                else:                             # an empty record ends PATHS
                    current = None
                record = []
            else:
                record.append(text_)


def _written(deck_path: Path):
    """What OPM's list of the files a deck reads (_flow_reads) doesn't give, from the deck's text (#352 review):
    INCLUDE paths as written (Flow lists real paths: a link re-pointed is seen only by the path written; a file of
    comments only isn't listed), and the files Flow reads as binary: the last GDFILE, each IMPORT, the restart file
    RESTART selects (UNIFIN, FMTIN, its report step). Followed through every file the deck includes, in Flow's order.
    A path is read as OPM reads it (trimmed, backslashes made slashes, a PATHS alias put in, a relative path against
    the deck's folder). Only adds, and never refuses a deck: it reads SKIP blocks and past END, which Flow may not.
    Yields (key, path) for each such file that exists outside the deck's folder (or one the walk leaves out at its
    top). An INCLUDE leaving the folder by a relative path is the dry run's to judge (it lands beside its folder)."""
    from ..sim.runner import LOG, OUTPUTS
    deck = Path(deck_path).resolve()
    root = deck.parent
    aliases: dict[str, str] = {}
    flags, gdfile, found, open_ = set(), None, {}, set()

    def where(raw: str) -> str:
        name = raw.strip().replace("\\", "/")
        head, _, rest = name.partition("/")
        if head.startswith("$") and head[1:] in aliases:
            name = aliases[head[1:]] + ("/" + rest if rest else "")
        return name

    def add(name: str):
        path = Path(name) if os.path.isabs(name) else root / name
        if not path.is_file():
            return
        real = Path(os.path.realpath(path))
        walked = real.is_relative_to(root) and not (real.parent == root and (
            real.suffix.upper() in OUTPUTS or real.name == LOG))
        if walked and (not os.path.isabs(name) or os.path.normpath(name) == str(real)):
            return                               # the walk hashes it, under the path it was reached by
        found.setdefault(name if os.path.isabs(name) else str(real), path)   # as written: a link re-pointed shows

    def follow(f: Path) -> None:
        nonlocal gdfile
        key = os.path.realpath(f)
        if key in open_ or (f != deck and not _names_files(f)):
            return
        open_.add(key)
        try:
            kw = None
            for kind, value in _events(f):
                if kind == "keyword":
                    if value in _FLAGS:
                        flags.add(value)
                    kw = value
                    continue
                if kw == "PATHS":
                    if len(value) >= 2:
                        aliases.setdefault(value[0], value[1])
                    continue
                if not value:
                    continue
                name = where(value[0])
                if kw == "INCLUDE":
                    if not os.path.isabs(name) and Path(os.path.normpath(name)).parts[:1] == ("..",):
                        continue                 # _flow_reads refuses it if Flow reads it
                    add(name)
                    path = Path(name) if os.path.isabs(name) else root / name
                    if path.is_file():
                        follow(path)
                elif kw == "GDFILE":
                    gdfile = name                    # Flow uses the last
                elif kw == "IMPORT":
                    add(name)
                elif kw == "RESTART" and len(value) > 1 and value[1].isdigit():
                    fmt = "FMTIN" in flags
                    add(f"{name}.{'FUNRST' if fmt else 'UNRST'}" if "UNIFIN" in flags else
                        f"{name}.{'F' if fmt else 'X'}{int(value[1]):04d}")
        finally:
            open_.discard(key)
    follow(deck)
    if gdfile:
        add(gdfile)
    yield from found.items()


_DBG_READ = re.compile(r"Reading\s+\S+\s+in\s+(.+?)\s+line\s+\d+\s*$")


def _flow_reads(deck_path: Path, out: Path, flow_bin: str, options, timeout: int) -> list[str]:
    """The files OPM reads keywords from in the whole deck (#352 review): Flow's dry run on the deck, prepared as a
    run's folder is, logs 'Reading <KEYWORD> in <file> line <n>' for each. Returns the real paths of those outside
    the deck's folder (or left out at its top by the walk). One reached by a relative path that leaves the folder
    (it lands beside the dry run's folder) can't be checked: no view."""
    from ..sim.runner import LOG, OUTPUTS
    exe = shutil.which(flow_bin)
    if not exe:
        raise ToolError(INVALID_INPUT, f"the initialisation view needs the OPM Flow binary ([paths] flow_bin = "
                                       f"{flow_bin} is not on PATH)")
    deck = Path(deck_path).resolve()
    root = deck.parent
    dry = out.parent / f".{out.name}.reads"
    shutil.rmtree(dry, ignore_errors=True)
    try:
        copy = prepare(deck, dry)
        log = dry / "run.log"
        with open(log, "w") as fh:
            r = subprocess.run([exe, str(copy), f"--output-dir={dry}", "--enable-dry-run=true", *options],
                               stdout=fh, stderr=subprocess.STDOUT, cwd=dry, timeout=timeout)
        dbg = dry / f"{copy.stem}.DBG"
        if r.returncode != 0 or not dbg.is_file():
            tail = log.read_text(errors="replace").strip().splitlines()[-8:]
            raise ToolError("INIT_VIEW_FAILED", "OPM Flow could not read the whole deck (a dry run): "
                            + " | ".join(tail), {"deck": str(deck)})
        out_keys, away = set(), []
        for line in dbg.read_text(errors="replace").splitlines():
            m = _DBG_READ.search(line)
            if not m:
                continue
            real = Path(os.path.realpath(dry / m.group(1)))
            if real.is_relative_to(dry):
                continue                         # the deck's copy
            if real.is_relative_to(root):
                if real.parent == root and (real.suffix.upper() in OUTPUTS or real.name == LOG):
                    out_keys.add(str(real))       # the walk leaves it out
                continue
            if real.is_relative_to(dry.parent):
                away.append(real.name)
                continue
            out_keys.add(str(real))
        if away:
            raise ToolError(INVALID_INPUT, f"the deck INCLUDEs files outside its folder by a relative path "
                                           f"({', '.join(sorted(set(away))[:5])}): its runs would read them from "
                                           "their own folder. Give an absolute path, or keep the file beside the deck")
        return sorted(out_keys)
    finally:
        shutil.rmtree(dry, ignore_errors=True)


def recorded(cfg, deck_path: Path, out: Path, options, timeout: int = 1800) -> list[str]:
    """The files outside the deck's folder a view records (#352): OPM's list (_flow_reads), and what it doesn't give
    (_written)."""
    keys = set(_flow_reads(deck_path, out, cfg.flow_bin, options, timeout))
    keys.update(key for key, _ in _written(deck_path))
    return sorted(keys)


def inputs(deck_path: Path, recorded: list[str] | tuple = ()) -> dict[str, str]:
    """The sha256 of every file a run can read beside its deck file, by path relative to the folder, the target of
    every link there (by its path and "/"), and those of the files outside the folder a view records (recorded, by
    their absolute path; MISSING for one gone, #352). Only the folder is walked: what the deck reads outside it was
    listed when the view was made (a change to the deck or an include changes their hash first)."""
    out = {rel: target if p is None else sha256_of(p) for rel, p, target in _input_files(deck_path)}
    for key in recorded:
        out[key] = sha256_of(Path(key)) if Path(key).is_file() else MISSING
    return dict(sorted(out.items()))


def stamps(deck_path: Path, recorded: list[str] | tuple = ()) -> dict:
    """The size and modification time of the files inputs() hashes: cheap enough to read again just before a
    decision's transaction, to see one changed since they were hashed (#349)."""
    out = {}
    for rel, p, target in _input_files(deck_path):
        if p is None:
            out[rel] = target
        else:
            st = p.stat()
            out[rel] = (st.st_size, st.st_mtime_ns)
    for key in recorded:                     # the files outside the folder the view records (#352)
        try:
            st = os.stat(key)
            out[key] = (st.st_size, st.st_mtime_ns)
        except OSError:
            out[key] = MISSING
    return dict(sorted(out.items()))


def outside(inputs_: dict) -> list[str]:
    """The files outside the deck's folder a record holds: its absolute keys (#352)."""
    return [k for k in inputs_ if k.startswith("/")]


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
    i_sol = _section_index(head, "SOLUTION")       # restarts asked for here too, so Flow writes report step 0 (#394)
    if i_sol is not None:
        head = head[:i_sol + 1] + ["RPTRST", RESTART_ASK, ""] + head[i_sol + 1:]
    tail = ["-- Initialisation view (arsnt): the deck at time zero. SUMMARY and SCHEDULE replaced:",
            "-- fluids in place, no wells, one 1e-4 day step so Flow writes the initial state. Not for simulation.",
            "SUMMARY", *FIELD_VECTORS, *SPLIT_FIELD, *[x for v in (*REGION_VECTORS, *SPLIT_REGION) for x in (v, "/")],
            "SCHEDULE", "RPTRST", RESTART_ASK, "TSTEP", f" {STEP_DAYS:g} /", "END"]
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
    """Report step 0 and the fluids in place at time 0 of an initialisation (or any) run folder. A restart file that
    begins later (an older Flow, for a deck asking for restarts only in SCHEDULE) has no initial state: refused, never
    read at its first step instead (#394)."""
    from opm.io.ecl import EclFile, ESmry
    from .roundtrip import _restart, not_time_zero
    folder = Path(folder)
    stem = next(folder.glob("*.UNRST")).stem
    why = not_time_zero(folder, stem)
    if why:
        raise ToolError("INIT_VIEW_FAILED", f"no initial state in {folder}: {why}")
    rst = _restart(folder / f"{stem}.UNRST")
    step = 0
    names = [a[0] for a in rst.arrays(step)]
    state = {k: np.asarray(rst[k, step], dtype=float)
             for k in ("PRESSURE", "SWAT", "SGAS", "RS", "RV", "RPORV", *FVF_ARRAYS, *DENSITY_PHASES,
                       *SATURATION_PRESSURES) if k in names}
    init = EclFile(str(folder / f"{stem}.INIT"))
    # PORV covers every cell; DEPTH, DZ and the region arrays only the active ones, as the restart arrays do
    static = {a[0]: np.asarray(init[a[0]], dtype=float) for a in init.arrays
              if a[0] in ("PORV", "DEPTH", "DZ", "EQLNUM", "FIPNUM", "SATNUM", "PVTNUM", "ROCKNUM", "SWCR")}
    init_names = [a[0] for a in init.arrays]
    logihead = [bool(x) for x in init["LOGIHEAD"]] if "LOGIHEAD" in init_names else None     # #638 D4
    endpoint_arrays = [k for k in ENDPOINT_ARRAYS if k in init_names]
    dims = [int(x) for x in init["INTEHEAD"][8:11]] if "INTEHEAD" in init_names else None      # NX, NY, NZ (#642)
    system = UNIT_SYSTEMS.get(int(init["INTEHEAD"][2])) if "INTEHEAD" in init_names else None       # #743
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
    split: dict = {"field": {}, "regions": {}, "units": {}}             # #608: kept apart from what views list
    for k in sorted(keys):
        m = re.match(r"^(ROIP|RGIP|RWIP|RPR):(\d+)$", k)
        if m:
            regions.setdefault(int(m.group(2)), {})[m.group(1)] = float(smry[k][0])
        m = re.match(r"^(ROIP|RGIP|RWIP|ROIPL|ROIPG|RGIPG|RGIPL):(\d+)$", k)
        if m:
            split["regions"].setdefault(int(m.group(2)), {})[m.group(1)] = float(smry[k][0])
    for k in ("FOIP", "FGIP", "FWIP", *SPLIT_FIELD):
        if k in keys:
            split["field"][k] = float(smry[k][0])
            try:
                split["units"][k] = smry.units(k)
            except Exception:  # noqa: BLE001
                pass
    return {"stem": stem, "unit_system": system, "state": state, "static": static, "in_place": in_place,
            "units": units, "regions": regions,
            "split": split, "logihead": logihead, "endpoint_arrays": endpoint_arrays, "dims": dims}


# ---- #608: fluid in place from the initialized cells, beside Flow's

FIP_COMPONENTS = (       # name, Flow's field vector, region vector, the arrays it needs, what it sums
    ("oil_liquid", "FOIPL", "ROIPL", ("RPORV", "BO"), "PV·So/Bo"),
    ("oil_vaporized", "FOIPG", "ROIPG", ("RPORV", "SGAS", "BG", "RV"), "PV·Sg·Rv/Bg"),
    ("oil_total", "FOIP", "ROIP", ("RPORV", "BO"), "PV·So/Bo + PV·Sg·Rv/Bg (the second where RV is)"),
    ("gas_free", "FGIPG", "RGIPG", ("RPORV", "SGAS", "BG"), "PV·Sg/Bg"),
    ("gas_dissolved", "FGIPL", "RGIPL", ("RPORV", "BO", "RS"), "PV·So·Rs/Bo"),
    ("gas_total", "FGIP", "RGIP", ("RPORV", "SGAS", "BG"), "PV·Sg/Bg + PV·So·Rs/Bo (the second where RS is)"),
    ("water", "FWIP", "RWIP", ("RPORV", "SWAT", "BW"), "PV·Sw/Bw"),
)
FIP_BASIS = {
    "pore_volume": "RPORV: Flow's pore volume at the cell's pressure, the one its own fluids in place use",
    "formation_volume_factors": "Flow's per-cell values at report step 0: its 1OVERBO, 1OVERBG, 1OVERBW where "
                                "written (the reciprocals its own fluids in place use), else BO, BG, BW",
    "oil_saturation": "1 - SWAT - SGAS (a phase not written counts 0), as Flow reads a restart",
    "pvt_evaluation": "not evaluated: Flow's formation volume factors are used, not Core's own (#608 D2)",
    "judged": False,
}


# ---- #609: pressure and saturations against depth, per equilibration region

PROFILE_QUANTITIES = ("PRESSURE", "SWAT", "SGAS", "SOIL")
UNIT_SYSTEMS = {1: "METRIC", 2: "FIELD", 3: "LAB"}                              # INTEHEAD's third item
RATIO_UNITS = {"METRIC": {"RS": "sm3/sm3", "RV": "sm3/sm3"}, "FIELD": {"RS": "Mscf/stb", "RV": "stb/Mscf"},
               "LAB": {"RS": "scc/scc", "RV": "scc/scc"}}
RATIO_PHASES = {"RS": ("SOIL", "oil"), "RV": ("SGAS", "free gas")}              # the phase a ratio belongs to (#743)
# #751: Flow's density of each phase, and its bubble and dew point, with the phase each belongs to
DENSITY_PHASES = {"OIL_DEN": ("SOIL", "oil"), "GAS_DEN": ("SGAS", "free gas"), "WAT_DEN": ("SWAT", "water")}
SATURATION_PRESSURES = {"PBUB": ("SOIL", "oil"), "PDEW": ("SGAS", "free gas")}
SATURATION_PRESSURE_NEEDS = {"PBUB": "RS", "PDEW": "RV"}  # without it, what Flow writes is no saturation pressure
DENSITY_UNITS = {"METRIC": "kg/m3", "FIELD": "lb/ft3", "LAB": "g/cc"}
# standard gravity: bar per m per kg/m3; psi per ft per lb/ft3; atm per cm per g/cc
GRAVITY = {"METRIC": 9.80665e-5, "FIELD": 1.0 / 144.0, "LAB": 980.665 / 1013250.0}
HYDROSTATIC_BASIS = {
    "starts_at": "the datum depth and pressure the res model stores",
    "density": "Flow's own, over the region's cells that have the phase, interpolated by depth; beyond the last of "
               "them the nearest is used (a column's extrapolated says so)",
    "columns": "gas above the GOC, oil between the contacts, water below the OWC, with the stored capillary "
               "pressures at the contacts",
    "difference": "Flow's PRESSURE minus the profile. PRESSURE is the oil phase's, so in the water and gas columns it "
                  "includes the cell's capillary pressure, which isn't corrected for",
    "checks": "the datum, the contacts and the pressure trend; not the densities, which are Flow's",
    "judged": False,
}
SATURATION_TOL = 1e-6    # the restart is single precision: a saturation this close to 0 or 1 is 0 or 1 (#743)
SATURATION_BINS = 20


def _snap(x: np.ndarray) -> np.ndarray:
    """Saturations with those within SATURATION_TOL of 0 or 1 set to it; any other value is left as it is."""
    return np.where(np.abs(x) <= SATURATION_TOL, 0.0, np.where(np.abs(x - 1.0) <= SATURATION_TOL, 1.0, x))


def _of_phase(phases: dict, st: dict, q: dict, n: int, needs: dict | None = None) -> tuple[dict, dict]:
    """The arrays of `phases` (RS and RV, #743) with the saturation of the phase each belongs to, and why one isn't
    given: `needs` names another array without which one means nothing (#751)."""
    have, missing = {}, {}
    for name, (sat, phase) in phases.items():
        need = (needs or {}).get(name)
        if need and need not in st:
            missing[name] = f"Flow wrote no {need} in the initial state"
        elif name not in st:
            missing[name] = f"Flow wrote no {name} in the initial state"
        elif st[name].size != n:
            missing[name] = f"{name} doesn't cover the same active cells as PRESSURE"
        elif sat not in q:
            missing[name] = f"no {sat} in the initial state, so the cells with {phase} aren't known"
        else:
            have[name] = (st[name], _snap(q[sat]))
    return have, missing


def _ratio_stats(x: np.ndarray, sat: np.ndarray, pv: np.ndarray) -> dict:
    """_stats over the cells that have the phase; those without it, or whose saturation isn't finite, are counted."""
    known = np.isfinite(sat)
    there = known & (sat > 0)
    return {**_stats(x[there], pv[there]), "phase_absent": int((known & ~there).sum()),
            "phase_unknown": int((~known).sum())}


def _stats(x: np.ndarray, pv: np.ndarray) -> dict:
    """Minimum, maximum and pore-volume-weighted mean over the finite values; the others counted."""
    ok = np.isfinite(x)
    out = {"min": None, "max": None, "pv_mean": None, "non_finite": int((~ok).sum())}
    if ok.any():
        w = pv[ok]
        out["min"], out["max"] = float(x[ok].min()), float(x[ok].max())
        out["pv_mean"] = float((w * x[ok]).sum() / w.sum()) if w.sum() > 0 else None
    return out


def _no_profile(reason: str) -> dict:
    return {"status": "not_available", "reason": reason, "columns": []}


def _hydrostatic(depth: np.ndarray, contact: dict | None, dens: dict, missing: dict, system: str | None
                 ) -> tuple[dict, np.ndarray | None]:
    """One region's hydrostatic pressure at its cells' depths (#751 D3), from the datum through the contacts, or why
    there is none. `dens`: per DENSITY_PHASES name, (density, saturation) of the region's cells."""
    if not contact:
        return _no_profile("the res model stores no contacts for this region"), None
    if system not in GRAVITY:
        return _no_profile("the run's unit system isn't known"), None
    datum, start = contact.get("datum_depth"), contact.get("datum_pressure")
    if datum is None or start is None:
        return _no_profile("the res model stores no datum depth or pressure for this region"), None
    goc = -np.inf if contact.get("goc_depth") is None else float(contact["goc_depth"])
    owc = np.inf if contact.get("owc_depth") is None else float(contact["owc_depth"])
    if goc > owc:
        return _no_profile(f"the stored GOC ({goc:g}) is below the OWC ({owc:g})"), None
    if not np.isfinite(depth).all():
        return _no_profile("a cell's depth isn't finite"), None
    datum, lo, hi = float(datum), min(float(depth.min()), float(datum)), max(float(depth.max()), float(datum))
    wanted = np.append(depth, datum)                         # nodes too: between nodes the pressure isn't linear
    nodes, steps, columns = [], [], []                       # depths, and the pressure gained from each to the next
    for name, top, bottom in (("GAS_DEN", lo, min(goc, hi)), ("OIL_DEN", max(goc, lo), min(owc, hi)),
                              ("WAT_DEN", max(owc, lo), hi)):
        if bottom <= top:
            continue
        phase = DENSITY_PHASES[name][1].removeprefix("free ")
        where = f"the {phase} column from {top:g} to {bottom:g}"
        if name not in dens:
            return _no_profile(f"no density for {where}: {missing[name]}"), None
        rho, sat = dens[name]
        there = np.isfinite(sat) & (sat > 0) & np.isfinite(rho)
        if not there.any():
            return _no_profile(f"no density for {where}: no cell of the region has {phase}"), None
        at, inv, count = np.unique(depth[there], return_inverse=True, return_counts=True)
        mean = np.bincount(inv, weights=rho[there]) / count
        inner = np.concatenate([at, wanted])
        z = np.unique(np.concatenate([[top], inner[(inner > top) & (inner < bottom)], [bottom]]))
        r = np.interp(z, at, mean)
        gained = 0.5 * (r[1:] + r[:-1]) * np.diff(z)
        z = z[1:] if nodes else z                            # the contact is the last column's node already
        nodes.append(z)
        steps.append(gained)
        columns.append({"phase": phase, "top": top, "bottom": bottom, "density_cells": int(there.sum()),
                        "density_top": float(at[0]), "density_bottom": float(at[-1]),
                        "extrapolated": bool(top < at[0] or bottom > at[-1])})
    if not nodes:                                            # every cell at the datum
        return {"status": "available", "reason": None, "columns": []}, np.full(depth.size, float(start))
    z = np.concatenate(nodes)
    p = np.concatenate([[0.0], np.cumsum(np.concatenate(steps))]) * GRAVITY[system]

    def level(d):
        """The capillary pressures passed: Pg = Po + Pcog above the GOC, Pw = Po - Pcow below the OWC."""
        return np.where(d < goc, contact.get("pcog_at_goc") or 0.0,
                        np.where(d > owc, -(contact.get("pcow_at_owc") or 0.0), 0.0))
    out = np.interp(depth, z, p) + level(depth)
    return ({"status": "available", "reason": None, "columns": columns},
            out + float(start) - float(np.interp(datum, z, p)) - float(level(np.asarray(datum))))


def depth_bins(depth: np.ndarray, dz: np.ndarray | None) -> tuple[float, float, np.ndarray] | None:
    """One region's bins (#609 D2): their thickness (its median DZ), the shallowest cell centre, where they start, and
    each cell's bin; None without a positive thickness."""
    step = float(np.median(dz)) if dz is not None and dz.size else None
    if step is None or not np.isfinite(step) or step <= 0:
        return None
    top = float(depth.min())
    return step, top, np.floor((depth - top) / step).astype(int)


NO_THICKNESS = "no positive median cell thickness (INIT's DZ)"


def depth_profiles(s: dict, contacts: list[dict]) -> dict:
    """Report step 0 per EQLNUM region, binned by cell-centre depth (#609 D1-D4). A bin is the region's median active
    cell thickness (INIT's DZ); the first starts at its shallowest cell centre. Bins without a cell are left out.
    With Flow's phase densities, a hydrostatic profile from the stored datum and contacts beside its pressure (#751)."""
    st, sta = s["state"], s["static"]
    porv = sta.get("PORV")
    if porv is None or "DEPTH" not in sta or "PRESSURE" not in st:
        return {"status": "not_available", "reason": "the initial state has no PORV, DEPTH or PRESSURE"}
    active = porv > 0
    n = int(active.sum())

    def per_cell(name):
        a = sta.get(name)
        if a is None:
            return None
        return a[active] if a.size == porv.size else a if a.size == n else None
    depth, dz, eqln = per_cell("DEPTH"), per_cell("DZ"), per_cell("EQLNUM")
    if depth is None or st["PRESSURE"].size != n:
        return {"status": "not_available", "reason": "DEPTH and the restart arrays don't cover the same active cells"}
    if "RPORV" in st and st["RPORV"].size == n:
        pv, pv_name = st["RPORV"], "RPORV"
    else:
        pv, pv_name = porv[active], "PORV"
    zero = np.zeros(n)
    sw = st["SWAT"] if "SWAT" in st and st["SWAT"].size == n else None
    sg = st["SGAS"] if "SGAS" in st and st["SGAS"].size == n else None
    q = {"PRESSURE": st["PRESSURE"], "SWAT": sw, "SGAS": sg,
         "SOIL": 1.0 - (sw if sw is not None else zero) - (sg if sg is not None else zero)
         if sw is not None or sg is not None else None}
    q = {k: v for k, v in q.items() if v is not None}
    ratios, ratios_missing = _of_phase(RATIO_PHASES, st, q, n)
    dens, dens_missing = _of_phase(DENSITY_PHASES, st, q, n)
    psat, psat_missing = _of_phase(SATURATION_PRESSURES, st, q, n, SATURATION_PRESSURE_NEEDS)
    by_phase = {**ratios, **dens, **psat}
    system = s.get("unit_system")
    ratio_units = RATIO_UNITS.get(system) or {}
    eql = eqln.astype(int) if eqln is not None else np.ones(n, dtype=int)
    by_region = {int(c.get("eqlnum", 1)): c for c in contacts}
    regions = []
    for r in sorted(int(x) for x in np.unique(eql)):
        sel = eql == r
        c = by_region.get(r)
        ref = ({"datum_depth": c.get("datum_depth"), "datum_pressure": c.get("datum_pressure"),
                "owc_depth": c.get("owc_depth"), "goc_depth": c.get("goc_depth")} if c else None)
        row = {"eqlnum": r, "cells": int(sel.sum()), "contacts": ref,
               "contacts_reason": None if c else "the res model stores no contacts for this region"}
        row["hydrostatic"], ph = _hydrostatic(depth[sel], c, {k: (v[sel], sat[sel]) for k, (v, sat) in dens.items()},
                                              dens_missing, system)
        cut = depth_bins(depth[sel], dz[sel] if dz is not None else None)
        if cut is None:
            regions.append({**row, "status": "not_available", "bin_thickness": None, "bins": [],
                            "reason": NO_THICKNESS})
            continue
        step, top, idx = cut
        bins = []
        for b in np.unique(idx):
            m = idx == b
            w = pv[sel][m]
            bins.append({"top": top + b * step, "bottom": top + (b + 1) * step, "cells": int(m.sum()),
                         "pore_volume": float(w.sum()),
                         **{k: _stats(v[sel][m], w) for k, v in q.items()},
                         **{k: _ratio_stats(v[sel][m], sat[sel][m], w) for k, (v, sat) in by_phase.items()},
                         **({"HYDROSTATIC": _stats(ph[m], w),
                             "PRESSURE_DIFFERENCE": _stats(q["PRESSURE"][sel][m] - ph[m], w)}
                            if ph is not None else {})})
        regions.append({**row, "status": "available", "bin_thickness": step, "bins": bins})
    return {"status": "available", "pore_volume": pv_name, "quantities": list(q),
            "ratio_quantities": list(ratios), "ratios_not_available": ratios_missing,
            "density_quantities": list(dens), "densities_not_available": dens_missing,
            "saturation_pressures": list(psat), "saturation_pressures_not_available": psat_missing,
            "saturation_tolerance": SATURATION_TOL,
            "units": {"pressure": (s.get("units") or {}).get("FPR"), **{k: ratio_units.get(k) for k in ratios},
                      **({"density": DENSITY_UNITS.get(system)} if dens else {})},
            "soil": "1 - SWAT - SGAS (a phase not written counts 0), as Flow reads a restart",
            "hydrostatic_profile": "per region, under hydrostatic: computed, or not and why (#751)",
            "hydrostatic_basis": dict(HYDROSTATIC_BASIS),
            "judged": False, "regions": regions}


# ---- #743: how the initial saturations are distributed, per equilibration region

def saturation_distributions(s: dict) -> dict:
    """Report step 0's SWAT, SGAS and SOIL per EQLNUM region in equal bins from 0 to 1 (the last includes 1), by cells
    and pore volume. A value outside 0 to 1, or not finite, is counted apart and never moved into a bin."""
    st, sta = s["state"], s["static"]
    porv = sta.get("PORV")
    if porv is None:
        return {"status": "not_available", "reason": "the initial state has no PORV"}
    active = porv > 0
    n = int(active.sum())
    sats, missing = {}, {}
    for k in ("SWAT", "SGAS"):
        if k not in st:
            missing[k] = f"Flow wrote no {k} in the initial state"
        elif st[k].size != n:
            missing[k] = f"{k} doesn't cover the same active cells as PORV"
        else:
            sats[k] = st[k]
    if not sats:
        return {"status": "not_available", "reason": "; ".join(missing.values())}
    sats["SOIL"] = 1.0 - sum(sats.values())
    if "RPORV" in st and st["RPORV"].size == n:
        pv, pv_name = st["RPORV"], "RPORV"
    else:
        pv, pv_name = porv[active], "PORV"
    eqln = sta.get("EQLNUM")
    if eqln is not None:
        eqln = eqln[active] if eqln.size == porv.size else eqln if eqln.size == n else None
    eql = eqln.astype(int) if eqln is not None else np.ones(n, dtype=int)

    def tally(mask, w):
        return {"cells": int(mask.sum()), "pore_volume": float(w[mask].sum())}
    regions = []
    for r in sorted(int(x) for x in np.unique(eql)):
        sel = eql == r
        w = pv[sel]
        row = {}
        for k, a in sats.items():
            x = _snap(a[sel])
            ok = np.isfinite(x)
            low, high = ok & (x < 0), ok & (x > 1)
            inside = ok & ~low & ~high
            i = np.minimum((x[inside] * SATURATION_BINS).astype(int), SATURATION_BINS - 1)
            row[k] = {"cells": np.bincount(i, minlength=SATURATION_BINS).tolist(),
                      "pore_volume": np.bincount(i, weights=w[inside], minlength=SATURATION_BINS).tolist(),
                      "below_0": tally(low, w), "above_1": tally(high, w), "non_finite": tally(~ok, w)}
        regions.append({"eqlnum": r, "cells": int(sel.sum()), "pore_volume": float(w.sum()), "saturations": row})
    return {"status": "available", "pore_volume": pv_name, "quantities": list(sats), "not_available": missing,
            "edges": [b / SATURATION_BINS for b in range(SATURATION_BINS + 1)], "saturation_tolerance": SATURATION_TOL,
            "soil": "1 - SWAT - SGAS (a phase not written counts 0), as Flow reads a restart",
            "judged": False, "regions": regions}


# ---- #618: each region number names a table the deck has

# the array, and the stored tables (model, table, its region column) a value of it names; rock is added by selector
REFERENCE_TABLES = {
    "SATNUM": [("res", t, "satnum") for t in ("swof", "sgof", "swfn", "sgfn", "sof3")],
    "PVTNUM": [("fluid", t, "pvtnum") for t in ("pvto", "pvdo", "pvtg", "pvdg", "pvtw", "density")],
    "EQLNUM": [("res", "contacts", "eqlnum"), ("fluid", "rsvd", "eqlnum"), ("fluid", "pbvd", "eqlnum")],
    "ROCKNUM": [],
}


def stored_tables(con, deck: dict) -> dict:
    """Per region array, per table kind the deck's stored versions hold, the region numbers it has (#618 D2). Rock
    records go with the array the res version selects them by (rock_selector: PVTNUM, or ROCKNUM, #485)."""
    vids = {"fluid": deck.get("fluid_version_id"), "res": deck.get("res_version_id")}
    sel = None
    if vids["res"]:
        r = con.execute("SELECT rock_selector FROM res_model_versions WHERE id = ?", (vids["res"],)).fetchone()
        sel = (r[0] if r else None) or "PVTNUM"
    out = {}
    for array, kinds in REFERENCE_TABLES.items():
        kinds = kinds + ([("res", "rock", "region")] if sel == array else [])
        held = {}
        for model, table, col in kinds:
            if not vids[model]:
                continue
            nums = sorted({int(r[0]) for r in con.execute(
                f"SELECT DISTINCT {col} FROM {table} WHERE version_id = ?", (vids[model],))})
            if nums:
                held[table] = nums
        out[array] = held
    return {"tables": out, "rock_selector": sel}


def region_references(s: dict, stored: dict) -> dict:
    """Each region number the active cells hold, beside the stored tables for it (#618 D1-D4). Per array the table
    kinds are those the models hold for any number: a value with cells that lacks one fails; a table number no cell
    uses is listed, without a status. An array the INIT doesn't write counts as region 1, as Flow reads it."""
    st, sta = s["state"], s["static"]
    porv = sta.get("PORV")
    if porv is None:
        return {"status": "not_available", "reason": "the INIT file has no PORV, so no active cells"}
    active = porv > 0
    n = int(active.sum())
    if "RPORV" in st and st["RPORV"].size == n:
        pv, pv_name = st["RPORV"], "RPORV"
    else:
        pv, pv_name = porv[active], "PORV"
    arrays = []
    for array in REFERENCE_TABLES:
        held = (stored.get("tables") or {}).get(array) or {}
        if array == "ROCKNUM" and not held and stored.get("rock_selector") != "ROCKNUM":
            continue                                   # rock is selected by PVTNUM: no ROCKNUM to check
        a = sta.get(array)
        written = a is not None and a.size in (porv.size, n)
        vals = (a[active] if a.size == porv.size else a).astype(int) if written else np.ones(n, dtype=int)
        row = {"array": array, "written": written,
               "note": None if written else "not in the INIT file: every active cell counts as region 1, as Flow "
                                            "reads a deck without it"}
        if not held:
            arrays.append({**row, "status": "not_evaluated", "values": [], "unused": [],
                           "reason": "the deck's stored models hold no table selected by " + array})
            continue
        used = sorted(int(v) for v in np.unique(vals))
        values = []
        for v in used:
            m = vals == v
            missing = sorted(k for k, nums in held.items() if v not in nums)
            values.append({"value": v, "cells": int(m.sum()), "pore_volume": float(pv[m].sum()),
                           "tables": {k: v in nums for k, nums in sorted(held.items())},
                           "missing": missing, "status": "fail" if missing else "pass"})
        unused = [{"table": k, "value": x} for k, nums in sorted(held.items()) for x in nums if x not in used]
        arrays.append({**row, "status": "fail" if any(x["status"] == "fail" for x in values) else "pass",
                       "values": values, "unused": unused})
    return {"status": "available", "pore_volume": pv_name, "rock_selector": stored.get("rock_selector"),
            "arrays": arrays}


# ---- #638: do the stored PVT and saturation tables span the initial state?

COVERAGE_TABLES = {      # per region array: (model, table, column, the cell quantity set beside its range)
    "PVTNUM": [("fluid", "pvto", "pressure", "PRESSURE"), ("fluid", "pvto", "rs", "RS"),
               ("fluid", "pvdo", "pressure", "PRESSURE"), ("fluid", "pvtg", "pressure", "PRESSURE"),
               ("fluid", "pvtg", "rv", "RV"), ("fluid", "pvdg", "pressure", "PRESSURE")],
    "SATNUM": [("res", "swof", "sw", "SWAT"), ("res", "swfn", "sw", "SWAT"), ("res", "sgof", "sg", "SGAS"),
               ("res", "sgfn", "sg", "SGAS"), ("res", "sof3", "so", "SOIL")],
}
NO_RANGE = [("PVTNUM", "fluid", "pvtw", "one reference pressure and a compressibility: no pressure range to span")]
# What OPM writes to the INIT for end-point scaling (opm-common WriteInit.cpp ScalingVectors), and LOGIHEAD's item for
# ENDSCALE (VectorItems/logihead.hpp, EndScale = 16): the arrays are written whenever the deck defines them, the flag
# says whether Flow uses them.
ENDPOINT_ARRAYS = ("SWL", "SWCR", "SWU", "SGL", "SGCR", "SGU", "SOWCR", "SOGCR")
LOGIHEAD_ENDSCALE = 16


def stored_ranges(con, deck: dict) -> dict:
    """Per region array, per table and column the deck's stored versions hold, each region number's [min, max]
    (#638 D1-D2); and the tables with no range, with their region numbers."""
    vids = {"fluid": deck.get("fluid_version_id"), "res": deck.get("res_version_id")}
    out = {}
    for array, specs in COVERAGE_TABLES.items():
        col_of = {"PVTNUM": "pvtnum", "SATNUM": "satnum"}[array]
        rows = []
        for model, table, column, quantity in specs:
            if not vids[model]:
                continue
            ranges = {int(r[0]): [float(r[1]), float(r[2])] for r in con.execute(
                f"SELECT {col_of}, MIN({column}), MAX({column}) FROM {table} WHERE version_id = ? GROUP BY {col_of}",
                (vids[model],))}
            if ranges:
                rows.append({"table": table, "column": column, "quantity": quantity, "ranges": ranges})
        out[array] = rows
    none = []
    for array, model, table, why in NO_RANGE:
        if vids[model]:
            nums = sorted(int(r[0]) for r in con.execute(
                f"SELECT DISTINCT {array.lower()} FROM {table} WHERE version_id = ?", (vids[model],)))
            if nums:
                none.append({"array": array, "table": table, "values": nums, "reason": why})
    return {"tables": out, "not_applicable": none}


def table_coverage(s: dict, stored: dict) -> dict:
    """Each region value's initial cells beside its stored tables' ranges (#638): the table's min and max, the cells'
    min and max, and the cells and pore volume below and above it. Reported, not judged (D5). Saturations aren't
    evaluated while end-point scaling is on, or can't be told: Flow then rescales the tables per cell (D4)."""
    st, sta = s["state"], s["static"]
    porv = sta.get("PORV")
    if porv is None:
        return {"status": "not_available", "reason": "the INIT file has no PORV, so no active cells"}
    active = porv > 0
    n = int(active.sum())
    if "RPORV" in st and st["RPORV"].size == n:
        pv, pv_name = st["RPORV"], "RPORV"
    else:
        pv, pv_name = porv[active], "PORV"
    q = {k: st[k] for k in ("PRESSURE", "RS", "RV", "SWAT", "SGAS") if k in st and st[k].size == n}
    if "SWAT" in q or "SGAS" in q:
        q["SOIL"] = 1.0 - q.get("SWAT", np.zeros(n)) - q.get("SGAS", np.zeros(n))     # as #608 reads it
    scaling = endpoint_scaling(s)
    arrays = []
    for array in COVERAGE_TABLES:
        a = sta.get(array)
        written = a is not None and a.size in (porv.size, n)
        vals = (a[active] if a.size == porv.size else a).astype(int) if written else np.ones(n, dtype=int)
        row = {"array": array, "written": written,
               "note": None if written else "not in the INIT file: every active cell counts as region 1, as Flow "
                                            "reads a deck without it"}
        held = (stored.get("tables") or {}).get(array) or []
        if not held:
            arrays.append({**row, "status": "not_evaluated", "tables": [],
                           "reason": "the deck's stored models hold no table selected by " + array})
            continue
        if array == "SATNUM" and scaling is not False:
            why = ("end-point scaling is on (ENDSCALE): Flow rescales the saturation tables per cell, so their stored "
                   "range isn't the one it uses" if scaling else
                   "the INIT file has no LOGIHEAD item for end-point scaling, so whether Flow rescales the saturation "
                   "tables can't be told")
            arrays.append({**row, "status": "not_evaluated", "tables": [], "reason": why})
            continue
        used = sorted(int(v) for v in np.unique(vals))
        tables = []
        for t in held:
            base = {"table": t["table"], "column": t["column"], "quantity": t["quantity"]}
            if t["quantity"] not in q:
                tables.append({**base, "status": "not_evaluated", "values": [],
                               "reason": f"the restart file has no {t['quantity']} at report step 0"
                               if t["quantity"] != "SOIL" else "the restart file has neither SWAT nor SGAS"})
                continue
            rows = []
            for v in used:
                m = vals == v
                if v not in t["ranges"]:
                    rows.append({"value": v, "cells": int(m.sum()), "status": "not_evaluated",
                                 "reason": f"no {t['table']} for {array} {v} (see region_references)"})
                    continue
                lo, hi = t["ranges"][v]
                x, w = q[t["quantity"]][m], pv[m]
                ok = np.isfinite(x)
                below, above = ok & (x < lo), ok & (x > hi)
                rows.append({
                    "value": v, "status": "evaluated", "table_min": lo, "table_max": hi,
                    "cells": int(m.sum()), "pore_volume": float(w.sum()),
                    "cell_min": float(x[ok].min()) if ok.any() else None,
                    "cell_max": float(x[ok].max()) if ok.any() else None,
                    "below_cells": int(below.sum()), "below_pore_volume": float(w[below].sum()),
                    "above_cells": int(above.sum()), "above_pore_volume": float(w[above].sum()),
                    "non_finite": int((~ok).sum()),
                })
            tables.append({**base, "status": "evaluated", "values": rows})
        arrays.append({**row, "status": "evaluated", "tables": tables})
    return {"status": "available", "pore_volume": pv_name, "judged": False,
            "endpoint_scaling": {"on": scaling, "arrays": list(s.get("endpoint_arrays") or [])},
            "units": {"pressure": (s.get("units") or {}).get("FPR")},
            "arrays": arrays, "not_applicable": stored.get("not_applicable") or []}


# ---- #642: the deck's well connections against the initialized grid

# Run in a subprocess (opm.io can abort the process on a deck it can't read). Each well's connections at the first
# report step where it has any, as OPM's Schedule (Flow's own) gives them, in SI; and the SCHEDULE's raw COMPDAT
# records, because the Schedule merges a cell connected twice into one connection (the later record replacing the
# earlier), so a repeat is seen only there. A typed factor of 0 and a defaulted one read alike there, and OPM computes
# both, so the factor checked is the Schedule's.
_CONNECTIONS = r"""
import json, math, sys
from opm.io.parser import Parser, ParseContext
from opm.io.ecl_state import EclipseState
from opm.io.schedule import Schedule
deck = Parser().parse(sys.argv[1], ParseContext())
sch = Schedule(deck, EclipseState(deck))
dates = list(sch.reportsteps)
names = list(sch.well_names("*"))
wells = {}
for step in range(len(dates)):
    for w in sch.get_wells(step):
        row = wells.setdefault(w.name, {"name": w.name, "defined_step": step, "connections_step": None,
                                        "connections": []})
        conns = list(w.connections())
        if row["connections_step"] is None and conns:
            row["connections_step"] = step
            row["connections"] = [{"i": c.i + 1, "j": c.j + 1, "k": c.k + 1, "state": str(c.state),
                                   "cf_si": c.cf if math.isfinite(c.cf) else None,
                                   "depth_si": c.center_depth if math.isfinite(c.center_depth) else None}
                                  for c in conns]
    if len(wells) == len(names) and all(r["connections_step"] is not None for r in wells.values()):
        break
for r in wells.values():
    for key in ("defined", "connections"):
        s = r[key + "_step"]
        r[key + "_date"] = dates[s].date().isoformat() if s is not None else None

def first(item):
    v = item.get_raw_data_list() if item.is_double() else item.get_data_list()
    return v[0] if v else None

kws = list(deck)
at = next((n for n, k in enumerate(kws) if k.name == "SCHEDULE"), None)
records, heads, step = [], {}, 0
for k in (kws[at + 1:] if at is not None else []):
    if k.name == "DATES":
        step += len(k)
    elif k.name == "TSTEP":
        step += len(k[0][0].get_raw_data_list())
    elif k.name == "WELSPECS":
        for r in k:
            heads[first(r[0])] = (first(r[2]), first(r[3]))
    elif k.name == "COMPDAT":
        for r in k:
            well = first(r[0])
            i, j = first(r[1]) or 0, first(r[2]) or 0
            head = heads.get(well, (None, None))
            records.append({"step": step, "well": well, "i": i if i > 0 else head[0], "j": j if j > 0 else head[1],
                            "k1": first(r[3]), "k2": first(r[4]), "cf": first(r[7])})
print("ARSNT_CONNECTIONS " + json.dumps({"unit_system": deck.active_unit_system().name, "report_steps": len(dates),
                                         "wells": list(wells.values()), "compdat": records}))
"""
# a deck's units for the two quantities converted (OPM's UnitSystem names)
CONNECTION_UNITS = {"Field": {"depth": "ft", "cf": "cP.rb/day/psi"}, "Metric": {"depth": "m", "cf": "cP.rm3/day/bar"}}


def deck_connections(deck_path: Path, timeout: int = 300) -> dict:
    """The deck's well connections and COMPDAT records as opm.io reads them (#642 D1), or why they couldn't be."""
    try:
        import opm.io  # noqa: F401
    except ImportError:
        return {"status": "not_available", "reason": "OPM's Python bindings (opm.io) aren't installed, so the deck's "
                                                     "schedule can't be read"}
    try:
        r = subprocess.run([sys.executable, "-c", _CONNECTIONS, str(deck_path)], capture_output=True, text=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"status": "not_available", "reason": f"reading the deck's schedule took more than {timeout} s"}
    line = next((x for x in reversed(r.stdout.splitlines()) if x.startswith("ARSNT_CONNECTIONS ")), None)
    if r.returncode != 0 or line is None:
        tail = " | ".join((r.stdout + r.stderr).strip().splitlines()[-3:])
        return {"status": "not_available", "reason": f"opm.io couldn't read the deck's schedule: {tail}"[:600]}
    return {"status": "available", **json.loads(line.split(" ", 1)[1])}


def _is_pattern(well: str | None) -> bool:
    """A COMPDAT well name that names several wells: a template or a well list."""
    return not well or "*" in well or "?" in well


def deck_records(well: dict, records: list[dict]) -> tuple[int | None, dict, list[dict]]:
    """A well's COMPDAT records at the step its connections were taken, or at its first COMPDAT if the Schedule never
    gives it one (each cell inactive, say): the step, each cell they connect with the records connecting it (the
    factor as typed, 0 meaning computed), and the records naming wells by a pattern, not expanded (#642 D3)."""
    name = well["name"]
    step = well.get("connections_step")
    if step is None:
        step = next((r["step"] for r in records if r["well"] == name), None)
    mine = [r for r in records if r["step"] == step and r["well"] == name]
    patterns = [r for r in records if r["step"] == step and _is_pattern(r["well"])] if step is not None else []
    cells: dict[tuple, list] = {}
    for n, r in enumerate(mine):
        if None in (r["i"], r["j"], r["k1"], r["k2"]):
            continue
        for k in range(int(r["k1"]), int(r["k2"]) + 1):
            cells.setdefault((int(r["i"]), int(r["j"]), k), []).append({"record": n + 1, "cf_typed": r["cf"]})
    return step, cells, patterns


def _connection(c: dict, nx: int, ny: int, nz: int, active, index, per: dict, by_region: dict, f_cf, f_depth):
    """One connection beside its cell: what's read, and what's flagged (#642 D2-D3)."""
    i, j, k = c["i"], c["j"], c["k"]
    row = {"i": i, "j": j, "k": k, "state": c["state"], "in_schedule": not c["dropped"],
           "cf": c["cf_si"] / f_cf if c["cf_si"] is not None and f_cf else None,
           "connection_depth": c["depth_si"] / f_depth if c["depth_si"] is not None and f_depth else None,
           "active": None, "cell_depth": None, "eqlnum": None}
    flags = []
    if not (1 <= i <= nx and 1 <= j <= ny and 1 <= k <= nz):
        return row, ["outside_grid"]
    g = (i - 1) + nx * (j - 1) + nx * ny * (k - 1)
    row["active"] = bool(active[g])
    if not active[g]:
        flags.append("inactive_cell")
    else:
        a = int(index[g])
        val = lambda name: float(per[name][a]) if per[name] is not None else None  # noqa: E731
        r = int(val("EQLNUM")) if per["EQLNUM"] is not None else 1
        contact = by_region.get(r) or {}
        owc, goc, d = contact.get("owc_depth"), contact.get("goc_depth"), val("DEPTH")
        row.update(cell_depth=d, eqlnum=r, owc_depth=owc, goc_depth=goc,
                   below_owc_by=d - owc if d is not None and owc is not None else None,
                   above_goc_by=goc - d if d is not None and goc is not None else None,
                   swat=val("SWAT"), sgas=val("SGAS"))
        if row["below_owc_by"] is not None and row["below_owc_by"] > 0:
            flags.append("below_owc")
        if row["above_goc_by"] is not None and row["above_goc_by"] > 0:
            flags.append("above_goc")
    if c["dropped"]:
        flags.append("not_in_schedule")
    elif c["cf_si"] is None:
        flags.append("factor_not_given")
    elif c["cf_si"] <= 0:
        flags.append("zero_factor")
    return row, flags


def completion_checks(s: dict, conns: dict, contacts: list[dict]) -> dict:
    """Each well's connections against the initialized grid (#642 D2-D3): the cell's activity, depth, EQLNUM, contacts
    and initial saturations, and what's flagged: an inactive cell, a cell connected twice, a factor of zero or not
    given, below the OWC or above the GOC. Reported, not judged."""
    if conns.get("status") != "available":
        return {"status": "not_available", "reason": conns.get("reason") or "the deck's connections weren't read"}
    st, sta, dims = s["state"], s["static"], s.get("dims")
    porv = sta.get("PORV")
    if porv is None or not dims or porv.size != dims[0] * dims[1] * dims[2]:
        return {"status": "not_available", "reason": "the INIT file has no PORV, or no grid dimensions matching it"}
    nx, ny, nz = dims
    active = porv > 0
    n = int(active.sum())
    index = np.cumsum(active) - 1                     # a cell's place among the active cells

    def per_cell(name):
        a = (st if name in st else sta).get(name)
        if a is None:
            return None
        return a[active] if a.size == porv.size else a if a.size == n else None
    per = {k: per_cell(k) for k in ("DEPTH", "EQLNUM", "SWAT", "SGAS")}
    units = conns.get("unit_system")
    from .importer import si_factor
    f_depth, f_cf = (si_factor(units, "DEPTH"), si_factor(units, "TRANX")) if units else (None, None)
    labels = CONNECTION_UNITS.get(units, {})
    by_region = {int(c.get("eqlnum", 1)): c for c in contacts}
    flags_seen: dict[str, int] = {}
    wells = []
    for w in conns.get("wells") or []:
        step, typed, patterns = deck_records(w, conns.get("compdat") or [])
        repeats = [{"i": i, "j": j, "k": k, "records": recs} for (i, j, k), recs in typed.items() if len(recs) > 1]
        listed = [dict(c, dropped=False) for c in w["connections"]]
        have = {(c["i"], c["j"], c["k"]) for c in listed}
        listed += [{"i": i, "j": j, "k": k, "state": None, "cf_si": None, "depth_si": None, "dropped": True}
                   for (i, j, k) in typed if (i, j, k) not in have]          # in COMPDAT, not in OPM's Schedule
        rows = []
        for c in listed:
            row, flags = _connection(c, nx, ny, nz, active, index, per, by_region, f_cf, f_depth)
            if (c["i"], c["j"], c["k"]) in {(r["i"], r["j"], r["k"]) for r in repeats}:
                flags.append("connected_twice")
            for f in flags:
                flags_seen[f] = flags_seen.get(f, 0) + 1
            rows.append({**row, "flags": flags})
        wells.append({"well": w["name"], "defined_step": w["defined_step"], "defined_date": w.get("defined_date"),
                      "connections_step": w["connections_step"], "connections_date": w.get("connections_date"),
                      "compdat_step": step,
                      "note": None if w["connections"] else "OPM's Schedule gives it no connection at any report step",
                      "connections": rows, "repeated_cells": repeats,
                      "not_evaluated_records": [{"well": p["well"], "step": p["step"],
                                                 "reason": "names wells by a pattern or a well list: not expanded"}
                                                for p in patterns]})
    return {"status": "available", "judged": False, "unit_system": units,
            "units": {"depth": labels.get("depth"), "cf": labels.get("cf")}, "report_steps": conns.get("report_steps"),
            "wells": wells, "flags": flags_seen}


def _compare(core: float | None, flow: float | None) -> dict:
    """Core's sum beside Flow's: the difference, never judged; a zero of Flow's is said, not divided by."""
    if core is None or flow is None:
        return {"core": core, "flow": flow, "abs_delta": None, "rel_delta": None, "flow_zero": None}
    d = core - flow
    return {"core": core, "flow": flow, "abs_delta": d, "rel_delta": None if flow == 0 else d / abs(flow),
            "flow_zero": flow == 0}


def fip_cells(st: dict) -> tuple[dict, dict, set] | None:
    """Each FIP_COMPONENTS value per active cell (None where an array it needs isn't written), the FVF arrays used and
    the arrays there are; None without RPORV (#608, shared with #757)."""
    n = st["PRESSURE"].size if "PRESSURE" in st else 0
    have = {k for k, v in st.items() if v.size == n and n}
    if "RPORV" not in have:
        return None
    inv, used = {}, {}                  # 1/B per phase: Flow's 1OVERB<x> where written, else 1/B<x>
    for b in ("BO", "BG", "BW"):
        if f"1OVER{b}" in have:
            inv[b], used[b] = st[f"1OVER{b}"], f"1OVER{b}"
        elif b in have:
            with np.errstate(divide="ignore"):
                inv[b], used[b] = 1.0 / st[b], b
    have = (have - set(FVF_ARRAYS)) | set(inv)
    zero = np.zeros(n)
    sw = st["SWAT"] if "SWAT" in have else zero
    sg = st["SGAS"] if "SGAS" in have else zero
    so = 1.0 - sw - sg
    pv = st["RPORV"]
    with np.errstate(invalid="ignore"):
        cell = {
            "oil_liquid": pv * so * inv["BO"] if "BO" in have else None,
            "oil_vaporized": pv * sg * st["RV"] * inv["BG"] if {"BG", "RV", "SGAS"} <= have else None,
            "gas_free": pv * sg * inv["BG"] if {"BG", "SGAS"} <= have else None,
            "gas_dissolved": pv * so * st["RS"] * inv["BO"] if {"BO", "RS"} <= have else None,
            "water": pv * sw * inv["BW"] if {"BW", "SWAT"} <= have else None,
        }
    if cell["oil_liquid"] is not None:
        cell["oil_total"] = cell["oil_liquid"] + (cell["oil_vaporized"] if cell["oil_vaporized"] is not None else 0)
    else:
        cell["oil_total"] = None
    if cell["gas_free"] is not None:
        cell["gas_total"] = cell["gas_free"] + (cell["gas_dissolved"] if cell["gas_dissolved"] is not None else 0)
    else:
        cell["gas_total"] = None
    return cell, used, have


def fip_missing(needs, values, have: set) -> tuple[list[str], str | None]:
    """The arrays a component lacks, and why it isn't evaluated, or None."""
    missing = [k for k in needs if k not in have]
    if values is not None and np.isfinite(values).all():
        return missing, None
    return missing, f"not written: {', '.join(missing)}" if missing else "a cell's value isn't finite (a zero FVF)"


def independent_fip(s: dict) -> dict:
    """Fluid in place summed from the initialized cells with Flow's FVFs and pore volume, beside Flow's own (#608)."""
    st, sta, split = s["state"], s["static"], s.get("split") or {}
    found = fip_cells(st)
    if found is None:
        return {"status": "not_available", "basis": FIP_BASIS,
                "reason": "the restart file has no RPORV at report step 0, so no pore volume at pressure"}
    cell, used, have = found
    n = st["PRESSURE"].size
    fip = sta.get("FIPNUM")
    fipnum = fip.astype(int) if fip is not None and fip.size == n else np.ones(n, dtype=int)
    region_ids = sorted(int(r) for r in np.unique(fipnum))
    units = split.get("units") or {}
    field, regions = [], {r: [] for r in region_ids}
    for name, fv, rv, needs, sums in FIP_COMPONENTS:
        values = cell[name]
        missing, why = fip_missing(needs, values, have)
        row = {"component": name, "sums": sums, "flow_vector": fv, "unit": units.get(fv), "missing": missing}
        if why:
            field.append({**row, "status": "not_evaluated", "reason": why,
                          **_compare(None, (split.get("field") or {}).get(fv))})
            for r in region_ids:
                regions[r].append({"component": name, "flow_vector": f"{rv}:{r}", "status": "not_evaluated",
                                   "reason": why, **_compare(None, (split.get("regions") or {}).get(r, {}).get(rv))})
            continue
        flow = (split.get("field") or {}).get(fv)
        field.append({**row, "status": "evaluated", **_compare(float(values.sum()), flow)})
        for r in region_ids:
            core = float(values[fipnum == r].sum())
            regions[r].append({"component": name, "flow_vector": f"{rv}:{r}", "status": "evaluated",
                               **_compare(core, (split.get("regions") or {}).get(r, {}).get(rv))})
    return {"status": "available", "basis": FIP_BASIS, "cells": n, "fvf_arrays": used,
            "field": field, "regions": [{"region": r, "components": regions[r]} for r in region_ids]}


def endpoint_scaling(s: dict) -> bool | None:
    """Whether end-point scaling (ENDSCALE) is on, from the INIT's LOGIHEAD; None where it can't be told."""
    lh = s.get("logihead")
    return None if lh is None or len(lh) <= LOGIHEAD_ENDSCALE else bool(lh[LOGIHEAD_ENDSCALE])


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
    rec = recorded(cfg, Path(d["path"]), out, options, timeout)    # what it reads outside its folder (#352)
    deck_sha, read = sha256_of(Path(d["path"])), inputs(Path(d["path"]), rec)      # the deck as run (#341)
    gone = [k for k, v in read.items() if v == MISSING]
    if gone:                              # listed by the dry run, gone since
        raise ToolError(INVALID_INPUT, f"files deck {deck_id} reads are gone ({', '.join(Path(k).name for k in gone[:5])})"
                                       f"; make it again (arsnt deck init {deck_id})")
    deck = _run(Path(d["path"]), out, cfg.flow_bin, timeout, options)
    after = sha256_of(Path(d["path"])), inputs(Path(d["path"]), rec)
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
               "hydrocarbon_pv_fraction": hc, "checks": found, "independent_fip": independent_fip(s),
               "depth_profiles": depth_profiles(s, contacts),
               "saturation_distributions": saturation_distributions(s),
               "region_references": region_references(s, stored_tables(con, d)),
               "table_coverage": table_coverage(s, stored_ranges(con, d)),
               "completions": completion_checks(s, deck_connections(Path(d["path"])), contacts),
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
