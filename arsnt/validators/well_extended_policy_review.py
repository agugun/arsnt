"""Review inventory of legacy Well issues and notebook findings (#770).

Separate from the eight read-only dataset checks (#764). No recalculation,
production policy, authentication, or acceptance. Ambiguous legacy keys and
absent notebook outcomes remain ambiguous/absent.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
import json

SCHEMA = "arsnt.well_extended_policy_review.v1"
SOURCE_SHA256 = {
    "arsnt/validators/well.py": "f0a7f1b24d925323d40a39dfeb240e4afbac592b1c691600acca6c8921257847",
    "arsnt/notebooks/well_qc_lib.py": "affe29ba746cbcabc409b119a0ce1a67b3c2fb4579f040757e2e062b32636d93",
}


@dataclass(frozen=True)
class Legacy:
    id: str
    key: str
    severity: str
    criterion: str


def _legacy(id, key, criterion, severity="error"):
    return Legacy(id, key, severity, criterion)


LEGACY = (
    _legacy("version_exists", "exists", "well version exists"),
    _legacy("wells_required", "required", "at least one stored well"),
    _legacy("group_parent", "group_tree", "group parent is FIELD or stored group"),
    _legacy("group_loop", "group_tree", "parent traversal does not revisit a group before FIELD or unknown"),
    _legacy("well_group", "group_tree", "well group is FIELD or stored group"),
    _legacy("tvd_md", "trajectory", "stored station TVD <= MD + 1e-6; first violation per well"),
    _legacy("completion_date", "date", "completion event date parses with date.fromisoformat"),
    _legacy("completion_md_range", "perf_md", "when top MD and trajectory present, top >= first MD and bottom <= last MD"),
    _legacy("completion_no_trajectory", "perf_md", "MD completion without trajectory needs an I coordinate"),
    _legacy("completion_grid", "perf_ijk", "if I and linked grid present, 1<=I<=nx, 1<=J<=ny, k1>=1 and k2<=nz"),
    _legacy("event_date", "date", "event date parses with date.fromisoformat"),
    _legacy("event_start", "date", "parsed event date >= parsed study start when present"),
    _legacy("control_type", "control", "known OPEN well with control: producer ORAT/WRAT/GRAT/LRAT/RESV/BHP/THP; "
            "injector RATE/RESV/BHP/THP"),
    _legacy("required_target", "control_value", "valid prediction control ORAT/WRAT/GRAT/LRAT/BHP/THP/RATE "
            "has its corresponding non-None oil/water/gas/liquid rate/BHP/THP/injection rate"),
    _legacy("thp_vfp", "vfp", "valid THP control references VFP table of matching INJ/PROD kind"),
    _legacy("prediction_bhp", "bhp_limit", "valid producer prediction control has non-None BHP limit"),
    _legacy("injection_rate", "control_value", "valid injector RATE prediction has non-None inj_rate; "
            "can also emit required_target"),
    _legacy("history_rates", "history_rates", "valid producer HISTORY control has at least one non-None oil/water/gas rate"),
    _legacy("completion_required", "completions", "each stored well with an OPEN event, or in an imported version, "
            "has at least one completion"),
    _legacy("event_required", "events", "stored well without any control events warns", "warning"),
    _legacy("group_control_ref", "group_controls", "group controls reference FIELD or stored group"),
)


@dataclass(frozen=True)
class Notebook:
    id: str
    area: str
    label: str
    statuses: tuple[str, ...]
    criterion: str
    kind: str = "predicate"


def _nb(id, area, label, statuses, criterion, kind="predicate"):
    return Notebook(id, area, label, tuple(statuses.split()), criterion, kind)


NOTEBOOK = (
    _nb("wells_missing", "wells", "Wells", "fail", "no stored wells", "availability"),
    _nb("head_offset", "wells", "Well heads agree with the surveys", "pass warn",
        "first station XY distance from stored head >50 m warns; only wells with both"),
    _nb("grid_extent", "wells", "Wells inside the geo grid", "pass fail",
        "last station or stored head in half-open areal grid bounds; skips missing x, requires areal grid"),
    _nb("injector_phase", "wells", "Injectors inject water or gas", "fail",
        "violation only for injector preferred phase not WATER/GAS"),
    _nb("geo_files", "wells", "Geo arrays are the registered files", "fail",
        "violation only if referenced geo arrays reported changed"),
    _nb("trajectory_present", "trajectories", "Every well has a trajectory", "pass fail",
        "stored wells without survey fail except wells with only cell-based completions"),
    _nb("station_spacing", "trajectories", "Station spacing fits the measured depth", "pass fail",
        "3D station chord > MD step*1.001+0.01 fails; sorted by MD"),
    _nb("dogleg", "trajectories", "Dogleg severity within 10 deg/30 m", "pass warn",
        "maximum computed dogleg >10 degrees/30 m warns; no outcome without stations"),
    _nb("completions_missing", "completions", "Completions", "fail", "no completions", "availability"),
    _nb("open_perforations", "completions", "Perforations open before the well flows", "pass fail",
        "each well with OPEN event has first OPEN completion on or before its first OPEN event"),
    _nb("overlap", "completions", "Perforation records don't overlap", "warn",
        "warn only when successive sorted MD intervals overlap for same well/date"),
    _nb("placement_missing", "completions", "Perforations placed in the grid", "n/a",
        "no geo version or empty placement from missing layer depths/areal layout", "availability"),
    _nb("perforated_length", "completions", "Perforations inside the grid's layers", "pass warn fail",
        "outside MD length fraction (i=0 or k=0) >=0.999 for any well fails; else >0.01 warns"),
    _nb("perforated_perm", "completions", "Perforated cells have PERMX above 1 mD", "pass warn",
        "perforated cells with k>0 and PERMX<1 mD warn; source label says above, equality does not warn"),
    _nb("contacts_missing", "completions", "Producers against the contacts", "n/a",
        "no contacts available from linked res model", "availability"),
    _nb("below_owc", "completions", "Producers not perforated below the OWC", "pass warn",
        "placed producer segment with k>0 and TVD base>OWC warns; contact required"),
    _nb("above_goc", "completions", "Producers not perforated above the GOC", "pass warn",
        "placed producer segment with k>0 and TVD top<GOC warns; contact required"),
    _nb("history_missing", "history", "History", "n/a", "no HISTORY records", "availability"),
    _nb("measured_volume", "history", "Volumes the deck applies match the measured volumes", "pass warn fail",
        "largest absolute relative cumulative model vs measured difference <=2% pass, <=10% warn, else fail; "
        "only positive measured sums with mapped columns; omitted without measured/model volumes"),
    _nb("history_months", "history", "No missing months inside each well's history", "pass warn",
        "warn if distinct monthly dates fewer than inclusive first-to-last month range"),
    _nb("rate_spike", "history", "No monthly rate above 5x the well's median", "pass warn",
        "OPEN history oil/water/gas/injection rate positive samples: >=6 samples and max>5*median warns"),
    _nb("producer_rates", "history", "Producers' history has rates", "pass fail",
        "OPEN producers: at least one computed water-cut sample (positive oil+water liquid) passes"),
    _nb("history_bhp", "history", "History has bottom-hole pressures", "pass warn",
        "warn for OPEN history wells with no non-null BHP; not per-month completeness"),
    _nb("controls_missing", "controls", "Controls", "warn", "no events; wells never open", "availability"),
    _nb("start_date", "controls", "Events on or after the start date", "pass fail",
        "event_date < stored start_date fails when start present (source comparison, not date parser)"),
    _nb("history_prediction_overlap", "controls", "Prediction starts after the history", "pass warn",
        "first prediction date <= last history date for same well warns; both histories needed"),
    _nb("prediction_jump", "controls", "Prediction targets within 2x the last history rates", "pass warn",
        "first prediction target >2*median of last 3 OPEN history rates warns when positive reference and mapped "
        "control (injector inj_rate, producer ORAT/WRAT/GRAT)"),
    _nb("well_opens", "controls", "Every well opens at some time", "pass warn",
        "warn for stored wells without any OPEN event"),
)

EXECUTION_AREAS = ("well", "trajectory", "completion", "history", "control")


def review_catalog() -> dict:
    return {
        "schema": SCHEMA, "source_sha256": dict(SOURCE_SHA256),
        "legacy_branches": [{**asdict(r), "review_id": f"well.legacy.{r.id}",
                             "policy_classification": "pending_engineering_review"} for r in LEGACY],
        "notebook_findings": [{**asdict(r), "review_id": f"well.notebook.{r.id}",
                               "policy_classification": "pending_engineering_review" if r.kind == "predicate"
                               else "not_a_policy_predicate"} for r in NOTEBOOK],
        "engineering_eligibility": "not_evaluated", "expected_scope_completeness": "not_evaluated",
    }


def review_observations(*, legacy_issues: list[dict] | None = None,
                        notebook_findings: list[dict] | None = None) -> dict:
    """Map observed source records only; no inferred applicability or pass."""
    report = review_catalog()
    if legacy_issues is not None and not isinstance(legacy_issues, list):
        raise ValueError("legacy well issues must be list or None")
    if notebook_findings is not None and not isinstance(notebook_findings, list):
        raise ValueError("well notebook findings must be list or None")
    legacy = []
    for row in legacy_issues or []:
        if not isinstance(row, dict) or any(not isinstance(row.get(k), str)
                                           for k in ("rule", "severity", "message")):
            raise ValueError("malformed legacy well issue")
        candidates = [f"well.legacy.{r.id}" for r in LEGACY
                      if (r.key, r.severity) == (row["rule"], row["severity"])]
        if not candidates:
            raise ValueError("unmapped legacy well issue")
        legacy.append({"observation": deepcopy(row), "candidate_review_ids": candidates,
                       "mapping": "unique_source_branch" if len(candidates) == 1 else "ambiguous_source_branches"})
    report["legacy_observations"] = {"source_status": "not_supplied" if legacy_issues is None else "supplied",
                                     "observations": legacy, "absence_means_pass": False}
    groups = {r.id: [] for r in NOTEBOOK}
    by_label = {(r.area, r.label): r for r in NOTEBOOK}
    execution = []
    for row in notebook_findings or []:
        if not isinstance(row, dict) or any(not isinstance(row.get(k), str)
                                           for k in ("area", "check", "status", "detail")):
            raise ValueError("malformed well notebook finding")
        if row["check"] == "check could run":
            if row["status"] != "warn" or row["area"] not in EXECUTION_AREAS:
                raise ValueError("unknown well notebook execution diagnostic")
            execution.append(deepcopy(row))
            continue
        rule = by_label.get((row["area"], row["check"]))
        if rule is None or row["status"] not in rule.statuses:
            raise ValueError("unmapped well notebook finding/status")
        groups[rule.id].append(deepcopy(row))
    for row in report["notebook_findings"]:
        row["observations"] = groups[row["id"]]
        row["coverage"] = "observations_present" if row["observations"] else "no_observations"
    report["notebook_source"] = {
        "source_status": "not_supplied" if notebook_findings is None else "supplied",
        "execution_diagnostics": execution,
        "entries_without_observations": [r["review_id"] for r in report["notebook_findings"] if not r["observations"]],
    }
    json.dumps(report, allow_nan=False)
    return report
