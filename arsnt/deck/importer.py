"""Deck importer (reverse deck): split an existing OPM/Eclipse deck into fluid, geo and well drafts.

The deck is parsed by OPM (INCLUDEs, defaults, units resolved). Cell arrays are taken from OPM's
final field properties, so EQUALS/COPY/MULTIPLY/ADD/BOX are already applied. Keywords with no model
home are carried verbatim (passthrough) and re-emitted unchanged by the deck builder.
Every keyword is listed in a coverage report as mapped, applied, regenerated or passthrough.
"""
from __future__ import annotations

import fnmatch
import functools
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .addzcorn import AddZcornError, corner_shifts, zcorn_text
from .render import rockopts_table_type

SECTIONS = ("RUNSPEC", "GRID", "EDIT", "PROPS", "REGIONS", "SOLUTION", "SUMMARY", "SCHEDULE")
MONTHS = {m: i + 1 for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}
MONTHS["JLY"] = 7
_PROD_RATES = ("oil_rate", "water_rate", "gas_rate", "liquid_rate")

# keyword -> how it is handled
MAPPED = {
    "RUNSPEC": {"OIL", "WATER", "GAS", "DISGAS", "VAPOIL", "METRIC", "FIELD", "START", "DIMENS", "TITLE"},
    "GRID": {"DX", "DY", "DZ", "TOPS", "COORD", "ZCORN", "SPECGRID", "ACTNUM", "PORO", "PERMX", "PERMY", "PERMZ",
             "NTG", "MULTX", "MULTY", "MULTZ", "MULTX-", "MULTY-", "MULTZ-", "MULTPV", "MINPV", "PINCH", "FAULTS", "MULTFLT"},
    "PROPS": {"PVTO", "PVDO", "PVDG", "PVTG", "PVTW", "DENSITY", "ROCK", "SWOF", "SGOF", "SWFN", "SGFN", "SOF3",
              "SWATINIT"},
    "REGIONS": {"SATNUM", "PVTNUM", "EQLNUM", "FIPNUM"},
    "SOLUTION": {"EQUIL", "RSVD", "PBVD"},
    "SCHEDULE": {"WELSPECS", "COMPDAT", "WCONPROD", "WCONINJE", "WCONHIST", "WCONINJH", "GRUPTREE", "GCONPROD",
                 "GCONINJE", "WECON", "WEFAC", "DATES", "TSTEP"},
}
APPLIED = {"EQUALS", "COPY", "MULTIPLY", "ADD", "BOX", "ENDBOX", "MINVALUE", "MAXVALUE",
           "MULTIREG", "ADDREG", "EQUALREG", "COPYREG"}
# the edit operators and the item that names the array they change (COPY: the second, the array copied to)
EDIT_OPS = {"EQUALS": 0, "COPY": 1, "MULTIPLY": 0, "ADD": 0, "MINVALUE": 0, "MAXVALUE": 0,
            "MULTIREG": 0, "ADDREG": 0, "EQUALREG": 0, "COPYREG": 1}
# arrays a deck may only give in EDIT (Flow refuses PORV in GRID, #175)
EDIT_ARRAYS = {"PORV", "DEPTH", "TRANX", "TRANY", "TRANZ", "DIFFX", "DIFFY", "DIFFZ"}
REGENERATED = {"RUNSPEC", "GRID", "EDIT", "PROPS", "REGIONS", "SOLUTION", "SUMMARY", "SCHEDULE", "WELLDIMS",
               "TABDIMS", "EQLDIMS", "UNIFOUT", "INIT", "END"}
# array keywords the importer rewrites from final field properties when they appear in passthrough form
GRID_PROPS = ["PORO", "PERMX", "PERMY", "PERMZ", "NTG", "MULTX", "MULTY", "MULTZ", "MULTX-", "MULTY-", "MULTZ-", "MULTPV"]
REGION_PROPS = ["SATNUM", "PVTNUM", "EQLNUM", "FIPNUM"]
RES_PROPS = {"SATNUM", "EQLNUM", "FIPNUM", "ROCKNUM", "SWATINIT"}   # the res model's arrays; the rest are geo's
# EQLOPTS items OPM Flow refuses (#177): dropped with a warning, the rest of EQLOPTS kept. Flow starts from plain
# equilibration, so the initial state may differ slightly from Eclipse's.
EQLOPTS_DROPPED = {"QUIESC": "quiescence", "MOBILE": "mobile fluid correction", "IRREVERS": "irreversible THPRES",
                   "IRREVER": "irreversible THPRES"}
# keywords OPM Flow refuses that change nothing it computes: dropped with a warning (#267)
FLOW_REFUSES = {"OLDTRAN": "dropped: OPM Flow doesn't support it (Eclipse's older transmissibility calculation); Flow "
                           "computes transmissibility its own way, the same on a regular cartesian grid, close "
                           "elsewhere"}
UNSUPPORTED = {"TEMP", "THERMAL", "SOLVENT", "POLYMER", "FOAM", "BRINE", "COMPS", "CO2STORE", "H2STORE", "BIOFILM"}
# end-point scaling arrays: a cell the deck never assigns takes its value from the saturation table, so it must stay
# unset in the rebuilt deck (written as N*); OPM's field props fill such cells with placeholders
_EPS_BASE = ["SWL", "SWLPC", "SWCR", "SWU", "SGL", "SGLPC", "SGCR", "SGU", "SOWCR", "SOGCR",
             "KRW", "KRWR", "KRO", "KRORW", "KRORG", "KRG", "KRGR", "PCW", "PCG"]
ENDPOINT_KWS = {p + b + d for b in _EPS_BASE for p in ("", "I") for d in ("", "X", "X-", "Y", "Y-", "Z", "Z-")}


# analytical aquifers the res model holds (rendered back by the deck builder); any other aquifer form keeps every
# aquifer keyword of the deck as passthrough, unchanged
AQ_MAPPED = {"AQUFETP", "AQUCT", "AQUANCON"}
AQ_OTHER = {"AQUFET", "AQUNUM", "AQUCON", "AQUTAB", "AQUFLUX", "AQUCHWAT", "AQUCHGAS", "AQUFETP_", "AQUCT_"}
_FACE = {"X": "I", "Y": "J", "Z": "K"}


def aquifer_mappable(deck) -> tuple[bool, str]:
    """Whether the deck's aquifers fit the res model: AQUFETP / AQUCT with AQUANCON, built-in influence table, no
    salinity or temperature items, no internal connections. (True, '') or (False, why)."""
    names = {kw.name for kw in deck}
    if not names & {"AQUFETP", "AQUCT"}:
        return False, ""
    other = sorted(names & AQ_OTHER)
    if other:
        return False, f"aquifer keywords {other} have no res model home"
    if "AQUANCON" not in names:
        return False, "AQUFETP/AQUCT without AQUANCON"
    for kw in deck:
        if kw.name == "AQUFETP" and any(any(x is not None for x in r[7:]) for r in records(kw)):
            return False, "AQUFETP salinity or temperature items"
        if kw.name == "AQUCT":
            for r in records(kw):
                if (_get(r, 10) or 1) != 1:
                    return False, f"AQUCT aquifer {r[0]} uses influence table {r[10]} (only the built-in table 1)"
                if any(x is not None for x in r[11:]):
                    return False, "AQUCT salinity or temperature items"
        if kw.name == "AQUANCON":
            for r in records(kw):
                if str(_get(r, 10, "NO")).upper().startswith("Y"):
                    return False, "AQUANCON connections to internal cell faces"
    return True, ""


def aquifer_tables(deck) -> tuple[list[dict], list[dict]]:
    """aquifers and aquifer_connections rows from AQUFETP, AQUCT and AQUANCON, in the deck's own units."""
    aqs, conns = [], []
    for kw in deck:
        if kw.name == "AQUFETP":
            for r in records(kw):
                aqs.append({"aquifer_id": int(r[0]), "aq_type": "FETKOVICH", "datum_depth": r[1],
                            "init_pressure": _get(r, 2), "water_volume": r[3], "total_compressibility": r[4],
                            "productivity_index": r[5], "pvtw_table": int(_get(r, 6, 1))})
        elif kw.name == "AQUCT":
            for r in records(kw):
                aqs.append({"aquifer_id": int(r[0]), "aq_type": "CARTER_TRACY", "datum_depth": r[1],
                            "init_pressure": _get(r, 2), "permeability": r[3], "porosity": r[4],
                            "total_compressibility": r[5], "inner_radius": r[6], "thickness": r[7],
                            "angle_deg": _get(r, 8, 360.0), "pvtw_table": int(_get(r, 9, 1)),
                            "influence_table": int(_get(r, 10, 1))})
        elif kw.name == "AQUANCON":
            for r in records(kw):
                face = str(r[7]).upper()
                face = _FACE.get(face[0], face[0]) + face[1:]
                conns.append({"aquifer_id": int(r[0]), "i1": int(r[1]), "i2": int(r[2]), "j1": int(r[3]),
                              "j2": int(r[4]), "k1": int(r[5]), "k2": int(r[6]), "face": face,
                              "influx_coeff": _get(r, 8), "influx_mult": float(_get(r, 9, 1.0))})
    return sorted(aqs, key=lambda a: a["aquifer_id"]), conns


class ImportError_(Exception):
    pass


# ---------------------------------------------------------------- text tokenizer for str(keyword)
_TOK = re.compile(r"'[^']*'|\S+")


def records(kw) -> list[list]:
    """Records of a keyword from its canonical text; 'N*' defaults become None."""
    lines = str(kw).splitlines()[1:]
    recs, cur = [], []
    for line in lines:
        line = line.split("--", 1)[0]
        for tok in _TOK.findall(line):
            if tok == "/":
                recs.append(cur)
                cur = []
                continue
            if tok.endswith("/") and not tok.startswith("'"):
                tok = tok[:-1]
                _add(cur, tok)
                recs.append(cur)
                cur = []
                continue
            _add(cur, tok)
    if cur:
        recs.append(cur)
    return [r for r in recs if r]


def _add(cur, tok):
    m = re.fullmatch(r"(\d+)\*(.*)", tok)
    if m:
        n, v = int(m.group(1)), m.group(2)
        cur.extend([None] * n if v == "" else [_val(v)] * n)
    elif tok == "*" or tok == "1*":
        cur.append(None)
    else:
        cur.append(_val(tok))


def _val(tok):
    if tok.startswith("'"):
        return tok.strip("'")
    try:
        return int(tok)
    except ValueError:
        try:
            return float(tok)
        except ValueError:
            return tok


def _get(rec, i, default=None):
    return rec[i] if i < len(rec) and rec[i] is not None else default


@functools.lru_cache(maxsize=None)
def si_factor(units: str, name: str) -> float | None:
    """What OPM multiplies a deck value of the array `name` by, in unit system `units` (a UnitSystem's name: 'Field',
    'Metric', 'Lab', 'PVT-M'), for its SI value: field properties are SI, and an array written into the deck must be
    in the deck's units (#360). From OPM's own keyword dimension: the array set to 1 in a one-cell deck. None where
    OPM reads no such array there."""
    from opm.io.parser import Parser
    section = "EDIT" if name in EDIT_ARRAYS else "PROPS" if name in ENDPOINT_KWS else "GRID"
    text = (f"RUNSPEC\n{units.upper()}\nOIL\nWATER\nGAS\nDIMENS\n 1 1 1 /\n" + ("ENDSCALE\n/\n" if section == "PROPS" else "")
            + "GRID\n" + ("" if section == "GRID" else f"{section}\n")
            + f"{name}\n 1 /\n")
    try:
        return float(Parser().parse_string(text)[name].get_SI_array()[0])
    except Exception:  # noqa: BLE001
        return None


MD_TO_SI = 9.869232667160130e-16   # OPM: permeability in SI = deck mD * this, in double arithmetic


def _opm_read(tokens: list[str]) -> np.ndarray:
    """The doubles OPM's deck parser makes of these number tokens (it is not correctly rounded for every input)."""
    from opm.io.parser import Parser
    d = Parser().parse_string(f"RUNSPEC\nDIMENS\n {len(tokens)} 1 1 /\nGRID\nPORO\n " + " ".join(tokens) + " /\n")
    return np.asarray(next(k for k in d if k.name == "PORO").get_raw_array())


def exact_tokens(target: np.ndarray, factor: float = 1.0) -> tuple[list[str], int, np.ndarray]:
    """Deck text for each value such that OPM reads it back as exactly target (after * factor for unit conversion).
    OPM's parser cannot produce about half of all doubles (values only arithmetic yields, e.g. 1 - 0.07), so
    returns the tokens, how many values are still inexact, and what OPM will read (in internal units)."""
    target = np.asarray(target, dtype=float)
    uniq, inv = np.unique(target, return_inverse=True)
    deck = uniq / factor if factor != 1.0 else uniq
    tok = np.array([repr(float(v)) for v in deck], dtype=object)
    todo = np.flatnonzero(_opm_read(list(tok)) * factor != uniq) if factor != 1.0 else \
        np.flatnonzero(_opm_read(list(tok)) != uniq)

    def candidates(v):
        out = [f"{v:.{p}g}" for p in (15, 16, 17)] + [f"{v:.20e}", f"{v:.25e}", f"{v:.30g}"]
        for nb in (np.nextafter(v, np.inf), np.nextafter(v, -np.inf)):
            out.append(repr(float(nb)))
        m, e = f"{v:.16e}".split("e")
        digits = m.replace(".", "").lstrip("-")
        sign = "-" if v < 0 else ""
        for step in (1, -1, 2, -2, 3, -3):
            d = str(int(digits) + step)
            if len(d) == len(digits):
                out.append(f"{sign}{d[0]}.{d[1:]}e{e}")
        return out

    if len(todo):
        cand = [(i, c) for i in todo for c in candidates(float(deck[i]))]
        got = _opm_read([c for _, c in cand]) * factor
        for (i, c), g in zip(cand, got):
            if i in todo and g == uniq[i] and tok[i] != c:
                tok[i] = c
    read = _opm_read(list(tok))
    read = read * factor if factor != 1.0 else read
    left = np.flatnonzero(read != uniq)
    return list(tok[inv]), int(np.isin(inv, left).sum()), read[inv]


def _replay_ops(deck, written: dict, targets: set, nx, ny, nz, active: np.ndarray) -> tuple[list, set]:
    """Some values only arise from arithmetic (SGU = 1 - SWL, PERMZ = 0.13 * PERMX) and OPM cannot read them from
    text. For those arrays, replay the deck's own EQUALS/COPY/MULTIPLY/ADD on the exactly written arrays, so OPM
    computes the same doubles. A replay is kept only if simulating it in double arithmetic reproduces every active
    cell exactly. Returns [(array, keyword text)] in deck order and the set of arrays made exact."""
    full = (1, nx, 1, ny, 1, nz)
    box, ops = full, []
    for kw in deck:
        n = kw.name
        if n in SECTIONS or n == "ENDBOX":
            box = full
        elif n == "BOX":
            box = tuple(int(v) for v in records(kw)[0][:6])
        elif n in ("EQUALS", "COPY", "MULTIPLY", "ADD"):
            for r in records(kw):
                if not r:
                    continue
                tgt, src, val = (str(r[1]).upper(), str(r[0]).upper(), None) if n == "COPY" else (str(r[0]).upper(), None, r[1])
                if tgt in targets:
                    b = tuple(int(v) if v is not None else box[i] for i, v in enumerate((list(r[2:8]) + [None] * 6)[:6]))
                    ops.append((tgt, n, src, val, b))
        elif n in targets:
            ops.append((n, "DIRECT", None, None, full))   # array text in the deck: its base values are not known here
    consts = sorted({repr(float(v)) for *_, v, _ in ops if v is not None})
    opm = dict(zip(consts, _opm_read(consts))) if consts else {}
    shape = (nz, ny, nx)
    act = active.reshape(shape)
    accepted = set(targets)
    while accepted:
        st = {k: w[0].reshape(shape).copy() for k, w in written.items()}
        bad = set()
        for tgt, n, src, val, b in ops:
            if tgt not in accepted or tgt in bad:
                continue
            sl = (slice(b[4] - 1, b[5]), slice(b[2] - 1, b[3]), slice(b[0] - 1, b[1]))
            f = written[tgt][2]
            if n == "COPY" and src in st:
                st[tgt][sl] = st[src][sl]
            elif n == "EQUALS":
                st[tgt][sl] = opm[repr(float(val))] * f
            elif n == "MULTIPLY":
                st[tgt][sl] = st[tgt][sl] * opm[repr(float(val))]
            elif n == "ADD" and f == 1.0:
                st[tgt][sl] = st[tgt][sl] + opm[repr(float(val))]
            else:
                bad.add(tgt)
        for tgt in accepted - bad:
            want = written[tgt][1].reshape(shape)
            mask = act if written[tgt][3] is None else act & written[tgt][3].reshape(shape)
            if not np.array_equal(st[tgt][mask], want[mask]):
                bad.add(tgt)
        if not bad:
            break
        accepted -= bad
    out = []
    for tgt, n, src, val, b in ops:
        if tgt not in accepted:
            continue
        cells = " ".join(str(x) for x in b)
        rec = f"'{src}' '{tgt}' {cells}" if n == "COPY" else f"'{tgt}' {repr(float(val))} {cells}"
        out.append((tgt, f"{n}\n {rec} /\n/\n"))
    return out, accepted


def _assigned_cells(deck, names, nx, ny, nz) -> dict[str, np.ndarray]:
    """Global cells (i fastest) each array gets a value in: direct keyword, EQUALS or COPY, honouring BOX/ENDBOX.
    ADD/MULTIPLY only change cells that already have a value, so they assign nothing."""
    masks = {n: np.zeros((nz, ny, nx), dtype=bool) for n in names}
    full = (1, nx, 1, ny, 1, nz)
    box = full

    def mark(name, rec_box):
        b = [int(v) if v is not None else box[i] for i, v in enumerate((list(rec_box) + [None] * 6)[:6])]
        masks[name][b[4] - 1:b[5], b[2] - 1:b[3], b[0] - 1:b[1]] = True

    for kw in deck:
        n = kw.name
        if n in SECTIONS or n == "ENDBOX":
            box = full
        elif n == "BOX":
            box = tuple(int(v) for v in records(kw)[0][:6])
        elif n in masks:
            mark(n, ())
        elif n == "EQUALS":
            for r in records(kw):
                if r and str(r[0]).upper() in masks:
                    mark(str(r[0]).upper(), r[2:8])
        elif n == "COPY":
            for r in records(kw):
                if len(r) > 1 and str(r[1]).upper() in masks:
                    mark(str(r[1]).upper(), r[2:8])
    return {n: m.ravel() for n, m in masks.items()}


# ---------------------------------------------------------------- parsing
# What Eclipse accepts and OPM's parser refuses by default (#92): records beyond a keyword's declared count (Volve's
# ROCK has 13 for 12 PVT regions, its RSVD more tables than EQLDIMS declares), and text where a keyword is expected
# (an extra record is read as that). OPM drops what it tolerates; ARSNT says what that was.
TOLERATED = {"PARSE_EXTRA_RECORDS": ("Too many records", "records beyond the keyword's declared count are dropped"),
             "PARSE_RANDOM_TEXT": ("not formatted as valid keyword", "text where a keyword was expected is skipped")}


MISSING_INCLUDE = re.compile(r"File '(.+?)' included via INCLUDE directive does not exist")


def _parse_problem(msg: str) -> dict:
    """OPM's refusal, as {keyword, file, line, problem}: 'Problem with keyword ROCK\nIn <file> line 620\n<what>...'."""
    import re
    lines = [x.strip() for x in str(msg).strip().splitlines() if x.strip()]
    kw = next((m.group(1) for x in lines if (m := re.match(r"Problem with keyword (\S+)", x))), None)
    where = next((m.groups() for x in lines if (m := re.match(r"In (.+) line (\d+)\.?$", x))), (None, None))
    what = [x for x in lines if not x.startswith(("Problem with keyword", "In "))]
    return {"keyword": kw, "file": where[0], "line": int(where[1]) if where[1] else None,
            "problem": re.sub(r"\s+", " ", "; ".join(what) or (lines[0] if lines else "unknown parser error"))}


def _say(p: dict) -> str:
    at = f"{Path(p['file']).name} line {p['line']}" if p["file"] else "the deck"
    return f"{p['keyword'] + ' at ' if p['keyword'] else ''}{at}: {p['problem']}"


def _edits_on(deck, arrays: set[str]) -> list[tuple[str, str, str]]:
    """The deck's edit operator records that change these arrays, in order: (section, keyword, text) with only those
    records, for arrays whose final values the importer can't write (#175)."""
    out, section = [], "RUNSPEC"
    if not arrays:
        return out
    for kw in deck:
        if kw.name in SECTIONS:
            section = kw.name
        elif kw.name in EDIT_OPS:
            lines = [ln for ln in str(kw).splitlines()[1:] if ln.strip() and ln.strip() != "/"]
            mine = [ln for ln in lines if len(_TOK.findall(ln)) > EDIT_OPS[kw.name]
                    and _TOK.findall(ln)[EDIT_OPS[kw.name]].strip("'").upper() in arrays]
            if mine:
                out.append((section, kw.name, kw.name + "\n" + "\n".join(mine) + "\n/\n"))
    return out


def locate(deck_path: str | Path, keyword: str) -> tuple[str | None, int | None]:
    """The file and line where a keyword first appears: the deck, then the files it includes, in order."""
    seen: set[Path] = set()

    def scan(path: Path):
        if path in seen or not path.is_file():
            return None
        seen.add(path)
        lines = path.read_text(errors="replace").splitlines()
        for n, line in enumerate(lines, 1):
            word = line.split("--", 1)[0].strip()
            if word.upper() == keyword:
                return str(path), n
            if word.upper() == "INCLUDE":
                nxt = next((x.split("--", 1)[0].strip() for x in lines[n:] if x.split("--", 1)[0].strip()), "")
                m = re.match(r"'([^']+)'|(\S+)", nxt)
                if m:
                    inc = Path(m.group(1) or m.group(2).rstrip("/"))
                    found = scan(inc if inc.is_absolute() else Path(deck_path).parent / inc)
                    if found:
                        return found
        return None
    return scan(Path(deck_path)) or (None, None)


def parse(deck_path: str | Path, tolerated: list | None = None):
    """The deck and its EclipseState. What Eclipse accepts and OPM refuses (TOLERATED) is tolerated once ARSNT has
    seen it: the first of each kind is appended to `tolerated` ({keyword, file, line, problem, handling}); any other
    refusal is an ImportError_ naming the file and line."""
    import opm.io as io
    from opm.io.ecl_state import EclipseState
    from opm.io.parser import ParseContext, Parser
    allowed: list[str] = []
    while True:
        # a missing include: OPM's default ends the process, and the agents' server with it (#304)
        ctx = ParseContext([("PARSE_RANDOM_SLASH", io.action.ignore), ("PARSE_MISSING_INCLUDE", io.action.throw)]
                           + [(k, io.action.warn) for k in allowed])
        try:
            deck = Parser().parse(str(deck_path), ctx)
            break
        except (RuntimeError, ValueError) as e:
            p = _parse_problem(str(e))
            if m := MISSING_INCLUDE.search(p["problem"]):
                raise ImportError_(f"{Path(deck_path).name} includes {m.group(1)}, which isn't there: add the file "
                                   "and read the deck again") from e
            kind = next((k for k, (sign, _) in TOLERATED.items() if sign in p["problem"] and k not in allowed), None)
            if kind is None:
                raise ImportError_(f"OPM's parser refuses {Path(deck_path).name}: {_say(p)}") from e
            allowed.append(kind)
            if tolerated is not None:
                tolerated.append({**p, "handling": TOLERATED[kind][1], "kind": kind})
    try:
        return deck, EclipseState(deck)
    except (RuntimeError, ValueError) as e:
        raise ImportError_(f"OPM can't set up {Path(deck_path).name}: {_say(_parse_problem(str(e)))}") from e


def active_cells(deck_path: str | Path, ncell: int):
    """The global index of each cell OPM keeps active, in its order (#93). OPM's Python API has no such map, so the
    deck is read again with a region array holding each cell's global index (FIPGLOB, a user FIP array), from a
    temporary folder of links to the deck's files: OPM returns the array on its active cells."""
    import re
    import shutil
    import tempfile
    deck_path = Path(deck_path).resolve()
    text = deck_path.read_text(errors="replace")
    tmp = Path(tempfile.mkdtemp(prefix="arsnt-actmap-"))
    try:
        for e in deck_path.parent.iterdir():
            (tmp / e.name).symlink_to(e)
        inc = tmp / "_ARSNT_FIPGLOB.INC"
        with open(inc, "w") as f:
            f.write("FIPGLOB\n")
            for i in range(1, ncell + 1, 10):
                f.write(" " + " ".join(str(j) for j in range(i, min(i + 10, ncell + 1))) + "\n")
            f.write("/\n")
        include = f"\nINCLUDE\n '{inc.name}' /\n"
        m = re.search(r"^[ \t]*REGIONS[ \t]*(--.*)?$", text, re.M)
        if m:
            text = text[:m.end()] + include + text[m.end():]
        elif m := re.search(r"^[ \t]*SOLUTION[ \t]*(--.*)?$", text, re.M):
            text = text[:m.start()] + "REGIONS" + include + "\n" + text[m.start():]
        else:
            raise ImportError_(f"{deck_path.name}: no REGIONS or SOLUTION section in the main file, so OPM's active "
                               f"cells can't be placed on the grid")
        copy = tmp / deck_path.name
        copy.unlink()
        copy.write_text(text)
        _, st = parse(copy)
        return np.asarray(st.field_props().get_int_array("FIPGLOB"), dtype=np.int64) - 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _ecl_date(rec) -> date:
    return date(int(rec[2]), MONTHS[str(rec[1]).upper()[:3]], int(rec[0]))


def import_deck(deck_path: str | Path, out_dir: str | Path) -> dict:
    """Parse a deck and return the model contents, the deck spec with passthrough, and the coverage report.
    Cell arrays are written as include files into out_dir."""
    deck_path, out_dir = Path(deck_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tolerated: list[dict] = []
    dropped: list[dict] = []          # what the deck has and OPM Flow refuses, left out of the model (#177)
    deck, st = parse(deck_path, tolerated)
    grid = st.grid()
    nx, ny, nz = grid.nx, grid.ny, grid.nz
    ncell = nx * ny * nz
    fp = st.field_props()

    section = "RUNSPEC"
    coverage = []           # {keyword, section, handling}
    passthrough = defaultdict(list)   # section -> [{keyword, raw_text}]
    kws = defaultdict(list)           # (section, name) -> [kw]
    schedule_kws = []                 # ordered (name, kw)
    map_aq, aq_why = aquifer_mappable(deck)
    for kw in deck:
        name = kw.name
        if name in SECTIONS:
            section = name
            coverage.append({"keyword": name, "section": name, "handling": "regenerated"})
            continue
        if name in UNSUPPORTED:
            raise ImportError_(f"{name}: unsupported feature (only black oil is supported)")
        if name == "PRIORITY":       # #180: Flow refuses it; inert unless GCONPRI or WELPRI uses the formula
            users = sorted({k.name for k in deck if k.name in ("GCONPRI", "WELPRI")})
            if users:
                raise ImportError_(f"PRIORITY with {' and '.join(users)}: OPM Flow can't do prioritised group control "
                                   f"(it refuses PRIORITY), so this deck can't be rebuilt to run in Flow")
            f, line = locate(deck_path, "PRIORITY")
            dropped.append({"keyword": "PRIORITY", "items": [], "file": f, "line": line,
                            "handling": "dropped: OPM Flow doesn't support it, and no GCONPRI or WELPRI uses its "
                                        "priority formula, so it changes nothing"})
            coverage.append({"keyword": name, "section": section, "handling": "dropped"})
            continue
        if name in FLOW_REFUSES:
            f, line = locate(deck_path, name)
            dropped.append({"keyword": name, "items": [], "file": f, "line": line, "handling": FLOW_REFUSES[name]})
            coverage.append({"keyword": name, "section": section, "handling": "dropped"})
            continue
        if section == "SCHEDULE":
            schedule_kws.append((name, kw))
        if map_aq and name in AQ_MAPPED:
            handling = "mapped"
        elif map_aq and name == "AQUDIMS":
            handling = "regenerated"
        elif name in MAPPED.get(section, set()) or (section == "EDIT" and name in GRID_PROPS):
            handling = "mapped"
            kws[(section, name)].append(kw)
        elif name == "EQLOPTS" and any(str(v).strip("'").upper() in EQLOPTS_DROPPED for r in records(kw) for v in r):
            items = [str(v).strip("'").upper() for r in records(kw) for v in r if v is not None]
            gone, keep = [v for v in items if v in EQLOPTS_DROPPED], [v for v in items if v not in EQLOPTS_DROPPED]
            f, line = locate(deck_path, "EQLOPTS")
            dropped.append({"keyword": "EQLOPTS", "items": gone, "file": f, "line": line,
                            "handling": "dropped: OPM Flow doesn't support " +
                                        ", ".join(f"{v} ({EQLOPTS_DROPPED[v]})" for v in gone) +
                                        "; Flow starts from plain equilibration, so the initial state may differ "
                                        "slightly from Eclipse's"})
            handling = "passthrough" if keep else "dropped"
            if keep:
                passthrough[section].append({"keyword": name, "raw_text": "EQLOPTS\n " +
                                             " ".join(f"'{v}'" for v in keep) + " /\n"})
        elif name == "ADDZCORN" and section == "GRID":
            handling = "applied"   # added to ZCORN here: Flow refuses ADDZCORN (#174)
            kws[(section, name)].append(kw)
        elif name in APPLIED:
            handling = "applied"   # final arrays come from OPM
            kws[(section, name)].append(kw)
        elif name in REGENERATED:
            handling = "regenerated"
        else:
            handling = "passthrough"
            passthrough[section].append({"keyword": name, "raw_text": str(kw).rstrip() + "\n"})
        coverage.append({"keyword": name, "section": section, "handling": handling})

    def one(section, name):
        k = kws.get((section, name))
        return k[-1] if k else None

    def has(section, name):
        return bool(kws.get((section, name)))

    # ------------------------------------------------ runspec
    phases = [p for p in ("OIL", "WATER", "GAS") if has("RUNSPEC", p)]
    unit = "FIELD" if has("RUNSPEC", "FIELD") else "METRIC"
    start = _ecl_date(records(one("RUNSPEC", "START"))[0]) if has("RUNSPEC", "START") else date(2000, 1, 1)
    title = " ".join(str(x) for x in (records(one("RUNSPEC", "TITLE")) or [[deck_path.stem]])[0]) if has("RUNSPEC", "TITLE") else deck_path.stem

    # ------------------------------------------------ geo
    corner = one("GRID", "COORD") is not None
    act_kw = one("GRID", "ACTNUM")
    actnum = np.array(act_kw.get_int_array()) if act_kw is not None else np.ones(ncell, dtype=int)
    active_idx = np.flatnonzero(actnum)
    nactive_actnum = len(active_idx)
    if nactive_actnum != grid.nactive:
        # OPM deactivates more cells than ACTNUM: zero pore volume, MINPV, PINCH (Volve: 386,892 -> 203,522), and
        # its field properties hold only the cells it keeps. Its own map places them (#93); the arrays are written
        # on the grid with the cells it dropped filled (PORO 0), and ACTNUM, MINPV and PINCH stay as the deck has
        # them, so the built deck drops the same cells.
        active_idx = active_cells(deck_path, ncell)
        if len(active_idx) != grid.nactive or not actnum[active_idx].all():
            raise ImportError_(f"OPM's active cells ({grid.nactive}) can't be placed on the grid's: the arrays can't "
                               f"be mapped onto the cells")
    all_active = len(active_idx) == ncell

    files = []

    inexact = {}   # array -> cells OPM cannot read back bit-exactly (reported in coverage)
    written = {}   # array -> (what OPM reads from the written file, global; target values; factor)

    def write_array(name, values_active, is_int=False, fill=0, assigned=None, factor=1.0, full=None):
        """values_active: OPM's final values (internal units = deck units * factor); or full: every cell's value.
        assigned: global bool mask; cells outside it are written as N* (left unset, as in the source deck)."""
        if full is None:
            full = np.full(ncell, fill * factor, dtype=float)
            full[active_idx] = values_active
        p = out_dir / f"{name.replace('-', 'M')}.INC"
        if is_int:
            vals = [str(int(v)) for v in full]
        else:   # arrays must be bit-identical after OPM parses them again
            vals, bad, read = exact_tokens(full, factor)
            written[name] = (read, full, factor, assigned)
            if bad:
                inexact[name] = bad
        toks = vals
        if assigned is not None and not assigned.all():
            toks, run = [], 0
            for v, a in zip(vals, assigned):
                if a:
                    if run:
                        toks.append(f"{run}*")
                        run = 0
                    toks.append(v)
                else:
                    run += 1
            if run:
                toks.append(f"{run}*")
        with open(p, "w") as f:
            f.write(f"{name}\n")
            row = []
            for v in toks:
                row.append(v)
                if len(row) == 8:
                    f.write(" " + " ".join(row) + "\n")
                    row = []
            if row:
                f.write(" " + " ".join(row) + "\n")
            f.write("/\n")
        files.append(str(p))
        return str(p)

    # the source deck's ROCK record selector (#485): ROCKOPTS item 3 = ROCKNUM is stored with the res version, so
    # the rebuilt deck keeps ROCKNUM selection and TABDIMS NTROCC; ROCKOPTS itself stays a pass-through keyword. Its
    # ROCKNUM array is then mapped onto the res model like SATNUM (#493); other decks keep ROCKNUM as pass-through
    # (ROCKCOMP/ROCKTAB, ROCKOPTS ... SATNUM, or a ROCKNUM that selects nothing)
    opts = [p for p in passthrough.get("PROPS", []) if p["keyword"] == "ROCKOPTS"]
    rocknum_selects = bool(opts) and rockopts_table_type(opts[-1]["raw_text"]) == "ROCKNUM"
    rock_header = {"rock_selector": "ROCKNUM"} if rocknum_selects else {}

    props = []
    for name in GRID_PROPS + ["SWATINIT"]:
        try:
            arr = fp.get_double_array(name)
        except Exception:  # noqa: BLE001  (keyword absent)
            continue
        if not len(arr):
            continue
        si = np.asarray(arr)
        factor = MD_TO_SI if name.startswith("PERM") else 1.0   # field props are SI (m2); decks use mD in METRIC and FIELD
        arr = si / factor
        if np.allclose(arr, arr[0]) and all_active:
            props.append({"keyword": name, "const_value": float(arr[0])})
        else:
            props.append({"keyword": name, "file": write_array(name, si, factor=factor)})
    for name in REGION_PROPS + (["ROCKNUM"] if rocknum_selects else []):
        try:
            arr = fp.get_int_array(name)
        except Exception:  # noqa: BLE001
            continue
        if not len(arr):
            continue
        if (arr == arr[0]).all() and all_active:
            props.append({"keyword": name, "const_value": float(arr[0])})
        else:
            props.append({"keyword": name, "file": write_array(name, arr, is_int=True, fill=1)})
    rocknum_mapped = any(p["keyword"] == "ROCKNUM" for p in props)
    if rocknum_mapped:      # the final array is the res model's now: not written again as pass-through (#493)
        passthrough["REGIONS"] = [p for p in passthrough["REGIONS"] if p["keyword"] != "ROCKNUM"]
        for c in coverage:
            if c["keyword"] == "ROCKNUM" and c["handling"] == "passthrough":
                c["handling"] = "mapped"
    # passthrough region-type arrays that edit operators may have touched (e.g. FLUXNUM, IMBNUM)
    touched_in: dict[str, str] = {}   # array name -> section of the edit operator that set it
    for (sec, n), ks in kws.items():
        if n in EDIT_OPS:
            for k in ks:
                for r in records(k):
                    if len(r) > EDIT_OPS[n] and isinstance(r[EDIT_OPS[n]], str):
                        touched_in.setdefault(r[EDIT_OPS[n]].strip("'").upper(), sec)
    touched = set(touched_in)
    for sec in ("GRID", "REGIONS", "EDIT", "PROPS"):
        keep = []
        for p in passthrough[sec]:
            if p["keyword"] in touched:
                continue  # regenerated below from final arrays
            keep.append(p)
        passthrough[sec] = keep
    extra_mapped = set(GRID_PROPS + REGION_PROPS + ["SWATINIT", "ACTNUM"] + (["ROCKNUM"] if rocknum_mapped else []))
    eps_assigned = _assigned_cells(deck, sorted((touched - extra_mapped) & ENDPOINT_KWS), nx, ny, nz)
    kept_edits: set[str] = set()
    for name in sorted(touched - extra_mapped):
        arr = None
        for getter, is_int in ((fp.get_int_array, True), (fp.get_double_array, False)):
            try:
                arr = getter(name)
                break
            except Exception:  # noqa: BLE001
                continue
        if arr is None or not len(arr):
            kept_edits.add(name)    # an array OPM's field properties don't hold (TRANZ): its edits are kept as they are
            continue
        factor = 1.0 if is_int else si_factor(deck.active_unit_system().name, name)
        if factor is None:
            kept_edits.add(name)    # no unit OPM can give for it: its edits are kept as they are (#360)
            continue
        sec = touched_in.get(name, "GRID")
        if name in EDIT_ARRAYS:
            sec = "EDIT"            # PORV with every edit applied: the deck's own edits on it are not written again
        elif sec == "EDIT":
            sec = "GRID"
        path = write_array(name, arr, is_int=is_int, fill=1 if is_int else 0, assigned=eps_assigned.get(name),
                           factor=factor)
        passthrough[sec].append({"keyword": name, "raw_text": f"INCLUDE\n '{path}' /\n"})
    for sec, name, text in _edits_on(deck, kept_edits):
        passthrough[sec].append({"keyword": name, "raw_text": text})
    # values OPM cannot read from text: recompute them with the deck's own operations, after the arrays are set
    if inexact:
        act_mask = np.zeros(ncell, dtype=bool)
        act_mask[active_idx] = True
        replay, exact = _replay_ops(deck, written, set(inexact), nx, ny, nz, act_mask)
        for tgt, text in replay:
            sec = "GRID" if tgt in GRID_PROPS else {"EDIT": "GRID"}.get(touched_in.get(tgt, "GRID"), touched_in.get(tgt, "GRID"))
            passthrough[sec].append({"keyword": tgt, "raw_text": text})
        for tgt in exact:
            inexact.pop(tgt)
    # an edited array (PORV) still inexact: OPM computes it from the deck's own edits on the exact arrays it starts
    # from, so those are kept as they are, and the array isn't written. In FIELD units no deck value reaches some SI
    # pore volumes: the doubles a deck value times 0.159 makes are coarser than SI's (#360)
    for name in sorted(n for n in inexact if n in EDIT_ARRAYS and n in written):
        for sec in passthrough:
            passthrough[sec] = [x for x in passthrough[sec] if x["keyword"] != name]
        for sec, kw, text in _edits_on(deck, {name}):
            passthrough[sec].append({"keyword": kw, "raw_text": text})
        inexact.pop(name)

    geo_header = {"unit_system": unit, "grid_type": "corner_point" if corner else "cartesian", "nx": nx, "ny": ny, "nz": nz}
    if corner:
        gp = out_dir / "GRID.GRDECL"
        with open(gp, "w") as f:
            for name in ("SPECGRID", "COORD", "ZCORN"):
                k = one("GRID", name)
                if k is not None and name == "ZCORN" and has("GRID", "ADDZCORN"):
                    recs = [r for a in kws[("GRID", "ADDZCORN")] for r in records(a)]
                    try:
                        z = np.array(k.get_raw_array()) + corner_shifts(recs, nx, ny, nz)
                    except AddZcornError as e:
                        raise ImportError_(str(e)) from None
                    f.write(zcorn_text(z) + "\n")
                elif k is not None:
                    f.write(str(k).rstrip() + "\n\n")
            if act_kw is not None:
                f.write(str(act_kw).rstrip() + "\n")
        files.append(str(gp))
        geo_header["grid_file"] = str(gp)
    else:
        if touched & {"DX", "DY", "DZ", "TOPS"}:
            raise ImportError_("cartesian geometry edited with EQUALS/BOX is not supported yet")
        for kw_name, col in (("DX", "dx"), ("DY", "dy"), ("DZ", "dz"), ("TOPS", "tops")):
            k = one("GRID", kw_name)
            vals = np.array(k.get_raw_array()) if k is not None else np.array([])
            if len(vals) and np.allclose(vals, vals[0]):
                geo_header[col] = float(vals[0])
            elif len(vals):
                p = out_dir / f"{kw_name}.INC"
                p.write_text(kw_name + "\n" + "\n".join(" " + " ".join(f"{v:.10g}" for v in vals[i:i + 8])
                                                       for i in range(0, len(vals), 8)) + "\n/\n")
                files.append(str(p))
                props.append({"keyword": kw_name, "file": str(p)})
        if not actnum.all():   # the deck's ACTNUM: cells OPM drops beyond it are dropped again from their values
            props.append({"keyword": "ACTNUM", "file": write_array("ACTNUM", None, is_int=True, full=actnum)})
    if has("GRID", "MINPV"):
        geo_header["minpv"] = float(records(one("GRID", "MINPV"))[0][0])
    if has("GRID", "PINCH"):
        r = records(one("GRID", "PINCH"))[0]
        geo_header["pinch_threshold"] = float(_get(r, 0, 0.001))
        if len([x for x in r[1:] if x is not None]):
            passthrough["GRID"].append({"keyword": "PINCH", "raw_text": str(one("GRID", "PINCH")).rstrip() + "\n"})
            geo_header.pop("pinch_threshold")

    faults = [{"fault_name": r[0], "i1": r[1], "i2": r[2], "j1": r[3], "j2": r[4], "k1": r[5], "k2": r[6], "face": r[7]}
              for k in kws.get(("GRID", "FAULTS"), []) for r in records(k)]
    multflt = {r[0]: r[1] for k in kws.get(("GRID", "MULTFLT"), []) + kws.get(("EDIT", "MULTFLT"), []) for r in records(k)}

    def table_rows(name, ncol):
        """Flat table keyword (SWOF etc): one record per region."""
        k = one("PROPS", name)
        if k is None:
            return []
        out = []
        for reg, rec in enumerate(records(k), start=1):
            vals = [v for v in rec]
            for i in range(0, len(vals) - ncol + 1, ncol):
                out.append((reg, vals[i:i + ncol]))
        return out

    swof = [{"satnum": r, "sw": v[0], "krw": v[1], "krow": v[2], "pcow": v[3] or 0.0} for r, v in table_rows("SWOF", 4)]
    sgof = [{"satnum": r, "sg": v[0], "krg": v[1], "krog": v[2], "pcog": v[3] or 0.0} for r, v in table_rows("SGOF", 4)]
    # the other family (#169): kept as the deck has it, and written back the same way
    swfn = [{"satnum": r, "sw": v[0], "krw": v[1], "pcow": v[2] or 0.0} for r, v in table_rows("SWFN", 3)]
    sgfn = [{"satnum": r, "sg": v[0], "krg": v[1], "pcog": v[2] or 0.0} for r, v in table_rows("SGFN", 3)]
    sof3 = [{"satnum": r, "so": v[0], "krow": v[1], "krog": v[2]} for r, v in table_rows("SOF3", 3)]
    rock = [{"region": i, "p_ref": rec[0], "cr": rec[1]} for i, rec in enumerate(records(one("PROPS", "ROCK")) or [], 1)] if has("PROPS", "ROCK") else []

    contacts, equil_extra = [], {}
    if has("SOLUTION", "EQUIL"):
        for e, r in enumerate(records(one("SOLUTION", "EQUIL")), start=1):
            contacts.append({"eqlnum": e, "datum_depth": r[0], "datum_pressure": r[1], "owc_depth": _get(r, 2),
                             "pcow_at_owc": _get(r, 3, 0.0), "goc_depth": _get(r, 4), "pcog_at_goc": _get(r, 5, 0.0)})
            if len(r) > 6:
                equil_extra[e] = r[6:]

    # ------------------------------------------------ fluid
    def pvt_live(name, cols):
        """PVTO/PVTG: one record per outer value: [outer, p/rv..., ...]; regions separated by empty records."""
        k = one("PROPS", name)
        if k is None:
            return []
        rows = []
        reg_records = []  # region boundaries: a line with only '/'

        cur = []
        for line in str(k).splitlines()[1:]:
            if line.strip() == "/":
                reg_records.append(cur)
                cur = []
            else:
                cur.append(line)
        if cur:
            reg_records.append(cur)
        for reg, lines in enumerate([r for r in reg_records if any(x.strip() for x in r)], start=1):
            class _K:  # minimal object with __str__ for records()
                def __str__(self_inner):
                    return name + "\n" + "\n".join(lines)
            for rec in records(_K()):
                outer, rest = rec[0], rec[1:]
                for i in range(0, len(rest), 3):
                    rows.append({"pvtnum": reg, cols[0]: outer, cols[1]: rest[i], cols[2]: rest[i + 1], cols[3]: rest[i + 2],
                                 "is_saturated": 1 if i == 0 else 0})
        return rows

    pvto = pvt_live("PVTO", ("rs", "pressure", "bo", "mu_o"))
    pvtg_raw = pvt_live("PVTG", ("pressure", "rv", "bg", "mu_g"))
    pvdo = [{"pvtnum": r, "pressure": v[0], "bo": v[1], "mu_o": v[2]} for r, v in table_rows("PVDO", 3)]
    pvdg = [{"pvtnum": r, "pressure": v[0], "bg": v[1], "mu_g": v[2]} for r, v in table_rows("PVDG", 3)]
    pvtw = [{"pvtnum": i, "p_ref": r[0], "bw": r[1], "cw": r[2], "mu_w": r[3], "viscosibility": _get(r, 4, 0.0)}
            for i, r in enumerate(records(one("PROPS", "PVTW")) or [], 1)] if has("PROPS", "PVTW") else []
    density = [{"pvtnum": i, "oil": r[0], "water": r[1], "gas": r[2]}
               for i, r in enumerate(records(one("PROPS", "DENSITY")) or [], 1)] if has("PROPS", "DENSITY") else []

    def depth_table(name, col):
        k = one("SOLUTION", name)
        if k is None:
            return []
        out = []
        for e, rec in enumerate(records(k), start=1):
            for i in range(0, len(rec) - 1, 2):
                out.append({"eqlnum": e, "depth": rec[i], col: rec[i + 1]})
        return out

    rsvd, pbvd = depth_table("RSVD", "rs"), depth_table("PBVD", "pb")
    fluid_header = {"unit_system": unit, "phases": ",".join(phases), "has_disgas": int(has("RUNSPEC", "DISGAS")),
                    "has_vapoil": int(has("RUNSPEC", "VAPOIL")),
                    "model_type": "black_oil" if has("RUNSPEC", "DISGAS") else ("dead_oil" if "OIL" in phases else "dry_gas")}
    if fluid_header["has_vapoil"]:
        fluid_header["model_type"] = "wet_gas" if not has("RUNSPEC", "DISGAS") else "black_oil"

    # ------------------------------------------------ wells and schedule
    wells, comps, events, groups, gctrl, econ = {}, [], [], {}, [], []
    inj_phase = {}   # well -> phase injected in WCONINJE/WCONINJH (WELSPECS phase may say OIL, e.g. Norne)
    cur = start
    verbatim_reasons = []
    schedule_extra = []
    report_dates = []
    for name, kw in schedule_kws:
        recs = records(kw)
        if name == "DATES":
            for r in recs:
                cur = _ecl_date(r)
                report_dates.append(cur)
        elif name == "TSTEP":
            for r in recs:
                for dt in r:
                    cur = cur + timedelta(days=float(dt))
                    report_dates.append(cur)
        elif name == "WELSPECS":
            for r in recs:
                if any(x is not None for x in r[6:]) and r[6:] != [0.0, "STD", "SHUT", "YES", 0][:len(r[6:])]:
                    verbatim_reasons.append(f"WELSPECS {r[0]} uses items beyond 6")
                wells[r[0]] = {"well_name": r[0], "group_name": _get(r, 1, "FIELD"), "head_i": r[2], "head_j": r[3],
                               "ref_depth": _get(r, 4), "preferred_phase": r[5]}
        elif name == "COMPDAT":
            for r in recs:
                w = wells.get(r[0], {})
                i, j = _get(r, 1) or w.get("head_i"), _get(r, 2) or w.get("head_j")
                if any(_get(r, n) is not None for n in (6, 12, 13)):
                    verbatim_reasons.append(f"COMPDAT {r[0]} uses SATNUM/direction/Dfactor items")
                comps.append({"well_name": r[0], "event_date": cur.isoformat(), "i": i, "j": j, "k1": r[3], "k2": r[4],
                              "state": "OPEN" if _get(r, 5, "OPEN") in ("OPEN", "AUTO") else "SHUT",
                              "conn_factor": _get(r, 7), "diameter": _get(r, 8), "kh": _get(r, 9) if (_get(r, 9) or 0) > 0 else None,
                              "skin": _get(r, 10, 0.0)})
        elif name in ("WCONPROD", "WCONINJE", "WCONHIST", "WCONINJH"):
            expanded = []
            for r in recs:
                if any(ch in str(r[0]) for ch in "*?"):
                    expanded += [[w] + r[1:] for w in wells if fnmatch.fnmatchcase(w, r[0])]
                else:
                    expanded.append(r)
            for r in expanded:
                if any(isinstance(x, str) and x not in ("OPEN", "SHUT", "STOP", "AUTO", "WATER", "GAS", "OIL", "ORAT", "WRAT",
                                                        "GRAT", "LRAT", "RESV", "BHP", "THP", "RATE", "GRUP") for x in r[1:]):
                    verbatim_reasons.append(f"{name} {r[0]} uses UDQ/UDA values")
                status_item = 2 if name in ("WCONINJE", "WCONINJH") else 1   # injectors: item 2 is the phase
                if name in ("WCONINJE", "WCONINJH") and _get(r, 1) in ("WATER", "GAS"):
                    seen = inj_phase.setdefault(r[0], [])
                    if _get(r, 1) not in seen:
                        seen.append(_get(r, 1))
                ev = {"well_name": r[0], "event_date": cur.isoformat(), "status": _get(r, status_item, "OPEN")}
                if name == "WCONPROD":
                    ev.update(mode="PREDICTION", control=_get(r, 2), oil_rate=_get(r, 3), water_rate=_get(r, 4), gas_rate=_get(r, 5),
                              liquid_rate=_get(r, 6), bhp=_get(r, 8), thp=_get(r, 9), vfp_table=_get(r, 10))
                elif name == "WCONINJE":
                    ev.update(mode="PREDICTION", control=_get(r, 3), inj_rate=_get(r, 4), bhp=_get(r, 6), thp=_get(r, 7),
                              vfp_table=_get(r, 8))
                elif name == "WCONHIST":
                    ev.update(mode="HISTORY", control=_get(r, 2), oil_rate=_get(r, 3), water_rate=_get(r, 4), gas_rate=_get(r, 5),
                              thp=_get(r, 8), bhp=_get(r, 9))
                else:
                    ev.update(mode="HISTORY", inj_rate=_get(r, 3), bhp=_get(r, 4), thp=_get(r, 5))
                if ev["status"] == "AUTO":
                    ev["status"] = "OPEN"
                events.append(ev)
        elif name == "GRUPTREE":
            for r in recs:
                groups[r[0]] = {"group_name": r[0], "parent_group": _get(r, 1, "FIELD")}
        elif name in ("GCONPROD", "GCONINJE", "WECON", "WEFAC"):
            verbatim_reasons.append(f"{name} is not mapped yet")
        elif name in MAPPED["SCHEDULE"]:
            pass
        elif name.startswith("W") or name.startswith("G") or name.startswith("C") or name.startswith("VFP") \
                or name.startswith("ACTION") or name.startswith("UD"):
            verbatim_reasons.append(f"{name} acts on wells or groups")
        else:
            schedule_extra.append({"date": cur.isoformat(), "keyword": name, "raw_text": str(kw).rstrip() + "\n"})
    for w in wells.values():
        evs = [e for e in events if e["well_name"] == w["well_name"]]
        prod_evs = [e for e in evs if e.get("inj_rate") is None and e.get("control") != "RATE"
                    and (e.get("control") is not None or any(e.get(k) is not None for k in _PROD_RATES))]
        # WCONHIST with all rates zero is a placeholder (Norne opens its injectors this way): it produces nothing
        placeholder = [e for e in prod_evs if e["mode"] == "HISTORY" and not any(e.get(k) for k in _PROD_RATES)]
        produces = len(prod_evs) > len(placeholder)
        injects = any(e.get("inj_rate") is not None or e.get("control") == "RATE" for e in evs)
        phases = inj_phase.get(w["well_name"], [])
        if len(phases) > 1:   # WAG: one phase per well in the model, so the schedule must stay verbatim
            verbatim_reasons.append(f"{w['well_name']} alternates injected phase {'/'.join(phases)}")
        phase = (phases[0] if phases else None) or \
            (w["preferred_phase"] if w["preferred_phase"] in ("WATER", "GAS") else None)
        if injects and not produces and phase:
            # the model keeps one phase per well and uses it as the injected phase, so it follows WCONINJE
            w["well_type"], w["preferred_phase"] = "INJECTOR", phase
            for e in placeholder:   # zero-rate producer entries on an injector: same flow as shut
                e.update(status="SHUT", control=None)
        else:
            w["well_type"] = "PRODUCER"
        if w["preferred_phase"] not in ("OIL", "WATER", "GAS", "LIQ"):
            w["preferred_phase"] = "OIL"
        if w["group_name"] == "FIELD" or w["group_name"] in groups:
            pass
        else:
            groups.setdefault(w["group_name"], {"group_name": w["group_name"], "parent_group": "FIELD"})
    unknown = sorted({x["well_name"] for x in events + comps} - set(wells))
    if unknown:
        raise ImportError_(f"schedule refers to wells not defined in WELSPECS: {unknown[:5]}")
    # merge events on the same date and well (later keyword wins), keeping one row per (well, date, mode)
    merged = {}
    for e in events:
        merged[(e["well_name"], e["event_date"], e["mode"])] = e
    events = list(merged.values())
    schedule_mode = "verbatim" if verbatim_reasons else "model"
    if schedule_mode == "verbatim":
        passthrough["SCHEDULE"] = [{"keyword": n, "raw_text": str(k).rstrip() + "\n"} for n, k in schedule_kws]
    else:
        passthrough["SCHEDULE"] = []
    summary_pt = passthrough.pop("SUMMARY", [])

    spec = {"name": None, "title": title, "start_date": start.isoformat(),
            "end_date": (report_dates[-1] if report_dates else start + timedelta(days=1)).isoformat(),
            "report_dates": [d.isoformat() for d in report_dates], "schedule_mode": schedule_mode,
            "schedule_extra": schedule_extra if schedule_mode == "model" else [],
            "summary_passthrough": summary_pt, "passthrough": {k: v for k, v in passthrough.items() if v},
            "equil_extra": equil_extra, "source_deck": str(deck_path.resolve())}
    counts = defaultdict(int)
    for c in coverage:
        counts[c["handling"]] += 1
    return {
        "fluid": {"header": fluid_header, "tables": {"pvto": pvto, "pvdo": pvdo, "pvdg": pvdg, "pvtg": pvtg_raw,
                                                     "pvtw": pvtw, "density": density, "rsvd": rsvd, "pbvd": pbvd}},
        "geo": {"header": geo_header, "props": [p for p in props if p["keyword"] not in RES_PROPS],
                "tables": {"faults": faults,
                           "fault_multipliers": [{"fault_name": k, "mult": v} for k, v in multflt.items()]}},
        "res": {"header": {"unit_system": unit, **rock_header},
                "props": [p for p in props if p["keyword"] in RES_PROPS],
                "tables": {"rock": rock, "swof": swof, "sgof": sgof, "swfn": swfn, "sgfn": sgfn, "sof3": sof3,
                           "contacts": contacts,
                           **dict(zip(("aquifers", "aquifer_connections"),
                                      aquifer_tables(deck) if map_aq else ([], [])))}},
        "well": {"header": {"unit_system": unit, "start_date": start.isoformat()},
                 "tables": {"well_groups": [g for g in groups.values() if g["group_name"] != "FIELD"],
                            "wells": list(wells.values()), "well_completions": comps, "well_events": events}},
        "spec": spec, "files": files,
        "coverage": {"counts": dict(counts), "keywords": coverage, "schedule_mode": schedule_mode,
                     "schedule_reasons": sorted(set(verbatim_reasons))[:30],
                     **({"aquifer_passthrough": aq_why} if aq_why else {}),
                     "inexact_cells": inexact,    # cells whose value OPM's parser cannot reproduce exactly
                     "tolerated": tolerated,      # what Eclipse accepts and OPM's parser dropped (#92)
                     "dropped": dropped},         # what OPM Flow refuses, left out of the built deck (#177)
        "grid": {"nx": nx, "ny": ny, "nz": nz, "nactive": int(grid.nactive),
                 **({"nactive_actnum": int(nactive_actnum)} if nactive_actnum != grid.nactive else {})},
    }


def save_spec(spec: dict, path: Path) -> Path:
    path.write_text(json.dumps(spec, indent=1, default=str))
    return path
