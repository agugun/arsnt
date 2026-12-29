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
    pending(...)   decks waiting: no decision yet, or accepted on what is no longer the deck's (#345); each says
                   whether a decision would be recorded now, and what to do (decision_now, #349)
    require(...)   the full run (run_simulation, arsnt run) and the study's deck task refuse a deck not accepted,
                   or accepted on what is no longer the deck's: its view made again with other results, its deck
                   file replaced or changed, its initial-state case files changed (#341). A new decision can then
                   be recorded on the view as it is now.
    given(...)     what the run is given, once its folder is prepared: the copy of the deck file, the files beside
                   it and the Flow options, against what the accepted view was made from (#343)

Import round trips (deck_import verify) are exempt: they compare a rebuilt deck with its source, not a forecast.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from ..core import review
from ..core.db import atomic
from ..core.errors import INVALID_INPUT, ToolError

AUTO_REVIEWER = "auto (approval disabled)"
VERIFY_REVIEWER = "arsnt verify (reference match)"
NOT_ACCEPTED = "INIT_NOT_ACCEPTED"
KINDS = ("fluid", "geo", "res", "well")
REMADE = "its initialisation view was made again, with other results"
GONE = "its initialisation view is gone, or can't be read"
OLD = "its initialisation view was made before ARSNT recorded what a view is made from"


def _view(cfg, con, deck_id: int) -> tuple[dict, str]:
    from .init_view import folder_of
    p = folder_of(cfg, con, deck_id) / "init_view.json"
    again = f"make it with arsnt deck init {deck_id}, and fix the deck if Flow can't initialise it"
    try:
        raw = p.read_bytes()         # one read: the view shown and its sha256 are of the same bytes (#336)
        view = json.loads(raw)
    except FileNotFoundError:
        raise ToolError(INVALID_INPUT, f"deck {deck_id} has no initialisation view (it failed, or was never made): "
                                       f"{again}") from None
    except (OSError, ValueError):
        raise ToolError(INVALID_INPUT, f"deck {deck_id}'s initialisation view can't be read: {again}") from None
    return view, hashlib.sha256(raw).hexdigest()


def latest(con, deck_id: int) -> dict | None:
    r = con.execute("SELECT * FROM init_reviews WHERE deck_id = ? ORDER BY id DESC LIMIT 1", (deck_id,)).fetchone()
    return dict(r) if r else None


def state(con, deck_id: int) -> str:
    """accepted, rejected or waiting (no decision yet)."""
    r = latest(con, deck_id)
    return r["decision"] if r else "waiting"


def pending(cfg, con) -> list[dict]:
    """Validated decks whose initial state waits for a decision, newest first: those with none yet, and (#345) those
    accepted on what is no longer the deck's, which the run gate refuses: `since` says why, `was` who accepted it.
    cfg None: only those with no decision (whether an acceptance is still the deck's needs its files)."""
    rows = [{**dict(r), "since": None, "was": None, "decidable": None, "next": None} for r in con.execute(
        "SELECT d.id, d.name, d.created_at FROM decks d WHERE d.status = 'validated' AND NOT EXISTS "
        "(SELECT 1 FROM init_reviews r WHERE r.deck_id = d.id)")]
    if cfg is not None:
        for d in con.execute("SELECT d.id, d.name, d.created_at FROM decks d WHERE d.status = 'validated' AND EXISTS "
                             "(SELECT 1 FROM init_reviews r WHERE r.deck_id = d.id)").fetchall():
            r = latest(con, d["id"])
            try:
                why = _stale(cfg, con, d["id"], r)
            except Exception as e:  # noqa: BLE001  one deck that can't be checked never hides the others (#345 review)
                why = f"it can't be checked ({type(e).__name__}: {e})"
            if why:
                rows.append({**dict(d), "since": why, "was": r["reviewer"]})
        for row in rows:                 # whether _ready would let a decision through now, and what to do (#349)
            row["decidable"], row["next"] = decision_now(cfg, con, row["id"])
    return sorted(rows, key=lambda r: -r["id"])


def decision_now(cfg, con, deck_id: int) -> tuple[bool, str]:
    """Whether a decision on the deck's initial state would be recorded now, by the checks _ready makes (no decision
    stands, and the view on disk is the deck's), and what to do: for a client that offers the decision (#349)."""
    decide = (f"look at it (arsnt results open --deck {deck_id} --init), then accept it (arsnt review accept-init "
              f"{deck_id}) or reject it with a comment")
    try:
        r = latest(con, deck_id)
        if r is not None and (r["decision"] != "accepted" or _stale(cfg, con, deck_id, r) is None):
            return False, f"its initial state was already {r['decision']}: rebuild the deck to review it again"
        try:
            view, sha = _view(cfg, con, deck_id)
        except ToolError:
            return False, (f"make its initialisation view (arsnt deck init {deck_id}; fix the deck if Flow can't "
                           f"initialise it), then {decide}")
        why = not_the_decks(cfg, con, deck_id, view, sha)
    except Exception as e:  # noqa: BLE001  one deck that can't be checked never hides the others
        return False, f"it can't be checked ({type(e).__name__}: {e})"
    if why:
        return False, f"make its initialisation view again (arsnt deck init {deck_id}): {why}; then {decide}"
    return True, decide


def not_the_decks(cfg, con, deck_id: int, view: dict, sha: str, *, before_341: bool = False,
                  now: tuple | None = None) -> str | None:
    """Why a view (as decided on: its content and sha256) is no longer the deck's, or None (#341): the view on disk
    is another, or what the view records it was made from differs from the deck now: the file runs start from (which
    file, its bytes), the files a run reads beside it, the study's Flow options, the initial-state case files.

    before_341: the check of a standing decision. A view that records nothing it was made from (made before #341)
    is never the deck's: its includes outside the deck's folder were never recorded either (#352), so it is made
    again, and decided again, before the deck runs.

    now: (the run file, the Flow options, the view's folder) as the caller read them once (_stamp), so every check
    of one decision uses the same values (#349 review); otherwise read here."""
    from ..core.models import run_file
    from ..core.studies import deck_flow_options
    from .init_view import case_files, folder_of, inputs, outside, sha256_of
    try:
        folder = now[2] if now else folder_of(cfg, con, deck_id)
        raw = (folder / "init_view.json").read_bytes()
    except ToolError as e:
        return e.message
    except OSError:
        return GONE
    made = (view or {}).get("made_from")
    if hashlib.sha256(raw).hexdigest() != sha:
        return REMADE
    if made is None:
        return OLD
    f = now[0] if now else run_file(con, deck_id)
    if f["id"] != made.get("deck_file_id"):
        return f"the file it runs from was replaced (file {made.get('deck_file_id')}, now file {f['id']})"
    try:
        if sha256_of(Path(f["path"])) != made.get("deck_sha256"):
            return "its deck file changed"
        was_in = made.get("inputs") or {}
        now_in = inputs(Path(f["path"]), outside(was_in))       # those outside its folder, as listed (#352)
    except OSError:
        return "its deck file is gone" if not Path(f["path"]).is_file() else "files its runs read can't be read"
    off = sorted(k for k in set(was_in) | set(now_in) if was_in.get(k) != now_in.get(k))
    if off:
        return f"files its runs read changed ({_names(off)})"
    opts = now[1] if now else deck_flow_options(con, deck_id)
    if list(opts) != list(made.get("flow_options") or []):
        return f"its study's Flow options changed ({' '.join(made.get('flow_options') or []) or 'none'} -> " \
               f"{' '.join(opts) or 'none'})"
    try:
        now = case_files(folder)
    except OSError:
        return "its initial-state files can't be read"
    was = made.get("case") or {}
    off = sorted(k for k in set(was) | set(now) if was.get(k) != now.get(k))
    if off:
        return f"its initial-state files changed ({', '.join(off)})"
    stem = next((Path(k).stem for k in now if k.upper().endswith(".UNRST")), None)
    try:
        from .roundtrip import not_time_zero
        late = not_time_zero(folder, stem) if stem else None
    except ImportError:                     # no OPM Python package: the run itself needs Flow, which says so
        late = None
    if late:                                # made on a Flow that wrote no step 0, before #394
        return f"it was made from the state after its first step, not time zero ({late}): make it again"
    return None


def _stale(cfg, con, deck_id: int, r: dict | None, now: tuple | None = None) -> str | None:
    """Why an acceptance r is no longer the deck's, or None (also for no decision, or a rejection). now: as for
    not_the_decks."""
    if not r or r["decision"] != "accepted":
        return None
    return not_the_decks(cfg, con, deck_id, json.loads(r["view_json"]), r["init_view_sha256"], before_341=True,
                         now=now)


def decided(cfg, con, deck_id: int) -> dict | None:
    """The decision that stands, so no other can be recorded: the latest, unless it is an acceptance of what is no
    longer the deck's (#341). None: a decision can be recorded."""
    r = latest(con, deck_id)
    return None if r is None or _stale(cfg, con, deck_id, r) else r


def what_next(cfg, con, deck_id: int) -> str | None:
    """None when the run gate lets the deck run; else what its initial state needs first, in a line (#347): for the
    status that offers a run (a study's, a scenario's) and the lists of what waits."""
    r = latest(con, deck_id)
    if r is None:
        from .init_view import folder_of
        try:
            made = (folder_of(cfg, con, deck_id) / "init_view.json").is_file()
        except ToolError:
            made = False
        if not made:                                 # accept-init needs the view (#347 review)
            return (f"make deck {deck_id}'s initialisation view (arsnt deck init {deck_id}; fix the deck if Flow can't "
                    f"initialise it), then accept its initial state (arsnt review accept-init {deck_id})")
        ok, step = decision_now(cfg, con, deck_id)    # a view Core would refuse a decision on (#349)
        if not ok:
            return f"deck {deck_id}'s initial state waits for a decision: {step}"
        return f"accept deck {deck_id}'s initial state (arsnt review accept-init {deck_id})"
    if r["decision"] == "rejected":
        return f"deck {deck_id}'s initial state was rejected ({r['comment']}): rebuild the deck after the fix"
    try:
        why = _stale(cfg, con, deck_id, r)
    except Exception as e:  # noqa: BLE001  the gate refuses what can't be checked: say so, never fail the status
        why = f"it can't be checked ({type(e).__name__}: {e})"
    if why is None:
        return None
    ok, step = decision_now(cfg, con, deck_id)     # the step Core would take a decision on (#349 review)
    return f"deck {deck_id}'s initial state was accepted, but since then {why}: {step}"


def _again(deck_id: int, why: str) -> str:
    """What to do about a view no longer the deck's: look at the one made again, or make it again first."""
    return "" if why == REMADE else f"make its initialisation view again (arsnt deck init {deck_id}), "


def require(cfg, con, deck_id: int) -> None:
    r = latest(con, deck_id)             # one read: the decision checked is the one that stands (#341 review)
    if r is None:
        raise ToolError(NOT_ACCEPTED, f"deck {deck_id}'s initial state hasn't been accepted yet: look at it "
                                      f"(arsnt results open --deck {deck_id} --init) and accept it with "
                                      f"arsnt review accept-init {deck_id}, or reject it with a comment")
    if r["decision"] == "rejected":
        raise ToolError(NOT_ACCEPTED, f"the initial state of deck {deck_id} was rejected by {r['reviewer']} "
                                      f"({r['comment']}): rebuild the deck after the fix")
    why = _stale(cfg, con, deck_id, r)
    if why is None:
        return
    raise ToolError(NOT_ACCEPTED, f"deck {deck_id}'s initial state was accepted by {r['reviewer']} at "
                                  f"{r['decided_at']}, but since then {why}: {_again(deck_id, why)}look at it "
                                  f"(arsnt results open --deck {deck_id} --init) and accept it again with arsnt "
                                  f"review accept-init {deck_id}, or reject it with a comment")


def _stamp(cfg, con, deck_id: int) -> tuple:
    """What not_the_decks reads, read cheaply (#349): the file runs start from (its row) and its size and time, those
    of the files beside it, the study's Flow options, and the view and its selected case's files in the view's
    folder, as case_files hashes them. Its run file, options and folder are the values every check of the decision
    uses (now=(stamp[0], stamp[3], stamp[5]))."""
    from ..core.models import run_file
    from ..core.studies import deck_flow_options
    from .init_view import CASE_FILES, case_stem, folder_of, outside, stamps

    def st(p, follow=True):
        try:
            s = os.stat(p, follow_symlinks=follow)
        except OSError:
            return None
        return s.st_size, s.st_mtime_ns
    f = run_file(con, deck_id)
    folder = folder_of(cfg, con, deck_id)
    try:                                 # the files outside its folder the view on disk records (#352)
        listed = outside(json.loads((folder / "init_view.json").read_text())["made_from"]["inputs"])
    except (OSError, ValueError, KeyError, TypeError):
        listed = []
    try:
        beside = stamps(Path(f["path"]), listed) if f else None
    except OSError:
        beside = None
    # only what the checks read (#349 review): the view, and the selected case's files (not run.log, not another
    # case's), their links followed as case_files hashes where they point
    view = None
    if folder.is_dir():
        stem = case_stem(folder)
        names = ["init_view.json"] + ([f"{stem}.{x}" for x in CASE_FILES] if stem else [])
        view = {n: (st(folder / n, False), st(folder / n)) for n in names}
    return (f, f and st(f["path"]), beside, list(deck_flow_options(con, deck_id)), view, folder)


def _given(deck_id, deck: Path, copy: Path, options, made) -> None:
    """given's comparison: the deck's folder first, the run's folder and copy last (only arsnt writes there), just
    before Flow starts (#343 review)."""
    from ..sim.runner import linked
    from .init_view import inputs, outside, sha256_of
    run_dir, off = copy.parent, []
    try:
        got = inputs(deck, outside(made.get("inputs") or {}))
        links = linked(deck, run_dir)
        here = {e.name: e for e in run_dir.iterdir()}
        odd = sorted(n for n, e in here.items() if n != copy.name and not (
            n in links and e.is_symlink() and os.readlink(e) == str(links[n])))
        odd += sorted(n for n in links if n not in here)
        copy_sha = sha256_of(copy)
    except OSError as e:
        raise ToolError(NOT_ACCEPTED, f"deck {deck_id}: a file or folder its run reads can't be read "
                                      f"({Path(e.filename).name if e.filename else e}); nothing was run") from e
    if odd:
        off.append(f"its run folder ({', '.join(odd[:5])}{', …' if len(odd) > 5 else ''})")
    if copy_sha != made.get("deck_sha256"):
        off.append("its deck file")
    was = made.get("inputs") or {}
    files = sorted(k for k in set(was) | set(got) if k != deck.name and was.get(k) != got.get(k))
    if files:
        off.append(f"files it reads ({_names(files)})")
    if list(options) != list(made.get("flow_options") or []):
        off.append(f"its Flow options ({' '.join(made.get('flow_options') or []) or 'none'} accepted, "
                   f"{' '.join(options) or 'none'} given)")
    if off:
        raise ToolError(NOT_ACCEPTED, f"deck {deck_id}: what its run was given isn't what its initial state was "
                                      f"accepted on: {'; '.join(off)} changed since the gate checked them; nothing "
                                      f"was run. See what changed (arsnt review list), then run it again")


def _names(keys: list[str]) -> str:
    """The files of a view's record, as a person reads them: those outside the deck's folder (an absolute path, #352)
    by name."""
    shown = [Path(k).name if k.startswith("/") else k for k in keys[:5]]
    return ", ".join(shown) + (", …" if len(keys) > 5 else "")


def given(cfg, con, deck_id: int, deck: Path, deck_copy: Path, options) -> None:
    """The run of a deck is given what its accepted initial state was made from (#343): called by the run once its
    new folder is prepared (runner.start's check), after require. The run's folder must hold the deck file's copy and
    a link to each file beside the deck (runner.linked), nothing else; the copy, the deck's folder (what the links
    reach, init_view.inputs) and the Flow options Flow is given are compared with the accepted view's record. Raises
    NOT_ACCEPTED, and the run doesn't start.

    The decision is read before the files are hashed and again after: one recorded meanwhile (a rejection) refuses
    the run. An acceptance from before #341 records nothing it was made from: refused (require refuses it first).
    Flow reads the includes through the links as it starts, within seconds of this check: a file replaced in between
    isn't seen here (copying every include into each run would close it, at the cost of disk space)."""
    r = latest(con, deck_id)
    if r is None or r["decision"] != "accepted":
        raise ToolError(NOT_ACCEPTED, f"deck {deck_id}'s initial state is no longer accepted: it was "
                                      f"{r['decision'] if r else 'undecided'} since the gate checked it; nothing was "
                                      f"run. See it with arsnt review list")
    made = (json.loads(r["view_json"] or "{}") or {}).get("made_from")
    if not made:                         # nothing to compare: made again first (#352 review)
        raise ToolError(NOT_ACCEPTED, f"deck {deck_id}: {OLD}; nothing was run. Make it again (arsnt deck init "
                                      f"{deck_id}), then decide")
    _given(deck_id, Path(deck), Path(deck_copy), options, made)
    now = latest(con, deck_id)
    if now is None or now["id"] != r["id"]:
        raise ToolError(NOT_ACCEPTED, f"deck {deck_id}: a decision on its initial state was recorded while its run "
                                      f"was checked; nothing was run. See it with arsnt review list")


def _ready(cfg, con, deck_id, view, sha) -> tuple[int | None, Path, tuple]:
    """Before a decision's transaction (#341 review: hashing the deck's files holds no lock): no decision stands, and
    the view is still the deck's. Returns the latest decision's id (read once: the one checked, #349), the view's
    file, and the deck's stamp (_stamp) while it was hashed, for _record to see all three unchanged."""
    from .init_view import folder_of
    stamp = _stamp(cfg, con, deck_id)    # before every check, the standing decision's too (#349 review)
    r = latest(con, deck_id)
    now = (stamp[0], stamp[3], stamp[5])  # the run file, options and view folder every check uses (#349 review)
    if r is not None and (r["decision"] != "accepted" or _stale(cfg, con, deck_id, r, now) is None):
        raise ToolError(INVALID_INPUT, f"deck {deck_id}'s initial state was already {r['decision']} by "
                                       f"{r['reviewer']} at {r['decided_at']}; rebuild the deck to review it again")
    why = not_the_decks(cfg, con, deck_id, view, sha, now=now) if stamp[0] else "the deck has no file to run from"
    if why is None and _stamp(cfg, con, deck_id) != stamp:
        why = "its files or Flow options changed while they were checked"
    if why is None and r is not None and _stale(cfg, con, deck_id, r, now) is None:
        # the standing acceptance looked out of date only while it was checked (a file moved aside and back): it
        # stands (#349 review). Files or records changed during both checks and put back aren't seen: a rejection
        # is then recorded over it, and the deck doesn't run until it is rebuilt and decided again.
        raise ToolError(INVALID_INPUT, f"deck {deck_id}'s initial state was already accepted by {r['reviewer']} at "
                                       f"{r['decided_at']}; it is the deck's again; nothing was recorded")
    if why:
        raise ToolError(INVALID_INPUT, f"deck {deck_id}: since you looked at it, {why}: look at it again"
                                       + ("" if why == REMADE else f" after making it again (arsnt deck init "
                                                                     f"{deck_id})")
                                       + ", then decide; nothing was recorded")
    return (r["id"] if r else None), folder_of(cfg, con, deck_id) / "init_view.json", stamp


def _same_view(path: Path, sha: str) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == sha
    except OSError:
        return False


def _remade(deck_id: int) -> str:
    return f"deck {deck_id}: since you looked at it, {REMADE}: look at it again, then decide; nothing was recorded"


def _changed(deck_id: int) -> str:
    return (f"deck {deck_id}: since you looked at it, its files or Flow options changed: make its initialisation view "
            f"again (arsnt deck init {deck_id}), look at it, then decide; nothing was recorded")


def _rescan(cfg, con, deck_id: int, sha: str, ready: tuple) -> None:
    """Just before a decision's transaction, never under its lock (#349 review): the view, and the deck's files as
    _ready saw them."""
    _, path, stamp = ready
    if not _same_view(path, sha):
        raise ToolError(INVALID_INPUT, _remade(deck_id))
    if _stamp(cfg, con, deck_id) != stamp:
        raise ToolError(INVALID_INPUT, _changed(deck_id))


def _record(cfg, con, deck_id, decision, reviewer, comment, view, sha, ready=None, rescanned=False):
    """Record a decision on the view read (view, sha), whoever decides (a person, auto_accept, carry_over,
    reference_accept). _ready checks it first (ready: its result, when the caller ran it before its own transaction);
    then the deck's files are rescanned as _ready saw them (_rescan, #349; rescanned: the caller did, before its own
    transaction), and in one transaction (#336): no decision was recorded since, the view is still the one decided
    on (#341), and the file runs start from and the Flow options are those checked (#349). A file can still change
    between the rescan and the write, as after it: the run gate (require) refuses the deck while it differs from
    what was accepted. An edit that keeps a file's size and modification time is seen only by the gate's hashing."""
    from ..core import models, studies
    ready = ready or _ready(cfg, con, deck_id, view, sha)
    last, path, stamp = ready
    if not rescanned:
        _rescan(cfg, con, deck_id, sha, ready)
    with atomic(con):
        r = latest(con, deck_id)
        if (r["id"] if r else None) != last:
            raise ToolError(INVALID_INPUT, f"deck {deck_id}'s initial state was {r['decision']} by {r['reviewer']} "
                                           "meanwhile; nothing was recorded")
        if not _same_view(path, sha):
            raise ToolError(INVALID_INPUT, _remade(deck_id))
        # what the database says, read under the write lock: the file runs start from and the options (#349 review)
        if models.run_file(con, deck_id) != stamp[0] or list(studies.deck_flow_options(con, deck_id)) != stamp[3]:
            raise ToolError(INVALID_INPUT, _changed(deck_id))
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
    out += [f"[{c.get('status', 'no status')}] {c.get('check', 'a check')}"      # a damaged view still shows (#349 review)
            + (f": {c['detail']}" if c.get("detail") else "")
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
    from ..core import studies
    adoptions = studies.adopt_on_acceptance(cfg, con, deck_id, reviewer)     # a study's first deck (#680 D1)
    return {"ok": True, "review": r, "adoptions": adoptions,
            "spoken_summary": f"Initial state of deck {deck_id} accepted: it can run." + studies.adoption_note(adoptions)}


def reject(cfg, con, deck_id: int, reviewer: str, comment: str, to: str = "res",
           view_sha256: str | None = None) -> dict:
    if not (comment or "").strip():
        raise ToolError(INVALID_INPUT, "a rejection needs a comment saying what is wrong")
    if to not in KINDS:
        raise ToolError(INVALID_INPUT, f"--to must be one of {KINDS}: the model the comment is for")
    view, sha = _view(cfg, con, deck_id)
    _shown(deck_id, sha, view_sha256)
    d = con.execute(f"SELECT {to}_version_id AS vid FROM decks WHERE id = ?", (deck_id,)).fetchone()
    ready = _ready(cfg, con, deck_id, view, sha)     # the files hashed before the transaction
    _rescan(cfg, con, deck_id, sha, ready)           # and rescanned, before it too (#349 review)
    with atomic(con):                # the rejection and the comment to the modeler, both or neither
        r = _record(cfg, con, deck_id, "rejected", reviewer, comment.strip(), view, sha, ready, rescanned=True)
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
    standing = decided(cfg, con, deck_id)          # not an acceptance no longer the deck's (#341 review)
    if standing:
        return {"accepted": standing["decision"] == "accepted", "say": f"deck {deck_id}: {standing['decision']}"}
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
    bad = [c for c in view.get("checks") or [] if c.get("status") not in ("pass", "n/a")]
    if bad:
        return {"auto": False, "reason": "; ".join(c.get("check", "a check without a status") for c in bad)}
    v, sha = _view(cfg, con, deck_id)
    if view.get("view_sha256") != sha:     # made again since its checks were read (#336), or no digest to tell
        return {"auto": False, "reason": "the initialisation view changed after its checks were read"}
    _record(cfg, con, deck_id, "accepted", AUTO_REVIEWER, "every initialisation check passes", v, sha)
    return {"auto": True}
