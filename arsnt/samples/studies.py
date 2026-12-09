"""Guided sample studies (#144): `arsnt study init <name> --sample <sample>` starts a study whose inbox holds a whole
set of data from the sample data sets, so a new user learns the workflow on data whose answers are known before using
their own.

norne       (#265) a real field from its deck: OPM's Norne deck and its include files, read into the study's data
            (arsnt data from-deck), rebuilt into four models, run, matched against its 1997-2006 history and
            forecast. The User Guide's guided study.

A sample study whose data's terms weren't clear enough to share was removed in 1.0 (#267): REMOVED says what to
start instead."""
from __future__ import annotations

import shutil
from pathlib import Path

from . import SamplesError, missing as missing_files, root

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

SAMPLE_STUDIES = {
    "norne": {
        "title": "Norne: a real field from its deck, 1997-2006 history, then a forecast",
        "requirement": "Learn ARSNT on sample data: Norne from its deck, matched against its 1997-2006 history, "
                       "then a forecast (arsnt study init --sample norne)",
        "start_date": "1997-11-06", "end_date": "2006-12-01", "report": "monthly",
        "needs": ["opm-tests"],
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
  (arsnt review approve <kind> <id>), then arsnt study task {name} <kind> complete --result '{{"version_id": <id>}}'.
  arsnt study build deck {name} --complete
      the deck rebuilt from the four models, initialised; look at its initial state, accept it
      (arsnt review accept-init <deck id>), complete the deck task
  arsnt study run {name}                     OPM Flow runs 1997-2006 (about 5 min); arsnt results open shows it
  arsnt hm misfit <run id> --study {name}    how far the run is from Norne's measured history, well by well
The User Guide's "Learn with sample data" walks through each step, then a history-match sensitivity and a
forecast.""",
    },
}


# sample studies that were removed, and what to use instead
REMOVED = {"troll-west": "the troll-west sample study was removed in 1.0 (#267): the terms of the well reports it "
                         "was built from aren't clear enough to share them. Start the Norne study instead: "
                         "arsnt study init NORNE --sample norne"}


def fill_inbox(sample: str, folder: Path, base: Path | None = None) -> list[str]:
    """Copy a sample study's raw data into <folder>/inbox; the data sets it needs must be fetched and derived."""
    if sample in REMOVED:
        raise SamplesError(REMOVED[sample])
    if sample not in SAMPLE_STUDIES:
        raise SamplesError(f"no sample study '{sample}': {', '.join(SAMPLE_STUDIES)}")
    s = SAMPLE_STUDIES[sample]
    base = base or root()
    missing = [n for n in s["needs"] if missing_files(n, base)]
    if missing:
        raise SamplesError(f"the {sample} study needs the sample data {', '.join(missing)}: "
                           f"arsnt samples fetch {' '.join(missing)} --derive")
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
