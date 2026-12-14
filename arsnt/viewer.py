"""Results viewer: open a finished run, or a geo version's static view, in ResInsight.

ResInsight reads Flow's output directly: the grid (.EGRID), static properties (.INIT), properties over time
(.UNRST) and summary vectors (.SMSPEC/.UNSMRY) next to it. Set the launcher in arsnt.toml:

    [viewer]
    resinsight_bin = "/opt/ResInsight/bin/resinsight"

Without it, ResInsight is looked for on PATH (`resinsight`, `ResInsight`) and then in /opt/ResInsight and
~/.local/opt/ResInsight, so an install there (or a link in /usr/local/bin) needs no setting.

In WSL (ARSNT on Windows, #141), ResInsight for Windows comes first: %LOCALAPPDATA%\\Programs\\ResInsight (where
install-arsnt.ps1 puts it) or C:\\Program Files\\ResInsight; it opens the case by its Windows path
(\\\\wsl.localhost\\<distro>\\...), needs no display setting, and resinsight_bin may be a Windows path (C:\\...).

The prebuilt Linux ResInsight bundles Qt with the X11 platform plugin only, so on a Wayland desktop it runs
through XWayland: QT_QPA_PLATFORM=xcb is set unless you set it yourself.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import wsl
from .core import db, studies


def _egrid(path: Path) -> Path | None:
    path = Path(path).expanduser()
    if path.is_dir():
        found = sorted(path.glob("*.EGRID"))
        return found[0] if found else None
    if path.suffix.upper() == ".EGRID":
        return path if path.exists() else None
    cand = path.with_suffix(".EGRID")
    return cand if cand.exists() else None


class NotBuilt(Exception):
    """find_case(build=False): the view isn't made yet, or is out of date; opening it would build it (#332)."""


def find_case(cfg, run_id: int | None = None, study: str | None = None, case: str | None = None,
              geo: int | None = None, deck: int | None = None, *, build: bool = True) -> tuple[Path | None, str]:
    """The EGRID to open, and a short description of where it came from. geo: a geo version's static view (an
    OPM Flow dry run of its static model), made now if it isn't there yet. build=False makes nothing: a view that
    isn't made yet, or is out of date, raises NotBuilt."""
    if case:
        return _egrid(Path(case)), f"case {case}"
    con = db.connect(cfg.database)
    if not build and geo is not None:
        from .core.errors import ToolError
        from .geo.static_view import latest_res_on, static_case, view_res
        try:
            egrid = static_case(cfg, con, geo)
        except ToolError as e:
            return None, f"geo version {geo}: {e} (database {cfg.database})"
        if egrid is None:
            raise NotBuilt(f"the static view of geo version {geo} isn't made yet")
        want = latest_res_on(con, geo)
        if view_res(cfg, con, geo) != want:
            raise NotBuilt(f"the static view of geo version {geo} is out of date: it doesn't include res version "
                           f"{want}")
        return egrid, f"static view of geo version {geo}"
    if not build and deck is not None:
        from .core.errors import ToolError
        from .deck.init_view import init_case
        try:
            egrid = init_case(cfg, con, deck)
        except ToolError as e:
            return None, f"deck {deck}: {e} (database {cfg.database})"
        if egrid is None:
            raise NotBuilt(f"the initialisation view of deck {deck} isn't made yet")
        return egrid, f"initialisation view of deck {deck} (time zero)"
    if geo is not None:
        from .core.errors import ToolError
        from .geo.static_view import current_case
        try:
            egrid = current_case(cfg, con, geo)
        except ToolError as e:
            return None, f"geo version {geo}: {e} (database {cfg.database}; is ARSNT_CONFIG or --config the workspace you mean?)"
        return egrid, f"static view of geo version {geo}"
    if deck is not None:
        from .core.errors import ToolError
        from .deck.init_view import build_init_view, init_case
        egrid = init_case(cfg, con, deck)
        if egrid is None:
            try:
                egrid = Path(build_init_view(cfg, con, deck)["egrid"])
            except ToolError as e:
                return None, f"deck {deck}: {e} (database {cfg.database})"
        return egrid, f"initialisation view of deck {deck} (time zero)"
    if study and run_id is None:
        res = {t["task"]: t["result"] for t in studies.status(con, study)["tasks"]}
        run_id = (res.get("run") or {}).get("run_id")
        if run_id is None:
            return None, f"study {study} has no finished run yet"
    if run_id is None:
        r = con.execute("SELECT id FROM runs WHERE status IN ('done','stored') ORDER BY id DESC LIMIT 1").fetchone()
        if not r:
            return None, "no finished runs yet"
        run_id = r["id"]
    r = con.execute("SELECT r.out_dir, r.status, d.name FROM runs r JOIN decks d ON d.id = r.deck_id WHERE r.id = ?",
                    (run_id,)).fetchone()
    if not r:
        return None, f"no run {run_id}"
    if r["status"] not in ("done", "stored"):
        return None, f"run {run_id} is {r['status']}, not finished"
    return _egrid(Path(r["out_dir"])), f"run {run_id} of deck {r['name']}"


STANDARD_PLACES = (Path("/opt/ResInsight/bin/resinsight"), Path.home() / ".local/opt/ResInsight/bin/resinsight")


def find_resinsight(configured: str | None = None) -> str | None:
    """The ResInsight launcher: the configured path, else (in WSL) ResInsight for Windows, else on PATH, else the
    standard install places."""
    if configured:
        p = Path(wsl.linux_path(configured)).expanduser()
        return str(p) if p.exists() else None
    win = wsl.windows_resinsight()
    if win:
        return win
    for name in ("resinsight", "ResInsight"):
        if shutil.which(name):
            return shutil.which(name)
    return next((str(p) for p in STANDARD_PLACES if p.exists()), None)


def install_hint() -> str:
    if wsl.is_wsl():
        return ("install ResInsight for Windows: run install-arsnt.ps1 again, or unzip ResInsight's win64 release "
                "(github.com/OPM/ResInsight/releases) into %LOCALAPPDATA%\\Programs\\ResInsight; or set [viewer] "
                "resinsight_bin in arsnt.toml (a C:\\ path is fine).")
    return "install it in /opt/ResInsight (tools/install_resinsight.sh), or set [viewer] resinsight_bin in arsnt.toml."


def resinsight_bin(cfg) -> str | None:
    return find_resinsight(cfg.resinsight_bin)


def open_in_resinsight(cfg, *, run_id: int | None = None, study: str | None = None, case: str | None = None,
                       geo: int | None = None, deck: int | None = None,
                       dry_run: bool = False) -> dict:
    """dry_run: start nothing and build nothing (#332); for a deck or geo view, "built" says whether it is made and
    current."""
    view = deck is not None or geo is not None
    try:
        egrid, where = find_case(cfg, run_id, study, case, geo, deck, build=not dry_run)
    except NotBuilt as e:
        return {"ok": False, "built": False,
                "spoken_summary": f"Not made yet: {e}. Opening it (without --dry-run) builds it."}
    if egrid is None:
        return {"ok": False, "spoken_summary": f"Nothing to open: {where}."}
    exe = resinsight_bin(cfg)
    if not exe:
        where = (f"[viewer] resinsight_bin = {cfg.resinsight_bin} doesn't exist" if cfg.resinsight_bin else
                 "not on PATH, not in /opt/ResInsight or ~/.local/opt/ResInsight")
        return {"ok": False, "spoken_summary": f"ResInsight not found ({where}): {install_hint()}"}
    env = dict(os.environ)
    if exe.lower().endswith(".exe"):          # ResInsight for Windows, from WSL: the case by its Windows path
        cmd = [exe, "--case", wsl.windows_path(egrid)]
    else:
        cmd = [exe, "--case", str(egrid)]
        if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
            return {"ok": False, "command": cmd, "spoken_summary": "No display: ResInsight needs a desktop session."}
        env.setdefault("QT_QPA_PLATFORM", "xcb")
    has_summary = egrid.with_suffix(".SMSPEC").exists()
    say = (f"Opening {where} in ResInsight: {egrid.name}"
           + (", with its summary vectors." if has_summary else " (no summary file next to it)."))
    if dry_run:
        return {"ok": True, "command": cmd, "case": str(egrid), "summary": has_summary, "spoken_summary": say,
                **({"built": True} if view else {})}
    log = egrid.parent / "resinsight.log"
    with open(log, "w") as fh:   # detached: ResInsight stays open after this returns
        p = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env, start_new_session=True,
                             cwd=str(Path(exe).parent))
    return {"ok": True, "pid": p.pid, "command": cmd, "case": str(egrid), "summary": has_summary, "log": str(log),
            "spoken_summary": say}
