"""The initialisation gate: a deck runs in full only after a person has accepted its initial state.

Every validated deck gets an initialisation view (init_view.py): the dynamic model at time zero in OPM Flow, with
the fluids in place and the contact checks. Before the full simulation, a person looks at it and accepts it, or
rejects it with a comment to the modeler concerned. The decision is recorded in `init_reviews` (append-only), with
a copy of the view it was made on (init_view.json and its sha256).

    accept(...)    human, at an interactive terminal (arsnt review accept-init) or the reviewer server
    reject(...)    the same, with a comment, also filed as review feedback on the deck's fluid, geo, res or well model
    auto_accept    with [study] auto_approve: accepted as AUTO_REVIEWER, but only when every check passes (or is n/a)
    reference_accept  arsnt verify's own workspace only ([verify] workspace, #145): accepted as VERIFY_REVIEWER when
                   the fluids in place and pressure match the versioned reference within its tolerance
    carry_over     a forecast scenario's deck: accepted as on a deck with the same fluid, geo and res, when the fluids
                   in place are the same (#149)
    require(...)   the full run (run_simulation, arsnt run) and the study's deck task refuse a deck not accepted,
                   or accepted on what is no longer the deck's: its view made again with other results, its deck
                   file replaced or changed, its initial-state case files changed (#341). A new decision can then
                   be recorded on the view as it is now.

Import round trips (deck_import verify) are exempt: they compare a rebuilt deck with its source, not a forecast.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..core import review
from ..core.db import atomic
from ..core.errors import INVALID_INPUT, ToolError

AUTO_REVIEWER = "auto (approval disabled)"
VERIFY_REVIEWER = "arsnt verify (reference match)"
NOT_ACCEPTED = "INIT_NOT_ACCEPTED"
KINDS = ("fluid", "geo", "res", "well")
REMADE = "its initialisation view was made again, with other results"


def _view(cfg, con, deck_id: int) -> tuple[dict, str]:
    from .init_view import folder_of
    p = folder_of(cfg, con, deck_id) / "init_view.json"
    if not p.is_file():
        raise ToolError(INVALID_INPUT, f"deck {deck_id} has no initialisation view (it failed, or was never made): "
                                       f"make it with arsnt deck init {deck_id}, and fix the deck if Flow "
                                       "can't initialise it")
    raw = p.read_bytes()             # one read: the view shown and its sha256 are of the same bytes (#336)
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def latest(con, deck_id: int) -> dict | None:
    r = con.execute("SELECT * FROM init_reviews WHERE deck_id = ? ORDER BY id DESC LIMIT 1", (deck_id,)).fetchone()
    return dict(r) if r else None


def state(con, deck_id: int) -> str:
    """accepted, rejected or waiting (no decision yet)."""
    r = latest(con, deck_id)
    return r["decision"] if r else "waiting"


def pending(con) -> list[dict]:
    """Validated decks whose initial state has no decision yet, newest first."""
    rows = con.execute("SELECT d.id, d.name, d.created_at FROM decks d WHERE d.status = 'validated' AND NOT EXISTS "
                       "(SELECT 1 FROM init_reviews r WHERE r.deck_id = d.id) ORDER BY d.id DESC").fetchall()
    return [dict(r) for r in rows]


def not_the_decks(cfg, con, deck_id: int, view: dict, sha: str) -> str | None:
    """Why a view (as decided on: its content and sha256) is no longer the deck's, or None (#341): the view on disk
    is another, or what the view records it was made from (the deck's main file and its bytes, the initial-state
    case files) differs from the deck now. A view made before #341 records nothing it was made from: it is still the
    deck's while the view on disk has the same results (made again since, the view also records what it was made
    from, which the old one can't be compared with), as before #341."""
    from .init_view import case_files, folder_of, sha256_of
    try:
        folder = folder_of(cfg, con, deck_id)
    except ToolError as e:
        return e.message
    p = folder / "init_view.json"
    if not p.is_file():
        return "its initialisation view is gone"
    made = (view or {}).get("made_from")
    if sha256_of(p) != sha:
        if made is None and view is not None:            # accepted before #341: the results compared
            try:
                now = json.loads(p.read_bytes())
            except ValueError:
                return REMADE
            if isinstance(now, dict) and {k: v for k, v in now.items() if k != "made_from"} == view:
                return None
        return REMADE
    if made is None:
        return None
    d = con.execute("SELECT d.deck_file_id, f.path FROM decks d LEFT JOIN files f ON f.id = d.deck_file_id "
                    "WHERE d.id = ?", (deck_id,)).fetchone()
    if d["deck_file_id"] != made.get("deck_file_id"):
        return f"its deck file was replaced (file {made.get('deck_file_id')}, now file {d['deck_file_id']})"
    if sha256_of(Path(d["path"])) != made.get("deck_sha256"):
        return "its deck file changed"
    was, now = made.get("case") or {}, case_files(folder)
    off = sorted(k for k in set(was) | set(now) if was.get(k) != now.get(k))
    if off:
        return f"its initial-state files changed ({', '.join(off)})"
    return None


def _stale(cfg, con, deck_id: int, r: dict | None) -> str | None:
    """Why an acceptance r is no longer the deck's, or None (also for no decision, or a rejection)."""
    if not r or r["decision"] != "accepted":
        return None
    return not_the_decks(cfg, con, deck_id, json.loads(r["view_json"]), r["init_view_sha256"])


def decided(cfg, con, deck_id: int) -> dict | None:
    """The decision that stands, so no other can be recorded: the latest, unless it is an acceptance of what is no
    longer the deck's (#341). None: a decision can be recorded."""
    r = latest(con, deck_id)
    return None if r is None or _stale(cfg, con, deck_id, r) else r


def require(cfg, con, deck_id: int) -> None:
    s = state(con, deck_id)
    if s == "accepted":
        r = latest(con, deck_id)
        why = _stale(cfg, con, deck_id, r)
        if why is None:
            return
        again = "" if why == REMADE else f"make its initialisation view again (arsnt deck init {deck_id}), "
        raise ToolError(NOT_ACCEPTED, f"deck {deck_id}'s initial state was accepted by {r['reviewer']} at "
                                      f"{r['decided_at']}, but since then {why}: {again}look at it (arsnt results open "
                                      f"--deck {deck_id} --init) and accept it again with arsnt review accept-init "
                                      f"{deck_id}, or reject it with a comment")
    if s == "rejected":
        r = latest(con, deck_id)
        raise ToolError(NOT_ACCEPTED, f"the initial state of deck {deck_id} was rejected by {r['reviewer']} "
                                      f"({r['comment']}): rebuild the deck after the fix")
    raise ToolError(NOT_ACCEPTED, f"deck {deck_id}'s initial state hasn't been accepted yet: look at it "
                                  f"(arsnt results open --deck {deck_id} --init) and accept it with "
                                  f"arsnt review accept-init {deck_id}, or reject it with a comment")


def _record(cfg, con, deck_id, decision, reviewer, comment, view, sha):
    """Record a decision on the view read (view, sha), whoever decides (a person, auto_accept, carry_over,
    reference_accept). In one transaction (#336): no decision stands yet, and the view is still the deck's, the one on
    disk and of the deck's file as it is now (#341)."""
    with atomic(con):
        r = decided(cfg, con, deck_id)
        if r:
            raise ToolError(INVALID_INPUT, f"deck {deck_id}'s initial state was already {r['decision']} by "
                                           f"{r['reviewer']} at {r['decided_at']}; rebuild the deck to review it again")
        why = not_the_decks(cfg, con, deck_id, view, sha)
        if why:
            raise ToolError(INVALID_INPUT, f"deck {deck_id}: since you looked at it, {why}: look at it again"
                                           + ("" if why == REMADE else f" after making it again (arsnt deck init "
                                                                         f"{deck_id})")
                                           + ", then decide; nothing was recorded")
        con.execute("INSERT INTO init_reviews(deck_id, decision, reviewer, comment, init_view_sha256, view_json) "
                    "VALUES (?,?,?,?,?,?)", (deck_id, decision, reviewer, comment, sha, json.dumps(view)))
        return latest(con, deck_id)


def summary_lines(view: dict) -> list[str]:
    ip, u = view.get("in_place") or {}, view.get("units") or {}
    out = [f"oil in place {ip.get('FOIP', 0):,.0f} {u.get('FOIP', '')}, gas {ip.get('FGIP', 0):,.0f} "
           f"{u.get('FGIP', '')}, water {ip.get('FWIP', 0):,.0f} {u.get('FWIP', '')}, average pressure "
           f"{ip.get('FPR', 0):,.1f} {u.get('FPR', '')}"]
    if len(view.get("regions") or []) > 1:
        out.append(f"{len(view['regions'])} fluid-in-place regions")
    out += [f"[{c['status']}] {c['check']}" + (f": {c['detail']}" if c.get("detail") else "")
            for c in view.get("checks") or []]
    return out


def _shown(deck_id: int, sha: str, shown_sha256: str | None) -> None:
    """The view decided on must be the one the reviewer was shown (#336): its sha256, when the caller gives it."""
    if shown_sha256 and shown_sha256 != sha:
        raise ToolError(INVALID_INPUT, f"deck {deck_id}'s initialisation view changed since you looked at it: look "
                                       "at it again, then decide; nothing was recorded")


def accept(cfg, con, deck_id: int, reviewer: str, comment: str | None = None,
           view_sha256: str | None = None) -> dict:
    """view_sha256: the sha256 of the init_view.json the reviewer was shown; refused if the view changed since."""
    view, sha = _view(cfg, con, deck_id)
    _shown(deck_id, sha, view_sha256)
    r = _record(cfg, con, deck_id, "accepted", reviewer, comment, view, sha)
    return {"ok": True, "review": r, "spoken_summary": f"Initial state of deck {deck_id} accepted: it can run."}


def reject(cfg, con, deck_id: int, reviewer: str, comment: str, to: str = "res",
           view_sha256: str | None = None) -> dict:
    if not (comment or "").strip():
        raise ToolError(INVALID_INPUT, "a rejection needs a comment saying what is wrong")
    if to not in KINDS:
        raise ToolError(INVALID_INPUT, f"--to must be one of {KINDS}: the model the comment is for")
    view, sha = _view(cfg, con, deck_id)
    _shown(deck_id, sha, view_sha256)
    d = con.execute(f"SELECT {to}_version_id AS vid FROM decks WHERE id = ?", (deck_id,)).fetchone()
    with atomic(con):                # the rejection and the comment to the modeler, both or neither
        r = _record(cfg, con, deck_id, "rejected", reviewer, comment.strip(), view, sha)
        fb = review.add_comment(con, to, d["vid"], f"initial state of deck {deck_id}: {comment.strip()}", reviewer,
                                "initial state", "change")
    return {"ok": True, "review": r, "feedback": fb,
            "spoken_summary": f"Initial state of deck {deck_id} rejected; the comment went to {to} "
                              f"{fb['model_name']} v{fb['version']}."}


IN_PLACE = ("FOIP", "FGIP", "FWIP", "FPR")
CARRIED = "carried over from deck"


def carry_over(cfg, con, deck_id: int, rel_tol: float = 1e-6) -> dict | None:
    """A forecast scenario's deck (#149): the initial state accepted on a deck with the same fluid, geo and res
    versions is accepted for this one too, when its initialisation view gives the same fluids in place and average
    pressure (the wells don't enter the initial state). Recorded as 'carried over from deck N'. None: no such deck."""
    if state(con, deck_id) != "waiting":
        return None
    d = con.execute("SELECT fluid_version_id, geo_version_id, res_version_id FROM decks WHERE id = ?",
                    (deck_id,)).fetchone()
    src = con.execute(
        "SELECT r.deck_id, r.reviewer, r.view_json FROM init_reviews r JOIN decks d ON d.id = r.deck_id "
        "WHERE d.fluid_version_id = ? AND d.geo_version_id = ? AND d.res_version_id = ? AND d.id <> ? "
        "AND r.id = (SELECT MAX(id) FROM init_reviews x WHERE x.deck_id = d.id) AND r.decision = 'accepted' "
        "AND r.reviewer NOT LIKE ? "     # from a decision made on the view itself, never another carry-over
        "ORDER BY r.deck_id DESC LIMIT 1", (d["fluid_version_id"], d["geo_version_id"], d["res_version_id"],
                                           deck_id, CARRIED + "%")).fetchone()
    if not src:
        return None
    try:
        view, sha = _view(cfg, con, deck_id)
    except ToolError:
        return {"carried": False, "say": f"Deck {deck_id} has no initialisation view to compare with deck "
                                         f"{src['deck_id']}'s: accept its initial state yourself."}
    old = (json.loads(src["view_json"]) or {}).get("in_place") or {}
    new = view.get("in_place") or {}
    off = [k for k in IN_PLACE if k in old and (k not in new or abs(new[k] - old[k]) > rel_tol * max(abs(old[k]), 1e-12))]
    if off:
        return {"carried": False, "say": f"Its initial state differs from deck {src['deck_id']}'s ({', '.join(off)}): "
                                         f"look at it and accept it yourself (arsnt review accept-init {deck_id})."}
    _record(cfg, con, deck_id, "accepted", f"{CARRIED} {src['deck_id']}",
            f"same fluid, geo and res as deck {src['deck_id']} (accepted by {src['reviewer']}), and the same fluids "
            "in place", view, sha)
    return {"carried": True, "from_deck": src["deck_id"],
            "say": f"Initial state accepted: carried over from deck {src['deck_id']} (same fluid, geo and res, same "
                   f"fluids in place), accepted by {src['reviewer']}."}


def reference_accept(cfg, con, deck_id: int, refs: dict) -> dict:
    """arsnt verify's gate (#145): in a workspace verify made for itself, and nowhere else, the initial state is
    accepted when each of its fluids in place and its pressure that the reference holds (refs: init_foip, init_fgip,
    init_fwip, init_fpr, each {value, rel | abs}) is within tolerance. The reference is versioned in the repository
    and was looked at by a person when it was set."""
    from ..verify.core import within
    if not getattr(cfg, "verify_workspace", False):
        raise ToolError(INVALID_INPUT, "an initial state is accepted on a reference match only in a workspace arsnt "
                                       "verify made for itself: accept it yourself (arsnt review accept-init)")
    if state(con, deck_id) != "waiting":
        return {"accepted": state(con, deck_id) == "accepted", "say": f"deck {deck_id}: {state(con, deck_id)}"}
    view, sha = _view(cfg, con, deck_id)
    got = view.get("in_place") or {}
    keys = [k for k in IN_PLACE if f"init_{k.lower()}" in refs]
    off = [k for k in keys if not within(got.get(k), refs[f"init_{k.lower()}"])]
    if not keys or off:
        return {"accepted": False, "say": f"not accepted: {', '.join(off) or 'no reference'} off the reference"}
    _record(cfg, con, deck_id, "accepted", VERIFY_REVIEWER,
            "fluids in place and pressure within the reference's tolerance: " + ", ".join(keys), view, sha)
    con.commit()
    return {"accepted": True, "say": f"deck {deck_id}: accepted on the reference match ({', '.join(keys)})"}


def auto_accept(cfg, con, deck_id: int, view: dict | None) -> dict | None:
    """With [study] auto_approve, accept when every check passes or is n/a; else leave it for a person."""
    if not getattr(cfg, "auto_approve", False) or not view:
        return None
    bad = [c for c in view.get("checks") or [] if c["status"] not in ("pass", "n/a")]
    if bad:
        return {"auto": False, "reason": "; ".join(c["check"] for c in bad)}
    v, sha = _view(cfg, con, deck_id)
    if view.get("view_sha256") and view["view_sha256"] != sha:     # made again since its checks were read (#336)
        return {"auto": False, "reason": "the initialisation view changed after its checks were read"}
    _record(cfg, con, deck_id, "accepted", AUTO_REVIEWER, "every initialisation check passes", v, sha)
    return {"auto": True}
