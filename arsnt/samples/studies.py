"""Guided sample studies (#144, #273): `arsnt study init <name> --sample <sample>` starts a study whose inbox holds a
whole set of data from the sample data sets, so a new user learns the workflow on data whose answers are known before
using their own. `arsnt samples studies` lists them, with what each teaches, its download, its needs and its time;
`--sample` alone starts the recommended one.

spe1        (recommended) the whole workflow in minutes: SPE1's deck read, its four models rebuilt and reviewed,
            the deck rebuilt, initialised and run (Odeh 1981)
spe9        a heterogeneous black oil with 26 wells (Killough 1995)
norne       (#265) a real field from its deck: OPM's Norne deck and its include files, read into the study's data
            (arsnt data from-deck), rebuilt into four models, run, matched against its 1997-2006 history and
            forecast. The User Guide's guided study, and the next step after SPE1.
spe10       a large model: SPE10 Model 2, 1.1 million cells (Christie and Blunt 2001)

Each takes only the opm-tests files it reads (arsnt samples fetch --for <sample>), as recorded beside the case
folders (case_sources.json). A sample study whose data's terms weren't clear enough to share was removed in 1.0
(#267): REMOVED says what to start instead."""
from __future__ import annotations

import shutil
import textwrap
from pathlib import Path

from . import SamplesError, root

def _norne_inbox(base: Path, box: Path) -> list[str]:
    """The Norne deck and every file under its INCLUDE folder (the deck's includes, and the prediction schedules
    a forecast can start from)."""
    src = base / "opm-tests/norne"
    shutil.copy(src / NORNE_DECK, box / NORNE_DECK)
    copied = [NORNE_DECK]
    for f in sorted(p for p in (src / "INCLUDE").rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        (box / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(f, box / rel)
        copied.append(rel.as_posix())
    return copied


NORNE_DECK = "NORNE_ATW2013.DATA"

def _deck_inbox(case: str):
    """The inbox of a deck's case folder: the deck and the files it includes (one definition with the case, #273)."""
    def fill(base: Path, box: Path) -> list[str]:
        import tempfile

        from .cases import BY_KEY
        copied = []
        with tempfile.TemporaryDirectory() as tmp:
            for e in BY_KEY[case].files(base, Path(tmp)):
                if not e.path.startswith("inbox/"):
                    continue
                rel = e.path.removeprefix("inbox/")
                (box / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(e.src if e.src is not None else Path(tmp) / e.path, box / rel)
                copied.append(rel)
        return copied
    return fill


def _deck_next(deck: str, holds: str, run: str, first: str = "") -> str:
    return f"""What is in the inbox (OPM's opm-tests, arsnt samples list -v):
  {deck:22s}{holds}

Next, from the terminal (or in Claude: "read the {deck} deck into {{name}}, then build the models"):
{first}  arsnt data from-deck {{name}} {deck} --complete   reads it into the study's data; the period is the deck's
  arsnt study build fluid {{name}} --complete       then geo, res and well the same way
  Each model waits for you: open its QC report (arsnt review list), approve it at your terminal
  (arsnt review approve <kind> <id>): approving it adopts it as the study's model and completes its task.
  arsnt study build deck {{name}} --complete
      the deck rebuilt from the four models, initialised; look at its initial state, accept it
      (arsnt review accept-init <deck id>): accepting it adopts the deck and completes its task
  arsnt study run {{name}}                          OPM Flow runs it ({run})
The User Guide's "Learn with sample data" walks through each step."""


RECOMMENDED = "spe1"

# what `arsnt samples studies` says of each, in its order; download, disk and minutes are measured (#273): the
# download from opm-tests at its commit, the disk a study's workspace takes after its run, the minutes the machine
# takes for every step with no wait for a person (your reviews come on top)
SAMPLE_STUDIES = {
    "spe1": {
        "title": "SPE1: gas injected into an undersaturated oil, from its deck",
        "teaches": "Start here: the whole workflow, 300 cells",
        "about": "SPE's first comparative solution project (Odeh, 1981): 10 x 10 x 3 cells, one gas injector and "
                 "one producer, 10 years. Its deck is read into the study's data, rebuilt into the four models you "
                 "review, then rebuilt into a deck, initialised and run.",
        "requirement": "Learn ARSNT on sample data: SPE1 from its deck (arsnt study init --sample spe1)",
        "case": "spe1", "needs": ["opm-tests"], "memory": "",
        "inbox": _deck_inbox("spe1"),
        "next": _deck_next("SPE1CASE1.DATA", "SPE1's deck: 10 x 10 x 3 cells, 2 wells, 10 years", "seconds"),
        "then": "norne",
    },
    "spe9": {
        "title": "SPE9: a heterogeneous black oil with 26 wells, from its deck",
        "teaches": "A heterogeneous field with 26 wells",
        "about": "SPE's ninth comparative solution project (Killough, 1995): 24 x 25 x 15 cells, 25 producers and "
                 "a water injector, permeability varying cell to cell. The same steps as SPE1, on a field with many "
                 "wells.",
        "requirement": "Learn ARSNT on sample data: SPE9 from its deck (arsnt study init --sample spe9)",
        "case": "spe9", "needs": ["opm-tests"], "memory": "",
        "inbox": _deck_inbox("spe9"),
        "next": _deck_next("SPE9.DATA", "SPE9's deck and its permeability and tops: 24 x 25 x 15 cells, 26 wells",
                           "about 15 seconds"),
    },
    "norne": {
        "title": "Norne: a real field from its deck, 1997-2006 history, then a forecast",
        "teaches": "A real field: history match and forecast",
        "about": "Equinor's Norne field in the Norwegian Sea, as OPM publishes it: 46 x 112 x 22 cells (44,927 "
                 "active), 36 wells, 1997-2006 with its measured history. Rebuilt and run, then matched against "
                 "its history and forecast. The User Guide's guided study.",
        "requirement": "Learn ARSNT on sample data: Norne from its deck, matched against its 1997-2006 history, "
                       "then a forecast (arsnt study init --sample norne)",
        "start_date": "1997-11-06", "end_date": "2006-12-01", "report": "monthly",
        "case": "norne", "needs": ["opm-tests"], "memory": "",
        "inbox": _norne_inbox,
        "next": """What is in the inbox (OPM's opm-tests, arsnt samples list -v):
  NORNE_ATW2013.DATA    Norne's deck (Equinor's North Sea field, 2013 version): 46 x 112 x 22 cells, 36 wells
  INCLUDE/              the files it includes (grid, PVT, SCAL, faults, the 1997-2006 history schedule) and
                        prediction schedules (PRED_*.SCH)

Next, from the terminal (or in Claude: "read the Norne deck into {name}, then build the models"):
  arsnt data from-deck {name} NORNE_ATW2013.DATA --check      what the deck holds; nothing is written
  arsnt data from-deck {name} NORNE_ATW2013.DATA --complete   reads it into the study's data and completes the
                                                              data task; the period is the deck's
  arsnt study build fluid {name} --complete                   then geo, res and well the same way
  Each model waits for you: open its QC report (arsnt review list), approve it at your terminal
  (arsnt review approve <kind> <id>): approving it adopts it as the study's model and completes its task.
  arsnt study build deck {name} --complete
      the deck rebuilt from the four models, initialised; look at its initial state, accept it
      (arsnt review accept-init <deck id>): accepting it adopts the deck and completes its task
  arsnt study run {name}                     OPM Flow runs 1997-2006 (about 6 min); arsnt results open shows it
  arsnt hm misfit <run id> --study {name}    how far the run is from Norne's measured history, well by well
The User Guide's "Learn with sample data" walks through each step, then a history-match sensitivity and a
forecast.""",
    },
    "spe10": {
        "title": "SPE10 Model 2: a 1.1 million cell waterflood, from its deck",
        "teaches": "A large model: 1.1 million cells",
        "about": "SPE's tenth comparative solution project, Model 2 (Christie and Blunt, 2001): 60 x 220 x 85 "
                 "cells, a five-spot waterflood over 2,000 days. What a large model asks of the machine. OPM Flow "
                 "refuses its published saturation end-points by a rounding, so the study turns that check off "
                 "for its runs.",
        "requirement": "Learn ARSNT on sample data: SPE10 Model 2 from its deck (arsnt study init --sample spe10)",
        "case": "spe10", "needs": ["opm-tests"], "memory": "8 GB of memory",
        "flow_options": ["--check-satfunc-consistency=false"],
        "inbox": _deck_inbox("spe10"),
        "next": _deck_next("SPE10-MOD02-01.DATA", "SPE10 Model 2's deck and its permeability, porosity and tops: "
                           "60 x 220 x 85 cells", "about 37 minutes",
                           "  (the study's Flow options are set: --check-satfunc-consistency=false, for every run)\n"),
    },
}

# retired sample aliases (#267, #410): refused offline without fetching any data
_RETIRED_MSG = (
    "that sample study was removed in 1.0 (#267): the terms of the well reports it was built from "
    "aren't clear enough to share them. Start the SPE1 or Norne study instead: "
    "arsnt study init NORNE --sample norne"
)
REMOVED = {"troll-west": _RETIRED_MSG, "trollwest": _RETIRED_MSG}


def retired_error(sample: str) -> str | None:
    key = sample.strip().lower().replace("_", "-").replace(" ", "-")
    return REMOVED.get(key)


def fill_inbox(sample: str, folder: Path, base: Path | None = None) -> list[str]:
    """Copy a sample study's raw data into <folder>/inbox; the data sets it needs must be fetched and derived."""
    if msg := retired_error(sample):
        raise SamplesError(msg)
    if sample not in SAMPLE_STUDIES:
        raise SamplesError(f"no sample study '{sample}': {', '.join(SAMPLE_STUDIES)}")
    s = SAMPLE_STUDIES[sample]
    base = base or root()
    lack = lacking(sample, base)
    if lack:
        raise SamplesError(lack)
    box = folder / "inbox"
    box.mkdir(parents=True, exist_ok=True)
    return s["inbox"](base, box)


def sample_of(spec: dict, requirement: str = "") -> str | None:
    """The sample study a study was started from: its spec's `sample` (#254), or for a study made before that was
    recorded, the sample's own requirement text."""
    if spec.get("sample") in SAMPLE_STUDIES:
        return spec["sample"]
    return next((k for k, v in SAMPLE_STUDIES.items() if (requirement or spec.get("requirement")) == v["requirement"]),
                None)


def fill_missing(sample: str, folder: Path, base: Path | None = None) -> dict:
    """Put back in <folder>/inbox the sample study's raw files it lacks, from the data library: the files
    `study init --sample` copies, none overwritten (#254)."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        files = fill_inbox(sample, Path(tmp), base)
        box = Path(folder) / "inbox"
        added, kept = [], []
        for rel in files:
            dst = box / rel
            if dst.exists():
                kept.append(rel)
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(Path(tmp) / "inbox" / rel, dst)
            added.append(rel)
    return {"added": added, "kept": kept}


# measured on the maintainer's machine (#273): MB downloaded from opm-tests at its commit (git's own ~0.35 MB
# included), MB the study's workspace takes after its run, minutes of machine time for every step (reviews on top),
# and the most memory one step took
MEASURED = {    # 2026-12-09, OPM Flow 2026.04, one machine (16 threads): every step with --complete, auto-approved
    "spe1": {"download_mb": 0.4, "disk_mb": 24, "minutes": 0.3, "memory_mb": 220},
    "spe9": {"download_mb": 0.5, "disk_mb": 27, "minutes": 0.5, "memory_mb": 280},
    "norne": {"download_mb": 60, "disk_mb": 485, "minutes": 6.5, "memory_mb": 680},
    "spe10": {"download_mb": 77, "disk_mb": 970, "minutes": 40, "memory_mb": 6830},
}


def lacking(sample: str, base: Path | None = None) -> str:
    """What the sample study needs that isn't here, and the command that gets it ('' when it's all here)."""
    from .cases import BY_KEY, gone
    s = SAMPLE_STUDIES[sample]
    lack = gone(BY_KEY[s["case"]], base)
    if not lack:
        return ""
    m = MEASURED.get(sample, {})
    return (f"the {sample} study needs its files from {', '.join(lack)}: arsnt samples fetch --for {sample}"
            + (f" (about {_mb(m['download_mb'])} to download)" if m.get("download_mb") else ""))


def _mb(v: float) -> str:
    return f"{v * 1000:.0f} KB" if v < 1 else f"{v:.0f} MB" if v >= 10 else f"{v:.1f} MB"


def _time(minutes: float) -> str:
    return "under a minute" if minutes < 1 else f"about {minutes:.0f} min" if minutes < 90 else \
        f"about {minutes / 60:.1f} h"


def listing(base: Path | None = None) -> list[dict]:
    """Each sample study, as `arsnt samples studies` says it (#273), the recommended one first."""
    out = []
    for k, s in SAMPLE_STUDIES.items():
        m = MEASURED.get(k, {})
        out.append({"sample": k, "recommended": k == RECOMMENDED, "title": s["title"], "teaches": s["teaches"],
                    "download": _mb(m["download_mb"]) if m.get("download_mb") else "",
                    "disk": _mb(m["disk_mb"]) if m.get("disk_mb") else "",
                    "time": _time(m["minutes"]) if m.get("minutes") else "",
                    "needs": s["memory"] or "nothing more", "here": not lacking(k, base),
                    "data": ", ".join(s["needs"])})
    return out


def describe(sample: str, base: Path | None = None) -> str:
    """Everything about one sample study before it's started (#273)."""
    from .catalog import BY_NAME
    if msg := retired_error(sample):
        raise SamplesError(msg)
    if sample not in SAMPLE_STUDIES:
        raise SamplesError(f"no sample study '{sample}': {', '.join(SAMPLE_STUDIES)}")
    s, row = SAMPLE_STUDIES[sample], next(r for r in listing(base) if r["sample"] == sample)
    data = [BY_NAME[n] for n in s["needs"]]
    lines = [f"{sample}: {s['title']}" + ("  (recommended to start)" if row["recommended"] else ""), "",
             *textwrap.wrap(s["about"], 110), "",
             f"  data       {', '.join(d.title for d in data)}",
             f"  source     {', '.join(d.source for d in data)}",
             f"  licence    {', '.join(d.licence for d in data)}",
             f"  credit     {', '.join(d.credit for d in data)}",
             f"  download   {row['download'] or 'to be measured'}" + ("  (already here)" if row["here"] else
                                                                        f"  (arsnt samples fetch --for {sample})"),
             f"  disk       {row['disk'] or 'to be measured'} for the study, after its run",
             f"  time       {row['time'] or 'to be measured'} of the machine's time, your reviews on top",
             f"  needs      {row['needs']}", "",
             f"Start it: arsnt study init <name> --sample {sample}"]
    if s.get("then"):
        lines.append(f"Then: {s['then']} (arsnt samples studies {s['then']})")
    return "\n".join(lines)
