"""A study's readiness in engineering terms (#660, M0A): each component (Geological, Fluid, Rock, Well) and the
Reservoir case, as Not started, In progress, Ready for review, Accepted or Needs attention, with why and what to do.

Read only. Built from the states Core already keeps: the model versions' status, the review guard (`review
readiness`), fluid's automatic QC lifecycle, the latest deck and its initialization decision. It writes nothing,
changes no acceptance rule and adds no approval step. "Accepted" means only what is recorded today: engineering
acceptance under #439's versioned policy is not evaluated, and the result says so.
"""
from __future__ import annotations

import json

from .errors import ToolError

SCHEMA = "arsnt.study_readiness"
VERSION = 1
FIELDS = ("schema", "study", "statuses", "components", "reservoir", "engineering_acceptance", "spoken_summary")
STATUSES = ("not_started", "in_progress", "ready_for_review", "accepted", "needs_attention")
LABELS = {"not_started": "Not started", "in_progress": "In progress", "ready_for_review": "Ready for review",
          "accepted": "Accepted", "needs_attention": "Needs attention"}
COMPONENTS = (("geo", "Geological"), ("fluid", "Fluid"), ("res", "Rock"), ("well", "Well"))
AGENT = {"geo": "geo-modeler", "fluid": "fluid-modeler", "res": "res-modeler", "well": "well-modeler"}
NOT_EVALUATED = {"state": "not_evaluated", "reason": "versioned_policy_unavailable",
                 "message": "Accepted means the decision recorded today; engineering acceptance under the versioned "
                            "rule, evidence and dependency policy (#439) is not evaluated."}


def _status(status: str, reason: str, next_action: str | None, detail: dict) -> dict:
    return {"status": status, "label": LABELS[status], "reason": reason, "next_action": next_action,
            "detail": detail}


def _versions(con, kind: str, name: str | None) -> tuple[dict | None, dict | None]:
    """The model's latest version and its latest approved one (#660 D2)."""
    if not name:
        return None, None
    rows = [dict(r) for r in con.execute(
        f"SELECT v.id AS version_id, v.version, v.status, v.qc_ready_at, v.qc_report_file_id "
        f"FROM {kind}_model_versions v JOIN {kind}_models m ON m.id = v.{kind}_model_id "
        f"WHERE m.name = ? ORDER BY v.version DESC, v.id DESC", (name,))]
    if not rows:
        return None, None
    return rows[0], next((r for r in rows if r["status"] == "approved"), None)


def _fluid_capture(con, v: dict) -> str | None:
    """Fluid's automatic QC lifecycle for the exact submission (pending, failed, captured), or None if it never ran
    (#624). A lifecycle that can't be read is treated as failed to run, never as passed."""
    from ..fluid import capture_lifecycle
    try:
        return capture_lifecycle.latest(con, v["version_id"], v["qc_report_file_id"], v["qc_ready_at"])
    except ValueError:
        return "failed"


def _model_capture(con, kind: str, v: dict) -> str | None:
    """Geological, rock or well automatic QC for the exact submission (#669), as _fluid_capture reads fluid's."""
    from . import auto_qc
    try:
        return auto_qc.latest(con, kind, v["version_id"], v["qc_report_file_id"], v["qc_ready_at"])
    except ValueError:
        return "failed"


def _capture_status(con, kind, latest, label, detail) -> dict | None:
    """In progress while the submission's automatic QC is pending, needs attention when it failed; None when it was
    captured or never recorded (a submission from before #624 or #669): then the review guard decides."""
    capture = _fluid_capture(con, latest) if kind == "fluid" else _model_capture(con, kind, latest)
    detail["automatic_qc"] = capture
    vid = latest["version_id"]
    retry = (f"arsnt {kind} retry-auto-qc {vid} --report-id {latest['qc_report_file_id']} --submitted-at "
             f"'{latest['qc_ready_at']}' --json")
    if capture == "pending":
        return _status("in_progress", f"{label}'s automatic QC is pending",
                       f"check it (arsnt {kind} auto-qc-status {vid} --json); if it was interrupted, retry it: "
                       f"{retry}", detail)
    if capture == "failed":
        return _status("needs_attention", f"{label}'s automatic QC failed to run",
                       f"see why (arsnt {kind} auto-qc-status {vid} --json), then retry it: {retry}", detail)
    return None


def _baseline(c: dict, adopted: dict | None, what: str, key: str, label: str) -> dict:
    """Name the adopted case when it isn't the one this status is about (#680): the study keeps using it."""
    if not adopted or adopted.get(key) is None or adopted[key] == (c.get(what) or {}).get(key):
        return c
    return {**c, "reason": f"{c['reason']}; the study still uses {label}"}


def component(con, study: str, kind: str, name: str | None, adopted: dict | None = None) -> dict:
    """One component's status (#660 D3-D4), with the version the study has adopted (#680)."""
    out = _component(con, study, kind, name)
    out["adopted"] = adopted
    if not adopted:
        return out
    label = f"v{adopted.get('version')} (version {adopted['version_id']})"
    if out["status"] == "accepted" and (out["latest"] or {}).get("version_id") != adopted["version_id"]:
        vid = out["latest"]["version_id"]
        return {**out, "reason": f"{out['reason']}, not yet adopted: the study still uses {label}",
                "next_action": f"adopt it when you want the study to use it: arsnt study adopt {study} {kind} {vid}"}
    return _baseline(out, adopted, "latest", "version_id", label)


def _component(con, study: str, kind: str, name: str | None) -> dict:
    from .models import review_readiness
    latest, approved = _versions(con, kind, name)
    base = {"component": kind, "model": name, "latest": latest, "latest_approved": approved}
    agent = AGENT[kind]
    if latest is None:
        why = (f"no {kind} model is named in the study" if not name else f"{name} has no version yet")
        return {**base, **_status("not_started", why, f"build it: arsnt study build {kind} {study} --complete",
                                  {"model_status": None})}
    vid, label = latest["version_id"], f"{name} v{latest['version']}"
    detail = {"model_status": latest["status"]}
    if latest["status"] == "draft":
        return {**base, **_status("in_progress", f"{label} is a draft, not yet submitted for review",
                                  f"the {agent} finishes it and submits it for review", detail)}
    if latest["status"] == "approved":
        return {**base, **_status("accepted", f"{label} is approved", None, detail)}
    if latest["status"] == "rejected":
        return {**base, **_status("needs_attention", f"{label} was rejected",
                                  f"the {agent} builds a new version after the fix (arsnt review list shows the "
                                  "reviewer's comment)", detail)}
    # qc_ready: waiting for a decision, unless something blocks it
    captured = _capture_status(con, kind, latest, label, detail)     # #624 fluid, #669 geo, res and well
    if captured:
        return {**base, **captured}
    r = review_readiness(con, kind, vid)
    guard = r["legacy_review"]
    detail.update(review_guard=guard["reason"], open_change_comments=r["open_change_comments"])
    if guard["guard_passed"]:
        return {**base, **_status("ready_for_review", f"{label} is submitted with its QC report",
                                  f"review it (arsnt review open {kind} {vid} --no-open --port 0 --json), then "
                                  f"arsnt review approve {kind} {vid} or reject it with a comment", detail)}
    if guard["reason"] == "open_change_comments":   # maintainer's decision: the engineer has something to answer
        ids = ", ".join(f"#{i}" for i in r["open_change_comments"])
        return {**base, **_status("needs_attention", f"{label} has open change comments ({ids})",
                                  f"answer them (arsnt review thread <feedback_id> --reply <text>), or reject the "
                                  "version", detail)}
    return {**base, **_status("needs_attention", f"{label} can't be decided now: {guard['message']}",
                              f"the {agent} resubmits it, or rebuild it", detail)}


def _latest_deck(con, name: str | None) -> dict | None:
    if not name:
        return None
    r = con.execute("SELECT id, name, status FROM decks WHERE name = ? ORDER BY id DESC LIMIT 1", (name,)).fetchone()
    return dict(r) if r else None


def reservoir(cfg, con, study: str, deck_name: str | None, adopted: dict | None = None) -> dict:
    """The Reservoir case (#660), with the deck and run the study has adopted (#680)."""
    out = _reservoir(cfg, con, study, deck_name)
    deck, run = (adopted or {}).get("deck"), (adopted or {}).get("run")
    out["adopted"] = ({"deck_id": deck.get("deck_id"), "run_id": (run or {}).get("run_id"),
                       # a baseline when the deck or the run built on it waits for a replacement; no run yet isn't one
                       "current": bool(deck.get("current")) and (run is None or bool(run.get("current")))}
                      if deck else None)
    if deck:
        out = _baseline(out, {"id": deck.get("deck_id")}, "deck", "id",
                        f"deck {deck.get('deck_id')}" + (f" and run {run['run_id']}" if run else "")
                        + " until this one is adopted")
    old = _replaced(con, out["deck"], adopted) if out["status"] == "accepted" else []
    if old:
        out = {**out, "reason": f"deck {out['deck']['id']}'s initialization is accepted, but the study now uses "
                                f"{', '.join(old)}, which this deck isn't built on",
               "next_action": f"build the deck again once its models are ready: arsnt study build deck {study} "
                              "--complete"}
    return out


def _replaced(con, deck: dict, adopted: dict | None) -> list[str]:
    """The study's adopted versions that `deck` isn't built on (#821), named."""
    d = con.execute("SELECT fluid_version_id AS fluid, geo_version_id AS geo, res_version_id AS res, "
                    "well_version_id AS well FROM decks WHERE id = ?", (deck["id"],)).fetchone()
    return [f"{a['model']} v{a['version']}" for kind, _ in COMPONENTS
            if (a := (adopted or {}).get(kind)) and a.get("version_id") is not None and a["version_id"] != d[kind]]


def _reservoir(cfg, con, study: str, deck_name: str | None) -> dict:
    """The Reservoir case: the study's latest deck and its initialization (#660 D2-D3, maintainer's decision). A deck's
    component versions are always approved: the schema refuses a deck on any other (decks_require_consistent_models),
    and an approved version can't change."""
    from ..deck import init_review
    d = _latest_deck(con, deck_name)
    if d is None:
        return {"component": "reservoir", "deck": None, **_status(
            "not_started", "no deck is built yet" if deck_name else "no deck is named in the study",
            f"build it when the components are accepted: arsnt study build deck {study} --complete",
            {"deck_status": None})}
    deck = {"id": d["id"], "name": d["name"], "status": d["status"]}
    base = {"component": "reservoir", "deck": deck}
    detail = {"deck_status": d["status"], "initialization": None, "view_current": None}
    if d["status"] == "draft":
        return {**base, **_status("in_progress", f"deck {d['id']} is a draft, not yet validated",
                                  "the deck-builder validates it", detail)}
    if d["status"] == "failed":
        return {**base, **_status("needs_attention", f"deck {d['id']} failed validation",
                                  f"fix it and build it again: arsnt study build deck {study} --complete", detail)}
    try:
        r = init_review.latest(con, d["id"])
        detail["initialization"] = r["decision"] if r else "waiting"
        try:
            view, sha = init_review._view(cfg, con, d["id"])
        except ToolError:
            view = None
        if view is None:
            return {**base, **_status("in_progress", f"deck {d['id']}'s initialization view isn't made yet",
                                      f"make it: arsnt deck init {d['id']}", detail)}
        why = init_review.not_the_decks(cfg, con, d["id"], view, sha)
        detail["view_current"] = why is None
        if why:
            return {**base, **_status("needs_attention", f"deck {d['id']}'s initialization view isn't current: {why}",
                                      f"make it again: arsnt deck init {d['id']}", detail)}
        if r is None:
            return {**base, **_status("ready_for_review", f"deck {d['id']}'s initialization waits for a decision",
                                      f"look at it (arsnt results open --deck {d['id']} --init), then arsnt review "
                                      f"accept-init {d['id']} or reject it with a comment", detail)}
        if r["decision"] == "rejected":
            return {**base, **_status("needs_attention", f"deck {d['id']}'s initialization was rejected",
                                      "rebuild the deck after the fix", detail)}
        stale = init_review._stale(cfg, con, d["id"], r)
        if stale:
            return {**base, **_status("needs_attention", f"deck {d['id']}'s initialization was accepted, but since "
                                      f"then {stale}", f"look at it again and accept it again: arsnt review "
                                      f"accept-init {d['id']}", detail)}
        return {**base, **_status("accepted", f"deck {d['id']}'s initialization is accepted and current", None,
                                  detail)}
    except Exception as e:  # noqa: BLE001  a deck that can't be checked reads as needing attention, never accepted
        return {**base, **_status("needs_attention", f"deck {d['id']} can't be checked ({type(e).__name__}: {e})",
                                  None, detail)}


def study_readiness(cfg, con, study: str) -> dict:
    """The study's readiness, read only (#660)."""
    from .studies import _study
    s = _study(con, study)
    spec = s["spec"] or {}
    names = spec.get("models") or {}
    from .studies import adopted as adopted_case
    case = adopted_case(con, study)
    comps = [{**component(con, study, kind, names.get(kind), case.get(kind)), "name": label}
             for kind, label in COMPONENTS]
    res = {**reservoir(cfg, con, study, spec.get("deck"), case), "name": "Reservoir"}
    counts = {k: sum(c["status"] == k for c in [*comps, res]) for k in STATUSES}
    say = f"Study {study}: " + "; ".join(f"{c['name']} {c['label'].lower()}" for c in [*comps, res]) + "."
    return {"schema": {"name": SCHEMA, "version": VERSION}, "study": study,
            "statuses": [{"status": k, "label": LABELS[k], "count": counts[k]} for k in STATUSES],
            "components": comps, "reservoir": res, "engineering_acceptance": dict(NOT_EVALUATED),
            "spoken_summary": say}


def dumps(result: dict) -> str:
    return json.dumps(result, sort_keys=False, default=str)
