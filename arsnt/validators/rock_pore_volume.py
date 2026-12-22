"""OPM Flow's ROCK pore-volume formula and the stored ROCK coefficients it uses (#481).

Read from source at pinned commits; nothing here is a rule or a threshold:

- opm-simulators ``opm/models/blackoil/blackoilintensivequantities.hh`` ``updatePorosityImpl`` @ 851b1548: if the
  compressibility is > 0, ``x = cr * (p - p_ref)`` and ``porosity *= 1.0 + x + 0.5 * x * x`` (a second-order
  Taylor form, not ``exp``), with p the oil pressure if oil is active, else water, else gas; otherwise no term.
- ``opm/simulators/flow/FlowProblem.hpp`` ``rockReferencePressure`` @ 851b1548: ROCK item 1, or the cell's initial
  (equilibrated) pressure when ROCKOPTS item 2 is STORE.
- opm-common keyword ``ROCK`` and ``SimulationConfig/RockConfig.cpp`` @ c5d350e7: which ROCK record a cell uses.

The dataset gives the formula and the coefficients only: no pressure range and no sampled curve, which would be an
invented choice. The record selector is the res version's stored one (#485, #487); a deck rebuilt from imported data
may carry its source's own ROCKOPTS, which a res version does not see.
"""
from __future__ import annotations

import copy

SIMULATORS = "OPM/opm-simulators@851b1548276562d57aa56d574fe3ea5a584c7d3e"
COMMON = "OPM/opm-common@c5d350e7fa29e4515d72707c2092bb05928d5542"

FORMULA = {
    "multiplier": "1 + x + x^2/2",
    "x": "cr * (p - p_ref)",
    "applies_when": "cr > 0",
    "otherwise": "no rock compressibility term (multiplier 1)",
    "multiplies": "the reference porosity, before any ROCKTAB/ROCKCOMP compaction multiplier",
    "pressure_phase": "oil if active, else water, else gas",
    "reference_pressure": "ROCK item 1 (p_ref), unless ROCKOPTS item 2 is STORE: then the cell's initial "
                          "equilibrated pressure",
    "not_exponential": True,
    "source": {"repository": SIMULATORS,
               "file": "opm/models/blackoil/blackoilintensivequantities.hh", "function": "updatePorosityImpl"},
    "reference_pressure_source": {"repository": SIMULATORS, "file": "opm/simulators/flow/FlowProblem.hpp",
                                  "function": "rockReferencePressure"},
}

RECORD_SELECTION = {
    "opm_rule": "ROCKOPTS item 3 selects the region array, PVTNUM by default; without ROCKOPTS, ROCK has NTPVT "
                "(TABDIMS item 2) records selected by PVTNUM; ROCKNUM selects only when ROCKOPTS names it with "
                "TABDIMS item 13 declared, or when ROCKCOMP is present with a ROCKNUM array",
    "default_selector": "PVTNUM",
    "source": {"repository": COMMON, "files": ["opm/input/eclipse/share/keywords/000_Eclipse100/R/ROCK",
                                               "opm/input/eclipse/EclipseState/SimulationConfig/RockConfig.cpp"]},
    "res_version_basis": "stored_selector",
    "stored_region_key": "rock.region",
}
# What ARSNT's deck builder does for each stored selector (#482, #485), and how Studio may label the records.
_BY_SELECTOR = {
    "PVTNUM": {"arsnt_built_decks": "PVTNUM: ARSNT writes no ROCKOPTS and refuses a ROCK record count other than the "
                                    "fluid's PVT region count (#482)",
               "note": "rock.region is ARSNT's record key: in built decks record n is PVTNUM region n; do not label "
                       "ROCK records as ROCKNUM regions"},
    "ROCKNUM": {"arsnt_built_decks": "ROCKNUM: ARSNT writes the ROCKNUM array, ROCKOPTS before ROCK and TABDIMS item "
                                     "13, and refuses records not numbered 1..n or a ROCKNUM value without a record "
                                     "(#485)",
                "note": "rock.region is ARSNT's record key: in built decks record n is ROCKNUM region n"},
}
SELECTORS = tuple(_BY_SELECTOR)


def pore_volume_multiplier(p: float, p_ref: float, cr: float) -> float:
    """OPM's multiplier in its order of arithmetic, for tests and for anyone checking a plotted value: not used to
    sample a curve in the dataset."""
    if not cr > 0.0:
        return 1.0
    x = cr * (p - p_ref)
    return 1.0 + x + 0.5 * x * x


def record_selection(selector: str) -> dict:
    """OPM's selection rule and the res version's stored selector (#487), with what built decks do for it."""
    if selector not in _BY_SELECTOR:
        raise ValueError(f"unknown stored rock_selector {selector!r}")
    return {**copy.deepcopy(RECORD_SELECTION), "stored_selector": selector, **_BY_SELECTOR[selector]}


def evaluate(rows, ref, typed, cell, unit, failure, selector="PVTNUM"):
    """The formula, one entry per stored ROCK row in its stored order, and the selection rule.

    ``failure(value, bound)`` is the dataset's own numeric check (the schema's p_ref > 0 and cr >= 0)."""
    records = []
    for row in rows:
        bad = {c: f for c, f in (("p_ref", failure(row["p_ref"], "positive")),
                                 ("cr", failure(row["cr"], "nonnegative"))) if f}
        entry = {"region": typed(row["region"]), "source_row": ref("rock", row),
                 "p_ref": cell(row["p_ref"]), "cr": cell(row["cr"]),
                 "units": {"p_ref": unit("p_ref"), "cr": unit("cr")}}
        if bad:
            entry.update(state="not_evaluated", reason="invalid_input",
                         invalid_cells=[{"column": c, "failure": f} for c, f in bad.items()])
        elif row["cr"] > 0:
            entry.update(state="applied", reason="cr_positive")
        else:
            entry.update(state="not_applied", reason="cr_not_positive")
        records.append(entry)
    return {"formula": copy.deepcopy(FORMULA), "records": records,
            "record_selection": record_selection(selector)}
