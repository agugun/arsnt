"""Guided sample studies (#144): `arsnt study init <name> --sample <sample>` starts a study whose inbox holds a whole
set of data from the sample data sets, so a new user learns the workflow on data whose answers are known before using
their own.

norne       (#265) a real field from its deck: OPM's Norne deck and its include files, read into the study's data
            (arsnt data from-deck), rebuilt into four models, run, matched against its 1997-2006 history and
            forecast. The User Guide's guided study.
troll-west  a study from raw data (PVT and SCAL reports, logs, tops, a plan); testing/whole_study_check.py runs it
            end to end."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import SamplesError, missing as missing_files, root

TROLL_WELLS = ["31_2-1", "31_2-7", "31_2-8", "31_2-9", "31_2-10", "31_2-21 S"]
TROLL_GEO = {"surfaces": ["Sognefjord Fm. Top", "Fensfjord Fm. Top", "Krossfjord Fm. Top"], "layers": [10, 10],
             "areal": {"x0": 523000.0, "y0": 6736000.0, "dx": 125.0, "dy": 125.0, "nx": 64, "ny": 200},
             # Sodir's wellbore history of 31/2-5: gas 1536-1579 m, oil to an OWC at 1600 m (RKB; KB 32 m)
             "contacts": {"datum_depth": 1547.0, "datum_pressure": 158.0, "owc_depth": 1568.0, "goc_depth": 1547.0},
             "regions": {"SATNUM": {"by": "zone", "values": {"Sognefjord Fm. Top": 1, "Fensfjord Fm. Top": 2}}}}


def _troll_west_inbox(base: Path, box: Path) -> list[str]:
    force = base / "geo/force-2020"
    copied = []
    for p in (base / "pvt/sodir-31-2-14/PVT 31-2-14 C10+ SG by hand.xlsx",
              base / "scal/sodir-31-2-5/SCAL 31-2-5 Corey.xlsx",
              force / "NPD_Lithostratigraphy_member_formations_all_wells.xlsx",
              force / "troll-31-2-interpreted/surveys.csv", force / "troll-31-2-wells/wells.csv",
              *(force / "troll-plan" / f for f in ("plan_wells.csv", "plan_surveys.csv", "perforations.csv",
                                                     "controls.csv"))):
        shutil.copy(p, box / p.name)
        copied.append(p.name)
    (box / "logs").mkdir(exist_ok=True)
    for w in TROLL_WELLS:
        shutil.copy(force / "troll-31-2-interpreted" / f"{w}.las", box / "logs" / f"{w}.las")
        copied.append(f"logs/{w}.las")
    (box / "geo.json").write_text(json.dumps(TROLL_GEO, indent=2))
    copied.append("geo.json")
    return copied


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
    "troll-west": {
        "title": "Troll West: two horizontal producers in the oil leg, 10 years",
        "requirement": "Learn ARSNT on sample data: Troll West's thin oil leg, two horizontal producers, 10 years "
                       "(arsnt study init --sample troll-west)",
        "start_date": "2026-01-01", "years": 10, "report": "yearly",
        "needs": ["pvt-31-2-14", "scal-31-2-5", "force-2020", "troll-west-plan"],
        "inbox": _troll_west_inbox,
        "next": """What is in the inbox (all from the sample data, arsnt samples list -v):
  PVT 31-2-14 C10+ SG by hand.xlsx   the fluid: Sodir's PVT report of well 31/2-14, typed into the template
  SCAL 31-2-5 Corey.xlsx             relative permeability and capillary pressure, Corey fits to well 31/2-5
  NPD_Lithostratigraphy_*.xlsx       formation tops of every well (Sodir); logs/*.las: six Troll wells
  surveys.csv, wells.csv             where the six wells are; plan_*.csv, perforations.csv, controls.csv: the plan
  geo.json                           the grid: 125 m cells, Sognefjord and Fensfjord, 10 layers each, contacts

Next, from the terminal (or in Claude: "load the data of {name}, then build the models"):
  arsnt data check {name}                  what the inbox holds; nothing is written
  arsnt data load {name} --complete        loads it and completes the data task; expect warnings only (wells
                                           with tops but no logs, tops outside the grid); fluid, geo and well
                                           ready (res after geo)
  arsnt study build fluid {name} --complete
      expect a stop: Bo and Rs miss tolerance after regression (the C10+ density was derived by hand). Your
      decision; to accept it: the same command with --accept-tolerance-miss
  arsnt study build geo {name} --complete  expect grid 64 x 200 x 20, 0 fail findings
  Each model waits for you: open its QC report (arsnt review list), approve it at your terminal
  (arsnt review approve geo <id>), then arsnt study task {name} geo complete --result '{{"version_id": <id>}}'.
  Then res and well the same way, then:
  arsnt study build deck {name} --complete
      the validated deck, initialised; look at its initial state, accept it (arsnt review accept-init <deck id>),
      complete the deck task
  arsnt study run {name}                   OPM Flow runs the 10 years; arsnt results open shows them
The User Guide's "Learn with sample data" walks through each step and what you should see.""",
    },
}


def fill_inbox(sample: str, folder: Path, base: Path | None = None) -> list[str]:
    """Copy a sample study's raw data into <folder>/inbox; the data sets it needs must be fetched and derived."""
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
