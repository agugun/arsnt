"""Case folders (#267): each test case's input, ready to copy into a study's inbox, to reproduce its result.

    arsnt samples cases                         the cases, and the data sets each needs
    arsnt samples cases build --to <folder>     one folder per case (or name some): built from the sample data
    arsnt samples cases check --to <folder>     built folders against the checksums kept in ARSNT (cases.json)
    arsnt samples cases build --check|--record  build, then check them (or record their checksums: maintainers)

A case folder holds:
  inbox/ (or <STUDY>/inbox/ when the case starts more than one study)   what to copy into the study's inbox
  reference/      what the result is checked against (Eclipse's summary files), not for the inbox
  README.md       the commands, the result to expect, where each file comes from, its licence and credit
  MANIFEST.csv    every file: its provenance, source, licence and sha256

Provenance, for each file (said in words in the README too):
  original            the file as its source publishes it, byte for byte
  derived             made from an original by a rule said in the manifest (a table from an XML export, the lines
                      of some wells only); no value added
  reverse-engineered  made from a simulation deck, not measured: the deck's tables or connections written as the
                      raw data would give them, where the raw data has nothing (Volve's whole study, TC-08)
  engineer            an engineer's choice (a grid spec), as a person would write it

A rebuild is exact (#272): the same sample data gives the same bytes, README and MANIFEST.csv included, and
cases.json beside this module keeps each file's sha256 as ARSNT was verified on it, so anyone can check a folder they
built against it. A case needs only its own folders of opm-tests (spe1 builds with just opm-tests/spe1).

Every file comes from the sample data sets (arsnt samples list -v): OPM's opm-tests (ODbL) and Equinor's Volve
(Equinor's open data licence). The folders can be shared with their credit; Volve's may not be sold.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import SamplesError, missing, root
from .catalog import BY_NAME, VOLVE_CREDIT, VOLVE_LICENCE, VOLVE_TERMS

OPM = BY_NAME["opm-tests"]
OPM_SOURCE = f"OPM's opm-tests, {OPM.git['url'].removesuffix('.git')} at commit {OPM.git['commit'][:10]}"
VOLVE_SOURCE = f"Equinor's Volve data village ({VOLVE_TERMS})"
COLUMNS = ["file", "provenance", "source", "licence", "sha256", "how"]
PROVENANCE = {
    "original": "the file as its source publishes it, byte for byte",
    "derived": "made from an original by the rule its manifest line says; no value added",
    "reverse-engineered": "made from a simulation deck, NOT measured: the deck's numbers written as the raw data "
                          "would give them, where the raw data has nothing",
    "engineer": "an engineer's choice, as a person would write it",
}


@dataclass
class Entry:
    """One file of a case folder: where it goes (relative to the folder), and what it is."""
    path: str
    src: Path | None                 # copied from here; None: written already (made in place)
    provenance: str = "original"
    source: str = OPM_SOURCE
    licence: str = OPM.licence
    how: str = ""


@dataclass
class Study:
    name: str
    init: str                        # the arsnt study init options after the name
    steps: str                       # after the copy; {name} is the study
    folder: str = "inbox"            # its inbox in the case folder


@dataclass
class Case:
    key: str
    title: str
    verify: list[str]                # the arsnt verify cases that run it
    needs: list[str]                 # the data sets
    studies: list[Study]
    result: str                      # what to expect, in words, with the numbers
    files: Callable[[Path, Path], list[Entry]]   # (samples folder, case folder) -> entries, the made ones written
    credit: str = OPM.credit
    notes: list[str] = field(default_factory=list)
    opm: tuple[str, ...] = ()        # the opm-tests folders it reads (#272): the only ones it needs


# ------------------------------------------------------------------ the files of a deck
_INCLUDE = re.compile(r"^\s*(INCLUDE|IMPORT|GDFILE)\b", re.I)


def _strip(line: str) -> str:
    return line.split("--", 1)[0].strip()


def deck_files(deck: Path) -> list[Path]:
    """The deck and every file it includes, followed recursively (PATHS aliases resolved), in reading order."""
    deck = Path(deck)
    aliases: dict[str, str] = {}
    out: list[Path] = []

    def walk(f: Path) -> None:
        if f in out:
            return
        out.append(f)
        lines = f.read_text(errors="replace").splitlines()
        i = 0
        while i < len(lines):
            word = _strip(lines[i]).upper()
            if word == "PATHS":
                i += 1
                while i < len(lines) and _strip(lines[i]) != "/":
                    m = re.findall(r"'([^']*)'", lines[i])
                    if len(m) >= 2:
                        aliases[m[0]] = m[1]
                    i += 1
            elif _INCLUDE.match(lines[i]) and word in ("INCLUDE", "IMPORT", "GDFILE"):
                i += 1
                while i < len(lines) and not _strip(lines[i]):
                    i += 1
                m = re.search(r"'([^']+)'|(\S+)", _strip(lines[i]) if i < len(lines) else "")
                if m:
                    rel = m.group(1) or m.group(2)
                    rel = re.sub(r"\$(\w+)", lambda a: aliases.get(a.group(1), a.group(0)), rel)
                    p = (deck.parent / rel)
                    if p.is_file():
                        walk(p)
            i += 1
    walk(deck)
    return out


def _deck_entries(base: Path, folder: str, deck: str, *, refs: tuple[str, ...] = ()) -> list[Entry]:
    src = base / "opm-tests" / folder
    files = deck_files(src / deck)
    out = [Entry(f"inbox/{f.relative_to(src).as_posix()}", f) for f in files]
    out += [Entry(f"reference/{Path(r).name}", src / r, how="Eclipse's run of the deck, as opm-tests keeps it")
            for r in refs]
    return out


def _norne_entries(base: Path, case: Path) -> list[Entry]:
    """The Norne sample study's inbox, as `arsnt study init --sample norne` fills it (one definition: #267)."""
    from .studies import SAMPLE_STUDIES
    box = case / "inbox"
    box.mkdir(parents=True, exist_ok=True)
    src = base / "opm-tests/norne"
    out = [Entry(f"inbox/{rel}", src / rel) for rel in SAMPLE_STUDIES["norne"]["inbox"](base, box)]
    for ext in ("SMSPEC", "UNSMRY"):
        out.append(Entry(f"reference/NORNE_ATW2013.{ext}", src / f"ECL.2014.2/NORNE_ATW2013.{ext}",
                         how="Eclipse's 2014 run of the deck, as opm-tests keeps it"))
    return out


# ------------------------------------------------------------------ Volve
def _volve(rel: str, dst: str, provenance: str = "original", how: str = "") -> Entry:
    from ..verify import tc09_volve as volve
    return Entry(dst, volve.RAW / rel, provenance, VOLVE_SOURCE, VOLVE_LICENCE, how)


def _volve_geo(base: Path, case: Path) -> list[Entry]:
    from ..verify import tc04_geo, tc09_volve as volve
    out = [_volve(r, f"GEO_INPUTS/inbox/{r}") for r in tc04_geo.inbox()]
    out += [_volve(r, f"VOLVE_GEO/inbox/{r}") for r in volve.GEO_FILES]
    p = case / "VOLVE_GEO/inbox/geo.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(volve.hugin_spec(), indent=1))
    out.append(Entry("VOLVE_GEO/inbox/geo.json", None, "engineer", "ARSNT's test case TC-04", VOLVE_LICENCE,
                     "the grid of the Hugin: top to base, 10 layers, 100 m cells a kilometre around the F wells' "
                     "Hugin picks, the top from its depth horizon"))
    return out


def _volve_wells(base: Path, case: Path) -> list[Entry]:
    from ..verify import tc05_wells
    return [_volve(r, f"inbox/{r}") for r in tc05_wells.INBOX]


def _files(base: Path, case: Path) -> list[Entry]:
    from ..verify import tc07_files
    out = []
    for dst, (src, _) in tc07_files.FILES.items():
        volve = Path(src).is_relative_to(tc07_files.RAW)
        out.append(Entry(f"inbox/{dst}", src, "original", VOLVE_SOURCE if volve else OPM_SOURCE,
                         VOLVE_LICENCE if volve else OPM.licence, "renamed for the inbox; the bytes as they came"))
    return out


def _volve_whole(base: Path, case: Path) -> list[Entry]:
    """TC-08's inbox, made as TC-08 makes it: in a scratch workspace, from the raw data and Volve's deck."""
    from ..verify import tc09_volve as volve
    from ..verify.core import workspace
    box = case / "inbox"
    keep = os.environ.get("ARSNT_CONFIG")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            cfg, con = workspace(Path(tmp) / "ws", verify=False)
            w = volve.whole_inbox(cfg, con, box)
            con.close()
        finally:
            if keep is None:
                os.environ.pop("ARSNT_CONFIG", None)
            else:
                os.environ["ARSNT_CONFIG"] = keep
    out = []
    for f in sorted(p for p in box.rglob("*") if p.is_file()):
        rel = f.relative_to(box).as_posix()
        prov, how = w["made"].get(rel, ("original", ""))
        out.append(Entry(f"inbox/{rel}", None if rel in w["made"] else volve.RAW / rel, prov, VOLVE_SOURCE,
                         VOLVE_LICENCE, how))
    return out


DECK_STEPS = """arsnt data from-deck {name} {deck} --complete
    the deck read into the study's data; the data task done
arsnt study build fluid {name} --complete
    then geo, res and well the same way; each waits for your review: open its QC report (arsnt review list),
    approve it (arsnt review approve <kind> <id>): approving it adopts it as the study's model and completes
    its task (a later version is adopted only when you say: arsnt study adopt {name} <kind> <id>)
arsnt study build deck {name} --complete
    the deck rebuilt from the four models and initialised: look at its initial state, accept it
    (arsnt review accept-init <deck id>): accepting it adopts the deck and completes its task
arsnt study run {name}"""
RAW_STEPS = """arsnt data load {name} --complete
    every file read, filed in the study's data/ and checked; what is missing said per modeler"""


def _deck_case(key, title, verify, folder, deck, result, refs=(), notes=(), first=""):
    return Case(key, title, verify, ["opm-tests"],
                [Study(key.upper(), f'--requirement "{title} (case folder {key})"',
                       first + DECK_STEPS.replace("{deck}", deck))],
                result, lambda b, c: _deck_entries(b, folder, deck, refs=refs), notes=list(notes), opm=(folder,))


CASES = [
    _deck_case("spe1", "SPE1: a gas injection into an undersaturated oil, from its deck", ["TC-02"], "spe1",
               "SPE1CASE1.DATA", "The deck read and rebuilt from four models: the rebuilt deck holds the same "
               "grid, tables, wells and schedule as SPE1CASE1.DATA (arsnt deck diff <rebuilt> against it); OPM "
               "Flow runs it to its end."),
    _deck_case("spe3", "SPE3: a gas condensate with gas cycling, from its deck", ["TC-02", "SPE3-ECL"], "spe3",
               "SPE3CASE1.DATA", "The deck rebuilt as for SPE1, and OPM Flow's run of it against Eclipse's "
               "(reference/): the field's and the producer's oil at the end, as below.", refs=("eclipse-simulation/SPE3CASE1.SMSPEC", "eclipse-simulation/SPE3CASE1.UNSMRY")),
    _deck_case("spe9", "SPE9: a heterogeneous black oil with 26 wells, from its deck", ["TC-02"],
               "spe9", "SPE9.DATA", "The deck read and rebuilt from four models, the same as SPE9.DATA; OPM Flow "
               "runs it to its end."),
    _deck_case("spe10", "SPE10 Model 2: a 1.1 million cell waterflood, from its deck", ["SPE10"], "spe10",
               "SPE10-MOD02-01.DATA", "The deck read and rebuilt from four models (its arrays as files). OLDTRAN "
               "is dropped with a warning (OPM Flow doesn't support it; on this cartesian grid it changes nothing).",
               notes=["SPE10 Model 2's properties are in the public domain (Christie and Blunt, SPE 72469); the deck "
                      "is OPM's (ODbL).",
                      "OPM Flow 2026.04 refuses to start the deck as published: its saturation end-points fail "
                      "Flow's consistency check by a rounding (SOGCR -5.6e-17). The study turns that check off "
                      "(arsnt study flow-options, the first step), for every Flow run of its decks."],
               first="arsnt study flow-options {name} --check-satfunc-consistency=false\n"
                     "    Flow's saturation consistency check off for this study: the published end-points fail "
                     "it by a rounding\n"),
    Case("norne", "Norne: a real field from its deck, 1997-2006", ["TC-02", "NORNE-ECL", "NORNE-HM"], ["opm-tests"],
         [Study("NORNE", "--sample norne (fills the inbox itself) or --requirement \"Norne from its deck\" "
                "--start-date 1997-11-06 --end-date 2006-12-01 --report monthly",
                DECK_STEPS.replace("{deck}", "NORNE_ATW2013.DATA") +
                "\narsnt hm misfit <run id> --study {name}\n    how far the run is from Norne's measured history")],
         "The deck read (46 x 112 x 22, 44,927 active cells, 36 wells) and rebuilt from four models; OPM Flow runs "
         "1997-2006 and its field totals are compared with Eclipse's 2014 run (reference/), as below; the "
         "history match's misfit, well by well, against Norne's measured history.", _norne_entries,
         notes=["This is the inbox `arsnt study init <name> --sample norne` fills."], opm=("norne",)),
    Case("volve-geo", "Volve geo inputs: tops, LAS logs, horizons, grid spec", ["TC-04"], ["volve-raw"],
         [Study("GEO_INPUTS", '--requirement "geo inputs on Volve\'s raw data"', RAW_STEPS,
                "GEO_INPUTS/inbox"),
          Study("VOLVE_GEO", '--requirement "Volve\'s geo model from raw data"', RAW_STEPS +
                "\narsnt study build geo {name}", "VOLVE_GEO/inbox")],
         "GEO_INPUTS: each pick stored with its x, y and TVDSS, each LAS byte for byte and tied to its well; "
         "porosity found for F-1 C and F-12 (PHIF), said missing for F-11 and F-14. VOLVE_GEO: geo ready and "
         "built, the logs placed in TVD with EDM's surveys, how far the Hugin top horizon is from the tops said.",
         _volve_geo, VOLVE_CREDIT),
    Case("volve-wells", "Volve well inputs: wellheads, surveys, perforations", ["TC-05"], ["volve-raw"],
         [Study("WELL_INPUTS", '--requirement "well inputs on Volve\'s raw data"', RAW_STEPS)],
         "Every named wellbore with its wellhead and KB, the surveys as EDM gives them, the perforations (the "
         "undated ones from the well's first production), each well's type and phase from the production "
         "workbook; a trajectory for each completed well with a survey.", _volve_wells, VOLVE_CREDIT),
    Case("files", "File data: seismic, surfaces, grids, a report", ["TC-07"], ["volve-raw", "opm-tests"],
         [Study("FILES_REAL", '--requirement "file data on real files"', RAW_STEPS)],
         "Each file filed in data/<category>/ byte for byte (seismic, surfaces, grids, documents), listed by "
         "category, and it opens: the VSP in segyio (312 traces, 1997 samples, 250 us), the grids in opm.io, the "
         "horizons in ARSNT's reader, the PUD as a PDF.", _files, VOLVE_CREDIT + "; OPM (Norne's grids)",
         opm=("norne",)),
    Case("volve-whole", "Volve: the whole study from raw data to a run", ["TC-08"], ["volve-raw", "volve"],
         [Study("VOLVE_WHOLE", '--requirement "Volve, the whole study from raw data" --start-date 2007-09-01 '
                '--end-date 2016-10-01 --report yearly', RAW_STEPS + "\nthe fluid: see below\n"
                "arsnt study build geo {name} --complete, then res and well\narsnt study build deck {name} "
                "--complete\narsnt study run {name}")],
         "Geo, res and well ready from the inbox; the models built; the deck initialised with its fluids in place "
         "and pressure as arsnt verify TC-08's references say, then run 2007-2016.", _volve_whole, VOLVE_CREDIT,
         notes=["Volve's raw data has no PVT or SCAL report and leaves some wells without type or perforations. "
                "Those parts are REVERSE-ENGINEERED from Volve's simulation deck (the volve data set), each file "
                "marked so in MANIFEST.csv: geo.json's contacts, rock and SCAL, `wells from the deck.csv`, "
                "`perforations from the deck.csv`.",
                "The fluid model comes from the deck's PVT tables of the region with the most pore volume: no "
                "inbox file carries it, and no arsnt command builds it yet. `arsnt verify TC-08` builds it from "
                "the volve data set before the other models."]),
]
BY_KEY = {c.key: c for c in CASES}


# ------------------------------------------------------------------ building
def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def references(case: Case) -> list[str]:
    """The case's numbers as arsnt verify checks them (verify/references.json), as table rows."""
    from ..verify.core import references as refs
    rows = []
    for v in case.verify:
        for k, r in refs().get(v, {}).items():
            tol = (f"± {r['abs']} {r.get('unit', '')}".strip() if "abs" in r else f"± {r['rel'] * 100:g} %" if "rel" in r else
                   f"{r.get('min', '')} to {r.get('max', '')}")
            rows.append(f"| {v} | {k} | {r.get('value', '')} {r.get('unit', '')} | {tol} |")
    return (["| case | measure | value | tolerance |", "| --- | --- | --- | --- |", *rows, ""] if rows else [])


def readme(case: Case, entries: list[Entry]) -> str:
    kinds = sorted({e.provenance for e in entries}, key=list(PROVENANCE).index)
    studies = []
    for s in case.studies:
        studies.append(f"### {s.name}\n\n```\narsnt study init {s.name} {s.init}\ncp -r {s.folder}/. "
                       f"\"$ARSWS_STUDIES/{s.name}/inbox/\"\n{s.steps.format(name=s.name)}\n```")
    sources = sorted({(e.source, e.licence) for e in entries})
    return "\n".join([
        f"# {case.title}", "", f"Case folder `{case.key}`.",
        "",
        f"Checked by `arsnt verify {' '.join(case.verify)}`. The data sets it is built from: "
        f"{', '.join(case.needs)} (`arsnt samples list -v`).", "",
        "## Run it", "",
        "Copy the inbox into a new study's inbox (`$ARSWS_STUDIES` is the workspace's studies folder), then run "
        "the steps:", "", *studies, "",
        "## The result to expect", "", case.result, "", *references(case),
        *(["## Notes", "", *[f"- {n}" for n in case.notes], ""] if case.notes else []),
        "## Where the files come from", "",
        "MANIFEST.csv lists every file with its provenance, source, licence and sha256. Provenance:", "",
        *[f"- **{k}**: {PROVENANCE[k]} ({sum(e.provenance == k for e in entries)} file(s))" for k in kinds], "",
        *(["**Some inputs here are reverse-engineered from a simulation deck, not measured data**: they stand in "
           "for what the raw data doesn't have. Don't read them as field measurements.", ""]
          if "reverse-engineered" in kinds else []),
        "## Source, licence and credit", "",
        *[f"- {s}: {lic}" for s, lic in sources],
        f"- Credit: {case.credit}", "",
        "Share this folder with its credit and this README." + (" Volve's data may not be sold." if any(
            e.licence == VOLVE_LICENCE for e in entries) else ""), ""])


def gone(case: Case, base: Path | None = None) -> list[str]:
    """The data sets the case needs that aren't here. Of opm-tests, only the case's own folders count (#272)."""
    base = Path(base) if base else root()
    out = []
    for n in case.needs:
        lack = missing(n, base)
        if n == "opm-tests" and case.opm:
            lack = [r for r in lack if r.split("/")[1] in case.opm]
        if lack:
            out.append(n)
    return out


def build(key: str, to: Path, base: Path | None = None) -> dict:
    """Build one case folder under <to>/<key> (replacing it); returns its files and where it is."""
    case = BY_KEY.get(key)
    if case is None:
        raise SamplesError(f"no case '{key}': {', '.join(BY_KEY)}")
    base = Path(base) if base else root()
    lack = gone(case, base)
    if lack:
        raise SamplesError(f"case {key} needs the sample data {', '.join(lack)}: arsnt samples fetch {' '.join(lack)}"
                           " (volve and volve-raw: --from <folder>)")
    out = Path(to).expanduser() / key
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    entries = case.files(base, out)
    for e in entries:
        dst = out / e.path
        if e.src is not None and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(e.src, dst)
        if not dst.is_file():
            raise SamplesError(f"case {key}: {e.path} wasn't made")
    with open(out / "MANIFEST.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for e in sorted(entries, key=lambda e: e.path):
            w.writerow([e.path, e.provenance, e.source, e.licence, _sha(out / e.path), e.how])
    (out / "README.md").write_text(readme(case, entries))
    return {"case": key, "folder": str(out), "files": len(entries),
            "provenance": {k: sum(e.provenance == k for e in entries) for k in PROVENANCE}}


def index(to: Path) -> Path:
    """<to>/README.md: every case folder there, one line each."""
    lines = ["# ARSNT case folders", "",
             "One folder per test case: copy its inbox into a new study's inbox and run the steps in its README to "
             "get the case's result. Built by `arsnt samples cases build` from the sample data (`arsnt samples "
             "list -v`); each folder's MANIFEST.csv says where every file comes from, and marks the inputs "
             "reverse-engineered from a deck.", "",
             "| case | what | checked by | files |", "| --- | --- | --- | --- |"]
    for c in CASES:
        m = Path(to).expanduser() / c.key / "MANIFEST.csv"
        if m.is_file():
            n = len(m.read_text().splitlines()) - 1
            lines.append(f"| [{c.key}]({c.key}/README.md) | {c.title} | {' '.join(c.verify)} | {n} |")
    lines += ["", "TC-09 (Volve's raw data, every type together) has no folder: its inbox is the volve-raw data set "
              "as it is.", ""]
    p = Path(to).expanduser() / "README.md"
    p.write_text("\n".join(lines))
    return p


def check(folder: Path) -> list[str]:
    """A built case folder against its MANIFEST.csv: each file there with its sha256, and no other file."""
    folder = Path(folder)
    rows = list(csv.DictReader(open(folder / "MANIFEST.csv")))
    bad = [r["file"] for r in rows if not (folder / r["file"]).is_file() or _sha(folder / r["file"]) != r["sha256"]]
    listed = {r["file"] for r in rows} | {"MANIFEST.csv", "README.md"}
    extra = [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()
             and p.relative_to(folder).as_posix() not in listed]
    return [f"{f}: changed or missing" for f in bad] + [f"{f}: not in MANIFEST.csv" for f in extra]


# ------------------------------------------------------------------ the checksums ARSNT keeps (#272)
DIGESTS = Path(__file__).with_name("cases.json")


def recorded() -> dict:
    """{case: {file: sha256}}: every file of each case folder as ARSNT was verified on it, README.md and
    MANIFEST.csv included."""
    return json.loads(DIGESTS.read_text()) if DIGESTS.is_file() else {}


def digests(folder: Path) -> dict[str, str]:
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): _sha(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def record(to: Path, keys: list[str], base: Path | None = None) -> Path:
    """Keep the checksums of the built folders <to>/<key> in cases.json, and the opm-tests files each reads in
    case_sources.json (a maintainer's step, reviewed in its pull request like reference.json); the other cases'
    stay as they are."""
    ref = recorded()
    srcs = json.loads(SOURCES.read_text()) if SOURCES.is_file() else {}
    for k in keys:
        ref[k] = digests(Path(to).expanduser() / k)
        opm = sources(k, base)
        if opm:
            srcs[k] = opm
        else:
            srcs.pop(k, None)
    DIGESTS.write_text(json.dumps({k: ref[k] for k in sorted(ref)}, indent=1) + "\n")
    SOURCES.write_text(json.dumps({k: srcs[k] for k in sorted(srcs)}, indent=1) + "\n")
    return DIGESTS


SOURCES = Path(__file__).with_name("case_sources.json")


def sources(key: str, base: Path | None = None) -> list[str]:
    """The opm-tests files a case reads, relative to opm-tests (#273): what `arsnt samples fetch --for <case>` gets,
    and nothing else. Read from the case's own definition, so it needs the files there (recorded for the others)."""
    base = Path(base) if base else root()
    opm = (base / "opm-tests").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        entries = BY_KEY[key].files(base, Path(tmp))
    out = set()
    for e in entries:
        if e.src is not None and Path(e.src).resolve().is_relative_to(opm):
            out.add(Path(e.src).resolve().relative_to(opm).as_posix())
    return sorted(out)


def recorded_sources(key: str) -> list[str]:
    """The opm-tests files the case reads, as recorded (#273); [] for a case that reads none."""
    return (json.loads(SOURCES.read_text()) if SOURCES.is_file() else {}).get(key, [])


def compare(folder: Path, key: str) -> dict:
    """A built case folder against the checksums ARSNT keeps: matches, or the files changed, missing or extra."""
    want = recorded().get(key)
    if want is None:
        return {"case": key, "state": "unrecorded", "files": 0, "problems": [f"ARSNT keeps no checksums for {key}"]}
    if not Path(folder).is_dir():
        return {"case": key, "state": "missing", "files": 0, "problems": [f"{folder} isn't there"]}
    got = digests(folder)
    problems = ([f"{f}: changed" for f in want if f in got and got[f] != want[f]]
                + [f"{f}: missing" for f in want if f not in got]
                + [f"{f}: not in the case" for f in got if f not in want])
    return {"case": key, "state": "differs" if problems else "matches", "files": len(want), "problems": problems}
