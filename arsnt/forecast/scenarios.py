"""Forecast scenarios (#149): what-ifs on a study's base deck, run to a later end date and compared.

The base deck is the deck of the study's confirmed history match (its proposal's confirmation run), or, with no
match, the deck of the study's run. A scenario keeps the base's fluid, geo and res versions; it changes the wells
only, and only after the history:

    create   a scenario folder holds the wells it adds (wells, surveys, perforations: by measured depth or by cells
             i, j, k1, k2) and new controls for the base's wells (from their first date, they replace the base's
             prediction controls of that well). The base well version's tables and these make a new well version
             (model <base well model>_<scenario>), built by the well modeler's pipeline and reviewed like any well
             version. With no folder, the scenario runs the base wells to its end date (a base case).
             The forecast-period check refuses a version that differs from the base up to the history's last month
             (wells, trajectories, completions, events, group controls) and names the difference.
    build    once its well version is approved: the base deck's spec with that well version and the end date. The
             initial state accepted on a deck with the same fluid, geo and res carries over, when the fluids in
             place are the same (deck.init_review.carry_over). A base deck whose schedule is its source deck's,
             verbatim: the scenario's schedule follows it, from the base deck's end (then the forecast period).
    run      the scenario's deck in OPM Flow from the start (not a restart), its results stored.
    compare  a report notebook: field rates and cumulatives, recovery factor, well rates and an end-date table per
             scenario, with the base run; a file, not an approval. The study's optional forecast task completes
             once a scenario has run and been compared.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from ..core import models, studies
from ..core.errors import INVALID_INPUT, NOT_FOUND, ToolError
from ..deck.render import READ_VECTORS

WELL_TABLES = ("well_groups", "wells", "well_trajectory", "well_completions", "well_events", "well_econ_limits",
               "group_controls")
FIELD_VECTORS = READ_VECTORS                 # every deck asks for them (#362)
WELL_VECTORS = ["WOPR", "WWPR", "WGPR", "WWIR", "WGIR", "WBHP"]
NAME = re.compile(r"[A-Za-z0-9_\-]+")


def _iso(d: str, what: str) -> str:
    try:
        return date.fromisoformat(str(d)).isoformat()
    except ValueError as e:
        raise ToolError(INVALID_INPUT, f"{what} must be a date, YYYY-MM-DD (got {d!r})") from e


def _json(v):
    return json.loads(v) if isinstance(v, str) else (v or {})


# ---------------------------------------------------------------- the base
def base_of(con, study: str) -> dict:
    """The deck scenarios start from: the confirmed match's, else the study's run's."""
    st = studies.status(con, study)
    tasks = {t["task"]: t for t in st["tasks"]}
    r = con.execute("SELECT p.id, p.confirm_run_id FROM hm_proposals p JOIN hm_studies h ON h.id = p.hm_id "
                    "WHERE h.study = ? AND p.status = 'confirmed' AND p.confirm_run_id IS NOT NULL "
                    "ORDER BY p.id DESC LIMIT 1", (study,)).fetchone()
    if r:
        run_id, source = r["confirm_run_id"], f"the confirmed history match (proposal {r['id']})"
    else:
        m = tasks.get("match")
        if m and m["status"] in ("in_progress", "blocked"):
            raise ToolError(INVALID_INPUT, f"study {study}'s history match is {m['status'].replace('_', ' ')} and has "
                                           "no confirmed proposal: a forecast starts from the matched model, so "
                                           "confirm the match first")
        run_id = ((tasks.get("run") or {}).get("result") or {}).get("run_id")
        source = "the study's run"
        if not run_id:
            raise ToolError(INVALID_INPUT, f"study {study} has no finished run yet: a forecast starts from its "
                                           f"run's deck (arsnt study run {study})")
    run = con.execute("SELECT id, deck_id FROM runs WHERE id = ?", (run_id,)).fetchone()
    if not run:
        raise ToolError(NOT_FOUND, f"run {run_id} ({source}) is not in the database")
    return {"deck_id": run["deck_id"], "run_id": run["id"], "source": source}


def _deck(con, deck_id: int) -> dict:
    d = con.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if not d:
        raise ToolError(NOT_FOUND, f"deck {deck_id} not found")
    d = dict(d)
    d["spec"] = _json(d.pop("spec_json"))
    return d


def history_end(tables: dict) -> str | None:
    """The last month of history (the latest HISTORY event), or None: no history, the whole period is forecast."""
    dates = [e["event_date"] for e in tables.get("well_events") or [] if e["mode"] == "HISTORY"]
    return max(dates) if dates else None


# ---------------------------------------------------------------- a scenario's folder
def read_folder(folder) -> dict:
    """The scenario folder's tables by role (wells, surveys, perforations, controls), in the modelers' columns."""
    import pandas as pd
    from ..data.load import _role, _tables, canonical, well_name
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise ToolError(NOT_FOUND, f"no folder {folder}")
    found, unknown = {}, []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() not in (".csv", ".xlsx", ".xlsm", ".xls"):
            continue
        for label, raw in _tables(p):
            df = canonical(raw)
            cols = set(df.columns)
            role = "perforations" if {"well_name", "date", "k1", "k2"} <= cols else _role(df)
            if role not in ("wells", "surveys", "perforations", "controls"):
                unknown.append(label + (f" (read as {role})" if role else ""))
                continue
            df["well_name"] = df["well_name"].astype(str).str.strip().map(well_name)
            found.setdefault(role, []).append(df)
    if unknown:
        raise ToolError(INVALID_INPUT, "a scenario folder holds the wells it adds (wells, surveys, perforations) "
                                       "and controls; not one of those: " + ", ".join(unknown))
    if not found:
        raise ToolError(INVALID_INPUT, f"{folder} has no wells, surveys, perforations or controls table")
    return {k: pd.concat(v, ignore_index=True) for k, v in found.items()}


def compose(base: dict, tables: dict) -> dict:
    """The base well version's tables with the scenario's: new wells, and new controls for base wells (replacing
    that well's prediction controls from their first date). Returns read_inputs-shaped data, with 'changes'."""
    from ..well.ingest import control_events, read_inputs
    bt = base["tables"]
    dn = _json(base["header"].get("spec_json")).get("deck_names") or {}
    for df in tables.values():                          # the study's long well names, as the deck knows them
        df["well_name"] = df["well_name"].map(lambda n: dn.get(n, n))
    base_wells = {w["well_name"]: w for w in bt["wells"]}
    wt = tables.get("wells")
    new_names = set(wt["well_name"]) if wt is not None else set()
    again = sorted(new_names & set(base_wells))
    if again:
        raise ToolError(INVALID_INPUT, f"{', '.join(again)} already in the base well model: a scenario adds wells, "
                                       "and changes the base's wells through their controls only")
    for role in ("surveys", "perforations"):
        stray = sorted(set(tables[role]["well_name"]) - new_names) if role in tables else []
        if stray:
            raise ToolError(INVALID_INPUT, f"{role} for wells the scenario doesn't add ({', '.join(stray[:8])}): its "
                                           f"surveys and perforations are for its new wells")
    ctl = tables.get("controls")
    unknown = sorted(set(ctl["well_name"]) - new_names - set(base_wells)) if ctl is not None else []
    if unknown:
        raise ToolError(INVALID_INPUT, f"controls for wells in neither the base well model nor the scenario's wells "
                                       f"table: {', '.join(unknown[:8])}")
    out = {t: [{k: v for k, v in r.items() if k not in ("id", "version_id")} for r in bt.get(t) or []]
           for t in WELL_TABLES}
    changes, gaps, new_dn = [], [], {}
    if ctl is not None and (~ctl["well_name"].isin(new_names)).any():
        evs = control_events(ctl[~ctl["well_name"].isin(new_names)], base_wells)
        first: dict[str, str] = {}
        for e in evs:
            first[e["well_name"]] = min(first.get(e["well_name"], e["event_date"]), e["event_date"])
        out["well_events"] = [e for e in out["well_events"] if not (
            e["mode"] == "PREDICTION" and e["well_name"] in first and e["event_date"] >= first[e["well_name"]])] + evs
        changes.append("new controls for " + ", ".join(f"{w} from {d}" for w, d in sorted(first.items())))
    if new_names:
        wt = _with_group(wt, bt)
        files = {"wells": wt, **{r: tables[r] for r in ("surveys", "perforations") if r in tables}}
        if ctl is not None and ctl["well_name"].isin(new_names).any():
            files["controls"] = ctl[ctl["well_name"].isin(new_names)]
        try:
            new = read_inputs(files)
        except (ValueError, KeyError) as e:
            raise ToolError(INVALID_INPUT, f"the scenario's new wells: {e}") from e
        req = [g for g in new["gaps"] if g["severity"] == "required"]
        if req:
            raise ToolError(INVALID_INPUT, "the scenario's new wells: " + "; ".join(g["message"] for g in req), req)
        for t in ("wells", "well_trajectory", "well_completions", "well_events"):
            out[t] += new[t]
        have = {g["group_name"] for g in out["well_groups"]}
        out["well_groups"] += [g for g in new["well_groups"] if g["group_name"] not in have]
        gaps, new_dn = new["gaps"], new.get("deck_names") or {}
        changes.append("new wells " + ", ".join(sorted(w["well_name"] for w in new["wells"])))
    return {**out, "gaps": gaps, "deck_names": {**dn, **new_dn}, "history_input": None, "changes": changes}


def _with_group(wt, bt: dict):
    """The scenario's wells table, a group given to each new well that names none (#363). Wells sit under FIELD only
    while it has no groups: once the base's group tree has groups, OPM refuses a well under FIELD. Then a new well
    joins the group the base's wells are in, when they share one, and otherwise its group must be named."""
    if not [g for g in bt.get("well_groups") or [] if g["parent_group"] == "FIELD"]:
        return wt
    wt = wt.copy()
    if "group" not in wt.columns:
        wt["group"] = None
    named = wt["group"].astype(str).str.strip().str.upper()
    field = sorted(wt.loc[named == "FIELD", "well_name"].astype(str))
    if field:
        raise ToolError(INVALID_INPUT, f"{', '.join(field)}: OPM Flow takes no well directly under FIELD once it has "
                                       f"groups, as the base's group tree does: name one of its groups")
    none = wt["group"].isna() | (named == "")
    if not none.any():
        return wt
    held = sorted({w["group_name"] for w in bt["wells"]} - {"FIELD"})
    if len(held) != 1:
        names = ", ".join(sorted(wt.loc[none, "well_name"].astype(str)))
        raise ToolError(INVALID_INPUT, f"{names}: name the group each new well joins (the wells table's Group "
                                       f"column): the base's wells are in {', '.join(held)}, and OPM Flow takes no "
                                       f"well directly under FIELD once it has groups")
    wt.loc[none, "group"] = held[0]
    return wt


def _key(r: dict) -> tuple:
    return tuple(sorted((k, v) for k, v in r.items() if k not in ("id", "version_id")))


def forecast_diff(base: dict, new: dict, hist_end: str | None) -> list[str]:
    """How the new well tables differ from the base's where a scenario mustn't change them: the base's wells, their
    trajectories and economic limits, the group tree, and every completion, event and group control up to the
    history's last month (the history itself throughout). Empty: the scenario changes the forecast period only."""
    probs = []
    bw, nw = {w["well_name"]: w for w in base["wells"]}, {w["well_name"]: w for w in new["wells"]}
    gone = sorted(set(bw) - set(nw))
    if gone:
        probs.append(f"removes base well(s) {', '.join(gone[:8])}")
    changed = sorted(n for n in bw if n in nw and _key(bw[n]) != _key(nw[n]))
    if changed:
        probs.append(f"changes the definition of base well(s) {', '.join(changed[:8])}")
    for t, what in (("well_trajectory", "trajectory"), ("well_econ_limits", "economic limits")):
        a = Counter(_key(r) for r in base.get(t) or [] if r["well_name"] in bw)
        b = Counter(_key(r) for r in new.get(t) or [] if r["well_name"] in bw)
        wells = sorted({dict(k)["well_name"] for k in (a - b) + (b - a)})
        if wells:
            probs.append(f"changes the {what} of {', '.join(wells[:8])}")
    bg = {g["group_name"]: g["parent_group"] for g in base.get("well_groups") or []}
    ng = {g["group_name"]: g["parent_group"] for g in new.get("well_groups") or []}
    moved = sorted(g for g, p in bg.items() if ng.get(g) != p)
    if moved:
        probs.append(f"changes the group tree at {', '.join(moved[:8])}")

    def early(r):
        return hist_end is not None and (r["event_date"] <= hist_end or r.get("mode") == "HISTORY")
    for t, what in (("well_completions", "completions"), ("well_events", "controls or history"),
                    ("group_controls", "group controls")):
        a = Counter(_key(r) for r in base.get(t) or [] if early(r))
        b = Counter(_key(r) for r in new.get(t) or [] if early(r))
        diff = sorted({(dict(k).get("well_name") or dict(k).get("group_name"), dict(k)["event_date"])
                       for k in (a - b) + (b - a)})
        if diff:
            probs.append(f"changes the {what} up to the history's end ({hist_end}): "
                         + ", ".join(f"{w} {d}" for w, d in diff[:8]) + (f" and {len(diff) - 8} more"
                                                                         if len(diff) > 8 else ""))
    return probs


# ---------------------------------------------------------------- scenarios
def _scenario(con, study: str, name: str) -> dict:
    sid = studies._study(con, study)["id"]
    r = con.execute("SELECT * FROM scenarios WHERE study_id = ? AND name = ?", (sid, name)).fetchone()
    if not r:
        raise ToolError(NOT_FOUND, f"study {study} has no scenario {name} (arsnt scenario list {study})")
    return dict(r)


def _set(con, sc_id: int, **fields):
    sets = ", ".join(f"{k} = ?" for k in fields)
    con.execute(f"UPDATE scenarios SET {sets}, updated_at = datetime('now') WHERE id = ?", (*fields.values(), sc_id))


def _well_label(con, vid: int) -> dict:
    r = con.execute("SELECT m.name, v.version, v.status FROM well_model_versions v JOIN well_models m "
                    "ON m.id = v.well_model_id WHERE v.id = ?", (vid,)).fetchone()
    return {"version_id": vid, "model": f"{r['name']} v{r['version']}", "status": r["status"]}


def create(cfg, con, study: str, name: str, *, end_date: str, data=None, description: str | None = None,
           actor: str | None = None) -> dict:
    """A scenario of the study: its well version (from the folder `data`, or the base's) and its end date. Builds
    its deck when the well version is approved already."""
    from ..servers.data_server import DataService
    if not NAME.fullmatch(name or ""):
        raise ToolError(INVALID_INPUT, "a scenario's name is letters, digits, _ or -")
    end_date = _iso(end_date, "the end date")
    s = studies._study(con, study)
    if con.execute("SELECT 1 FROM scenarios WHERE study_id = ? AND name = ?", (s["id"], name)).fetchone():
        raise ToolError(INVALID_INPUT, f"study {study} has a scenario {name} already: give this one another name")
    base = base_of(con, study)
    deck = _deck(con, base["deck_id"])
    base_end = deck["spec"].get("end_date")
    if base_end and end_date <= base_end:
        raise ToolError(INVALID_INPUT, f"the scenario ends {end_date}, not after the base deck's end ({base_end})")
    svc = DataService("well", cfg)
    bw = svc.get_model(kind="well", version_id=deck["well_version_id"])
    hist_end = history_end(bw["tables"])
    if deck["spec"].get("schedule_mode") == "verbatim":
        # the base deck's schedule is the source deck's, verbatim: the scenario's own follows it, from its end
        hist_end = max(x for x in (hist_end, base_end) if x)
    folder = None
    if data:
        folder = Path(data).expanduser().resolve()
        composed = compose(bw, read_folder(folder))
        diff = forecast_diff(bw["tables"], composed, hist_end)
        if diff:
            raise ToolError(INVALID_INPUT, f"scenario {name} changes the wells outside the forecast period"
                                           + (f" (after {hist_end})" if hist_end else "") + ": " + "; ".join(diff),
                            diff)
        if not composed["changes"]:
            raise ToolError(INVALID_INPUT, f"{folder} changes nothing in the base wells")
        from ..core.files import register_file
        from ..well.pipeline import build_well_model
        h = bw["header"]
        src = [register_file(con, str(p), "other_input", f"scenario {name} of study {study}")
               for p in sorted(folder.iterdir()) if p.suffix.lower() in (".csv", ".xlsx", ".xlsm", ".xls")]
        say_changes = "; ".join(composed.pop("changes"))
        composed["assumptions"] = [f"forecast scenario {name}: the base well version {h['model_name']} v{h['version']}"
                                   f" (deck {deck['name']}) with {say_changes}"]
        r = build_well_model(cfg, {}, f"{h['model_name']}_{name}", start_date=h.get("start_date"),
                             geo_version_id=h.get("geo_version_id"), unit_system=h.get("unit_system") or "METRIC",
                             description=f"study {study}, forecast scenario {name}", data=composed,
                             source_file_ids=src, data_source={"study": study, "scenario": name,
                                                              "base_well_version_id": h["id"], "folder": str(folder)},
                             header={"source_deck_file_id": h["source_deck_file_id"]}
                             if h.get("source_deck_file_id") else None,
                             origin="demo" if h.get("origin") == "demo" else None)   # a deck can't mix them
        if not r.get("ok"):
            return {**r, "spoken_summary": f"Scenario {name}'s well version was not made: " + r["spoken_summary"]}
        well_vid = r["version_id"]
    else:
        say_changes = "the base wells as they are"
        well_vid = deck["well_version_id"]
    cur = con.execute("INSERT INTO scenarios(study_id, name, description, base_deck_id, base_run_id, well_version_id, "
                      "data_folder, end_date, created_by) VALUES (?,?,?,?,?,?,?,?,?)",
                      (s["id"], name, description, deck["id"], base["run_id"], well_vid,
                       str(folder) if folder else None, end_date, actor))
    studies._event(con, s["id"], "forecast", "scenario", {"scenario": name, "well_version_id": well_vid,
                                                          "end_date": end_date, "base_deck_id": deck["id"]}, actor)
    w = _well_label(con, well_vid)
    say = (f"Scenario {name} of study {study}: base deck {deck['name']} ({base['source']}), {say_changes}, to "
           f"{end_date}.")
    out = {"ok": True, "scenario_id": cur.lastrowid, "base": {**base, "deck": deck["name"]}, "history_end": hist_end,
           "well": w}
    if w["status"] == "approved":
        b = build(cfg, con, study, name)
        return {**out, **{k: v for k, v in b.items() if k != "spoken_summary"},
                "spoken_summary": say + " " + b["spoken_summary"]}
    return {**out, "status": "draft",
            "spoken_summary": say + f" Its well version {w['model']} waits for review: approve it (arsnt review "
                                    f"approve well {well_vid}), then arsnt scenario run {study} {name}."}


def _report_dates(spec: dict, end: str) -> list[str] | None:
    """A deck with fixed report dates (from a source deck) gets more, at its report frequency, to the new end."""
    if not spec.get("report_dates"):
        return None
    from ..deck.render import report_dates
    last = date.fromisoformat(spec["report_dates"][-1])
    more = [d.isoformat() for d in report_dates(last, date.fromisoformat(end), spec.get("report") or "yearly")]
    return spec["report_dates"] + [d for d in more if d > last.isoformat()]


def build(cfg, con, study: str, name: str) -> dict:
    """The scenario's deck: the base deck's spec with its well version and end date."""
    from ..deck.build import build_deck
    from ..deck.init_review import what_next
    sc = _scenario(con, study, name)
    w = _well_label(con, sc["well_version_id"])
    if w["status"] != "approved":
        raise ToolError(INVALID_INPUT, f"scenario {name}'s well version {w['model']} is {w['status']}: approve it "
                                       f"first (arsnt review approve well {sc['well_version_id']})")
    base = _deck(con, sc["base_deck_id"])
    spec = {k: v for k, v in base["spec"].items() if k != "years"}
    spec.update(name=f"{base['name']}_{name}", requirement=f"forecast scenario {name} of study {study}", study=study,
                well=sc["well_version_id"], end_date=sc["end_date"], fluid=base["fluid_version_id"],
                geo=base["geo_version_id"], res=base["res_version_id"])
    bt = models.get_model(con, "well", base["well_version_id"])["tables"]
    st = models.get_model(con, "well", sc["well_version_id"])["tables"]
    new_wells = sorted({w["well_name"] for w in st["wells"]} - {w["well_name"] for w in bt["wells"]})
    if new_wells:        # a kept SUMMARY naming its wells names these too (#363)
        spec["new_wells"] = new_wells
    if spec.get("schedule_mode") == "verbatim":     # after the source's schedule: the scenario's (deck.render)
        spec["forecast"] = {"after": base["spec"]["end_date"], "new_wells": new_wells,
                            "new_groups": sorted({g["group_name"] for g in st["well_groups"]}
                                                 - {g["group_name"] for g in bt["well_groups"]})}
    else:
        rd = _report_dates(spec, sc["end_date"])
        if rd:
            spec["report_dates"] = rd
    r = build_deck(spec, cfg, carry=True)      # carried over from the base deck before auto_approve (#269)
    say = r["spoken_summary"]
    status = "failed" if not r["ok"] else ("ready" if what_next(cfg, con, r["deck_id"]) is None else "draft")
    _set(con, sc["id"], deck_id=r["deck_id"], status=status, note=None if r["ok"] else "deck failed its OPM check")
    return {**r, "status": status, "spoken_summary": say}


def start(cfg, con, run_simulation, study: str, name: str) -> dict:
    """Build the scenario's deck if it has none (or it failed), and start it in OPM Flow from the start, with the run
    agent's run_simulation (SimService's). Its status follows the run (refresh)."""
    sc = _scenario(con, study, name)
    if not sc["deck_id"] or (sc["status"] == "failed" and not sc["run_id"]):
        b = build(cfg, con, study, name)
        if not b["ok"]:
            return {"ok": False, "spoken_summary": b["spoken_summary"]}
        sc = _scenario(con, study, name)
    try:
        r = run_simulation(deck_id=int(sc["deck_id"]), note=f"study {study}, scenario {name}")
    except ToolError as e:
        r = e.to_dict()
    if not r.get("ok") or "run_id" not in r:      # the gate's code kept (#345)
        return {"ok": False, "spoken_summary": r.get("message", "the run didn't start"),
                **({"code": r["code"]} if r.get("code") else {})}
    _set(con, sc["id"], run_id=r["run_id"], status="ready", note=None)     # it passed the gate (#347 review)
    studies._event(con, studies._study(con, study)["id"], "forecast", "scenario run",
                   {"scenario": name, "run_id": r["run_id"], "deck_id": sc["deck_id"]}, None)
    return {"ok": True, "run_id": r["run_id"], "deck_id": sc["deck_id"],
            "spoken_summary": f"Started scenario {name}: run {r['run_id']} of deck {sc['deck_id']}, from the start."}


def refresh(cfg, con, sc: dict) -> dict:
    """A scenario's status from its deck and run: draft -> ready while the run gate lets its deck run (its initial
    state accepted, and still the deck's: #347), back to draft when it no longer does; run once its run's results are
    stored, failed if the run failed."""
    from ..deck.init_review import what_next
    new = sc["status"]
    if sc["run_id"]:
        r = con.execute("SELECT status FROM runs WHERE id = ?", (sc["run_id"],)).fetchone()
        new = {"stored": "run", "failed": "failed"}.get(r["status"] if r else "failed", new)
    elif sc["status"] in ("draft", "ready") and sc["deck_id"]:
        waits = what_next(cfg, con, sc["deck_id"])       # once per refresh: it reads the deck's files
        new = "ready" if waits is None else "draft"
        sc = {**sc, "waits": waits}
    if new != sc["status"]:
        _set(con, sc["id"], status=new, note="run failed" if new == "failed" else None)
        sc = {**sc, "status": new, "note": "run failed" if new == "failed" else None}
    return sc


def run(cfg, con, study: str, name: str, *, timeout_s: int = 3600, on_start=None) -> dict:
    """From a terminal: start the scenario (start), wait for its run and store its results."""
    from ..servers.sim_server import SimService
    from ..servers.sim_server import wrap as swrap
    sim = SimService(cfg)
    r = start(cfg, con, swrap(sim, "run_simulation"), study, name)
    if not r["ok"]:
        return r
    if on_start:
        on_start(r["run_id"], r["deck_id"])
    w = swrap(sim, "wait")(run_id=r["run_id"], timeout_s=int(timeout_s))
    sc = refresh(cfg, con, _scenario(con, study, name))
    if sc["status"] == "run":
        return {**r, "spoken_summary": f"Scenario {name} ran (run {r['run_id']}) and its results are stored. "
                                       + (w.get("spoken_summary") or "")}
    if sc["status"] == "failed":
        return {**r, "ok": False, "spoken_summary": f"Scenario {name}'s run {r['run_id']} failed: "
                                                    f"{w.get('spoken_summary') or w.get('message')}"}
    return {**r, "ok": False, "spoken_summary": f"Scenario {name}'s run {r['run_id']} isn't finished and stored: "
                                                f"arsnt runs watch {r['run_id']}, then arsnt runs store {r['run_id']}."}


def list_scenarios(cfg, con, study: str) -> dict:
    from ..deck.init_review import what_next
    sid = studies._study(con, study)["id"]
    rows = []
    for r in con.execute("SELECT * FROM scenarios WHERE study_id = ? ORDER BY id", (sid,)).fetchall():
        r = refresh(cfg, con, dict(r))
        w = _well_label(con, r["well_version_id"])
        nxt = {"draft": (f"approve well {r['well_version_id']}" if w["status"] != "approved" else
                         r.get("waits") or "run it"),
               "ready": "running: arsnt runs watch " + str(r["run_id"]) if r["run_id"] else "run it",
               "run": "compare it", "failed": r["note"] or "see its deck or run"}[r["status"]]
        rows.append({**r, "well": w["model"], "well_status": w["status"], "next": nxt})
    say = (f"Study {study} has {len(rows)} scenario(s): " + "; ".join(
        f"{r['name']} {r['status']}" + (f" (next: {r['next']})" if r["status"] == "draft" else "") for r in rows) + "."
           if rows else f"Study {study} has no scenarios yet.")
    return {"ok": True, "scenarios": rows, "spoken_summary": say}


# ---------------------------------------------------------------- comparison
def _series(con, run_id: int, vectors: list[str]) -> list[dict]:
    q = ",".join("?" * len(vectors))
    rows = con.execute(f"SELECT vector, time_days, value FROM results WHERE run_id = ? AND (vector IN ({q}) OR "
                       + " OR ".join("vector LIKE ?" for _ in WELL_VECTORS) + ") ORDER BY vector, time_days",
                       (run_id, *vectors, *(f"{w}:%" for w in WELL_VECTORS))).fetchall()
    return [dict(r) for r in rows]


def _versions(con, deck: dict) -> dict:
    out = {}
    for k in ("fluid", "geo", "res", "well"):
        r = con.execute(f"SELECT m.name, v.version FROM {k}_model_versions v JOIN {k}_models m "
                        f"ON m.id = v.{k}_model_id WHERE v.id = ?", (deck[f"{k}_version_id"],)).fetchone()
        out[k] = f"{r['name']} v{r['version']}" if r else str(deck[f"{k}_version_id"])
    return out


def _oil_in_place(cfg, con, deck_id: int, series: list[dict]) -> float | None:
    foip = [s["value"] for s in series if s["vector"] == "FOIP"]
    if foip:
        return foip[0]
    from ..deck.init_view import folder_of
    p = folder_of(cfg, con, deck_id) / "init_view.json"
    if p.is_file():
        return (json.loads(p.read_text()).get("in_place") or {}).get("FOIP")
    return None


def compare(cfg, con, study: str, names: list[str] | None = None, *, timeout: int = 600) -> dict:
    """The comparison report of the study's run scenarios (all, or those named), with the base run."""
    import csv
    from ..core.files import register_file
    from ..notebooks import runner
    s = studies._study(con, study)
    rows = [dict(r) for r in con.execute("SELECT * FROM scenarios WHERE study_id = ? ORDER BY id", (s["id"],))]
    if names:
        missing = sorted(set(names) - {r["name"] for r in rows})
        if missing:
            raise ToolError(NOT_FOUND, f"study {study} has no scenario {', '.join(missing)}")
        rows = [r for r in rows if r["name"] in names]
    rows = [refresh(cfg, con, r) for r in rows]        # only those compared: their deck's files are read (#347 review)
    not_run = [r for r in rows if r["status"] != "run"]
    if names and not_run:
        raise ToolError(INVALID_INPUT, "not run yet: " + "; ".join(
            r["name"] + (f" ({r['waits']})" if r.get("waits") else f" (arsnt scenario run {study} {r['name']})")
            for r in not_run))
    rows = [r for r in rows if r["status"] == "run"]
    if not rows:
        raise ToolError(INVALID_INPUT, f"study {study} has no scenario that has run yet: run one first "
                                       f"(arsnt scenario run {study} <name>)")
    folder = Path(s["folder"]) / "forecast" / f"compare_{datetime.now():%Y%m%d_%H%M%S}"
    folder.mkdir(parents=True, exist_ok=True)
    cases, table = [], []
    base_deck = _deck(con, rows[0]["base_deck_id"])
    entries = [{"name": "base run", "run_id": rows[0]["base_run_id"], "deck_id": base_deck["id"], "end_date":
                base_deck["spec"].get("end_date"), "description": "the base deck, as it ran"}] if rows[0]["base_run_id"] else []
    entries += [{"name": r["name"], "run_id": r["run_id"], "deck_id": r["deck_id"], "end_date": r["end_date"],
                 "description": r["description"]} for r in rows]
    with open(folder / "series.csv", "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["case", "vector", "time_days", "value"])
        for e in entries:
            d = _deck(con, e["deck_id"])
            ser = _series(con, e["run_id"], FIELD_VECTORS)
            for x in ser:
                wr.writerow([e["name"], x["vector"], x["time_days"], x["value"]])
            last = {}
            for x in ser:
                last[x["vector"]] = x["value"]
            oip = _oil_in_place(cfg, con, e["deck_id"], ser)
            rf = last.get("FOPT") / oip if oip and last.get("FOPT") is not None else None
            cases.append({**e, "deck": d["name"], "start_date": d["spec"].get("start_date"), "versions": _versions(con, d),
                          "oil_in_place": oip, "recovery_factor": rf, "last": {k: last.get(k) for k in FIELD_VECTORS}})
            table.append({"case": e["name"], "end": e["end_date"], "FOPT": last.get("FOPT"), "FWPT": last.get("FWPT"),
                          "FGPT": last.get("FGPT"), "FWIT": last.get("FWIT"), "recovery_factor": rf})
    (folder / "payload.json").write_text(json.dumps({
        "schema": 1, "study": study, "created_at": f"{datetime.now():%Y-%m-%d %H:%M}", "cases": cases,
        "base_deck": base_deck["name"]}, indent=2, default=str))
    out = runner.execute(runner.TEMPLATE_DIR / "forecast_compare.ipynb", folder / "forecast_compare.ipynb",
                         {"payload_path": "payload.json"}, cwd=folder, timeout=timeout)
    if out["ok"]:
        register_file(con, out["html"], "qc_report", f"forecast comparison, study {study}")
    studies._event(con, s["id"], "forecast", "compared", {"scenarios": [r["name"] for r in rows],
                                                          "report": out["html"], "ok": out["ok"]}, None)
    fmt = lambda v: "n/a" if v is None else f"{v:,.0f} sm3"  # noqa: E731
    say = "; ".join(f"{t['case']}: oil {fmt(t['FOPT'])}" + (f", recovery {t['recovery_factor']:.2%}"
                                                             if t["recovery_factor"] is not None else "")
                    for t in table)
    return {"ok": out["ok"], "report": out["html"], "notebook": out["notebook"], "folder": str(folder),
            "table": table, "error": out["error"],
            "spoken_summary": (f"Compared {len(rows)} scenario(s) to their end dates: {say}. Report: {out['html']}"
                               if out["ok"] else f"The comparison report failed: {out['error']}")}


def require_compared(con, study: str) -> dict:
    """The forecast task completes once a scenario has run and the run scenarios have been compared."""
    sid = studies._study(con, study)["id"]
    ran = [r[0] for r in con.execute("SELECT name FROM scenarios WHERE study_id = ? AND status = 'run'", (sid,))]
    if not ran:
        raise ToolError(INVALID_INPUT, f"no scenario of study {study} has run yet (arsnt scenario run)")
    ev = con.execute("SELECT detail FROM study_events WHERE study_id = ? AND task = 'forecast' AND event = 'compared' "
                     "ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
    d = json.loads(ev["detail"]) if ev else None
    if not d or not d.get("ok"):
        raise ToolError(INVALID_INPUT, f"the scenarios of study {study} haven't been compared yet "
                                       f"(arsnt scenario compare {study})")
    return {"scenarios": ran, "report": d["report"]}
