"""Run a deck with OPM Flow: the `flow` binary if available, else the opm.simulators Python bindings.

Each run works on a copy of the deck in its own folder, so outputs never mix.
"""
from __future__ import annotations

import ctypes
import math
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

_PY_RUN = r"""
import sys
from opm.simulators import BlackOilSimulator
sim = BlackOilSimulator(sys.argv[1])
sim.run()
"""


def command(deck_path: Path, out_dir: Path, flow_bin: str = "flow", options=()) -> tuple[list[str], str]:
    """options: the study's own Flow options (#267, arsnt study flow-options); the Python bindings take none."""
    exe = shutil.which(flow_bin)
    if exe:
        return [exe, str(deck_path), f"--output-dir={out_dir}", *options], "flow"
    try:
        import opm.simulators  # noqa: F401
    except ImportError as e:
        raise RuntimeError("neither the flow binary nor opm.simulators is available") from e
    return [sys.executable, "-c", _PY_RUN, str(deck_path)], "opm.simulators (Python)"


OUTPUTS = (".SMSPEC", ".UNSMRY", ".UNRST", ".INIT", ".EGRID", ".PRT", ".DBG", ".ESMRY", ".RFT")   # not linked into a run


LOG = "run.log"      # the run's own log: a file of that name beside a deck isn't linked into its run (#343 review)


def linked(deck_path: str | Path, out_dir: str | Path) -> dict[str, Path]:
    """What prepare links into a run's folder, by name: the files and folders beside the deck, but for simulation
    output and a run.log."""
    src, out_dir = Path(deck_path).resolve(), Path(out_dir)
    return {sib.name: sib for sib in sorted(src.parent.iterdir())
            if sib != src and sib.resolve() != out_dir.resolve() and sib.suffix.upper() not in OUTPUTS
            and sib.name != LOG}


def prepare(deck_path: str | Path, out_dir: str | Path) -> Path:
    """Copy the deck into out_dir and symlink its sibling files/folders, so relative INCLUDEs still resolve."""
    src, out_dir = Path(deck_path).resolve(), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / src.name
    shutil.copy2(src, dst)
    for name, sib in linked(src, out_dir).items():
        link = out_dir / name
        if link.exists() or link.is_symlink():
            continue
        try:
            link.symlink_to(sib)
        except OSError:
            pass
    return dst


def start(deck_path: str | Path, out_dir: str | Path, flow_bin: str = "flow",
          threads: int | None = None, options=(), check=None) -> tuple[subprocess.Popen, str, Path]:
    """Start a run in the background (threads: OpenMP threads, default Flow's own). Returns (process, engine, log
    path). check(deck, deck_copy, options): called once the run's folder is prepared and before Flow starts, with the
    options Flow is given; it raises to refuse the run (the initialisation gate on what the run is given,
    init_review.given, #343). A checked run gets a new folder of its own: one already there is refused, so nothing
    left in it is read, and no other run writes in it (#343 review)."""
    out_dir = Path(out_dir)
    if check is not None:
        if out_dir.parent.resolve() == Path(deck_path).resolve().parent:     # it would be a file beside the deck
            raise RuntimeError(f"{out_dir} would be beside its deck file: keep the deck in a folder of its own "
                               "(#343 review)")
        out_dir.parent.mkdir(parents=True, exist_ok=True)
        try:
            out_dir.mkdir()
        except FileExistsError:
            raise RuntimeError(f"{out_dir} already exists: a run checked by the initialisation gate needs a new "
                               "folder") from None
    deck = prepare(deck_path, out_dir)
    cmd, engine = command(deck, out_dir, flow_bin, options)
    if check is not None:                    # the options Flow is given: the Python bindings take none
        check(Path(deck_path).resolve(), deck, cmd[3:] if engine == "flow" else [])
    log = out_dir / LOG
    fh = open(log, "w")
    env = None
    if threads:                              # Core's own setting, not the study's options: not checked
        env = {**os.environ, "OMP_NUM_THREADS": str(threads)}
        if engine == "flow":
            cmd.append(f"--threads-per-process={threads}")
    proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, cwd=out_dir, env=env)
    return proc, engine, log


_REPORT = re.compile(r"Report step\s+(\d+)/(\d+) at day ([\d.]+)/([\d.]+), date = (\S+)")
_TSTEP = re.compile(r"Starting time step (\d+), stepsize ([\d.]+) days?, at day ([\d.]+)/([\d.]+), date = (\S+)")
_SIMTIME = re.compile(r"^Simulation time:\s+([\d.]+) s", re.M)
STALL_S = 120   # no new log output for this long while running: worth a look


def progress(log_path: str | Path, elapsed_s: float | None = None) -> dict:
    """Where a Flow run is, from its log: report step, simulated date and day, % of simulated time, errors.
    elapsed_s (wall time since start) adds an ETA. Works on a log that is still being written."""
    log = Path(log_path)
    if not log.exists():
        return {"state": "starting", "line": "waiting for the log"}
    text = log.read_text(errors="replace")
    p = {"state": "finished" if "End of simulation" in text else "running",
         "log_age_s": round(time.time() - log.stat().st_mtime, 1),
         "errors": [ln.strip() for ln in text.splitlines() if ln.lstrip().startswith(("Error", "error:"))][-5:]}
    reps, ts = _REPORT.findall(text), _TSTEP.findall(text)
    if reps:
        step, steps, _, days, date = reps[-1]
        p.update(report_step=int(step), report_steps=int(steps), date=date, total_days=float(days))
    if ts:   # timesteps are finer than report steps: use the latest for the simulated day.
        # Its "at day d/D" D is the end of the current report step, not of the run: the total comes from reports
        _, dt, day, _, date = ts[-1]
        p.update(day=float(day), date=date, stepsize_days=float(dt), timesteps=len(ts))
    elif reps:
        p["day"] = float(reps[-1][2])
    if p.get("total_days"):
        p["percent"] = round(100.0 * min(p.get("day", 0.0) / p["total_days"], 1.0), 1)
    m = _SIMTIME.search(text)
    if m:
        p["simulation_seconds"] = float(m.group(1))
    if p["state"] == "finished":
        p["percent"] = 100.0
    if elapsed_s is not None:
        p["elapsed_s"] = round(elapsed_s)
        frac = (p.get("percent") or 0) / 100.0
        if p["state"] == "running" and frac >= 0.02:
            p["eta_s"] = round(elapsed_s * (1 - frac) / frac)
    if p["state"] == "running" and p["log_age_s"] > STALL_S:
        p["stalled"] = True
    p["line"] = progress_line(p)
    return p


def is_run(pid: int | None, out_dir: str | Path) -> bool:
    """Whether process `pid` is the one started for the run in `out_dir` (start): its command line names the folder.
    Process numbers are reused, so one that is only alive proves nothing (#798). False for one that has ended."""
    out = str(out_dir or "")
    if not pid or not out:
        return False
    try:
        argv = Path(f"/proc/{int(pid)}/cmdline").read_bytes().decode(errors="replace").split("\0")
    except OSError:
        return False
    return any(a == f"--output-dir={out}" or a.startswith(out + "/") for a in argv)


def _syscall(number: int, *args) -> int:
    """A Linux system call by its number, for a Python built without the function for it."""
    got = ctypes.CDLL(None, use_errno=True).syscall(ctypes.c_long(number), *args)
    if got < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    return got


def _pidfd_open(pid: int) -> int:
    """os.pidfd_open, which some standalone Python builds lack (#823). The number is the same on x86-64 and ARM."""
    if hasattr(os, "pidfd_open"):
        return os.pidfd_open(pid)
    return _syscall(434, ctypes.c_int(pid), ctypes.c_uint(0))


def _pidfd_send_signal(fd: int, sig: int) -> None:
    """signal.pidfd_send_signal, which those builds lack too."""
    if hasattr(signal, "pidfd_send_signal"):
        signal.pidfd_send_signal(fd, sig)
    else:
        _syscall(424, ctypes.c_int(fd), ctypes.c_int(sig), None, ctypes.c_uint(0))


def stop(pid: int, out_dir: str | Path, grace_s: float = 10.0) -> bool | None:
    """Stop the run's process (#800): SIGTERM, then SIGKILL after grace_s. True once it has ended, False if it is
    still there, None if `pid` isn't the run's. The signals go through a process handle taken before the check, so a
    process number reused meanwhile can't redirect them."""
    try:
        fd = _pidfd_open(int(pid))
    except (OSError, TypeError):
        return None
    try:
        if not is_run(pid, out_dir):
            return None
        for sig, wait_s in ((signal.SIGTERM, grace_s), (signal.SIGKILL, 10.0)):
            try:
                _pidfd_send_signal(fd, sig)
            except ProcessLookupError:
                return True
            if select.select([fd], [], [], wait_s)[0]:       # readable once the process has ended
                return True
        return False
    finally:
        os.close(fd)


def how_far(log_path: str | Path | None) -> str:
    """How far a run got, from its log, for a note: 'day 90 of 3650 (report step 3 of 120)'."""
    p = progress(log_path) if log_path and Path(log_path).is_file() else {}
    if "day" not in p:
        return "before its first time step"
    return (f"day {p['day']:g}" + (f" of {p['total_days']:g}" if p.get("total_days") else "")
            + (f" (report step {p['report_step']} of {p['report_steps']})" if "report_step" in p else ""))


def _dur(s: float) -> str:
    s = int(s)
    return f"{s // 3600}h{s % 3600 // 60:02d}m" if s >= 3600 else (f"{s // 60}m{s % 60:02d}s" if s >= 60 else f"{s}s")


def progress_line(p: dict) -> str:
    """One line for a terminal or a spoken summary: 'step 188/247  03-Jul-2004  73.4%  4m00s elapsed  ~1m30s left'."""
    if p["state"] == "starting":
        return "starting: waiting for the log"
    parts = [p["state"]]
    if "report_step" in p:
        parts.append(f"report step {p['report_step']}/{p['report_steps']}")
    if "date" in p:
        parts.append(p["date"])
    if "percent" in p:
        parts.append(f"{p['percent']:.1f}% of simulated time")
    if "elapsed_s" in p:
        parts.append(f"{_dur(p['elapsed_s'])} elapsed")
    elif "simulation_seconds" in p:
        parts.append(f"Flow simulation time {_dur(p['simulation_seconds'])}")
    if "eta_s" in p:
        parts.append(f"about {_dur(p['eta_s'])} left")
    if p.get("stalled"):
        parts.append(f"NO NEW OUTPUT for {_dur(p['log_age_s'])}")
    if p.get("errors"):
        parts.append(f"{len(p['errors'])} error line(s) in the log")
    return ", ".join(parts)


def run_deck(deck_path: str | Path, out_dir: str | Path, flow_bin: str = "flow", timeout: int = 3600,
             on_progress=None, poll_s: float = 2.0, options=(), check=None) -> dict:
    """Run to completion (blocking). on_progress(progress_dict) is called whenever the log moves on. check: as for
    start (it raises, and nothing runs)."""
    out_dir = Path(out_dir)
    t0 = time.time()
    try:
        proc, engine, log = start(deck_path, out_dir, flow_bin, options=options, check=check)
    except RuntimeError as e:
        return {"ok": False, "engine": None, "message": str(e)}
    if on_progress is None:
        rc = proc.wait(timeout=timeout)
    else:
        last = None
        while (rc := proc.poll()) is None:
            if time.time() - t0 > timeout:
                proc.kill()
                rc = proc.wait()
                break
            p = progress(log, time.time() - t0)
            key = (p.get("timesteps"), p.get("report_step"), p.get("stalled"))
            if key != last:
                on_progress(p)
                last = key
            time.sleep(poll_s)
        on_progress(progress(log, time.time() - t0))
    smspec = out_dir / (Path(deck_path).stem + ".SMSPEC")
    text = log.read_text(errors="replace")
    return {"ok": rc == 0 and smspec.exists(), "engine": engine, "seconds": round(time.time() - t0, 1),
            "returncode": rc, "log": str(log), "smspec": str(smspec) if smspec.exists() else None,
            "log_tail": text[-2000:]}


def summary_values(smspec: str | Path, vectors: list[str]) -> dict:
    """Last value and full series of each available vector."""
    from opm.io.ecl import ESmry
    s = ESmry(str(smspec))
    out = {}
    keys = set(s.keys())
    for v in vectors:
        if v in keys:
            series = s[v]
            out[v] = {"last": float(series[-1]), "series": [float(x) for x in series]}
    out["TIME"] = [float(x) for x in s["TIME"]] if "TIME" in keys else None
    return out


_TIME_KEYS = ("TIME", "YEARS", "DAY", "MONTH", "YEAR", "TIMESTEP")


def unreadable(smspec: str | Path, vectors) -> list[str]:
    """The summary's vectors that read_all left out of `vectors` because they couldn't be read (#799)."""
    from opm.io.ecl import ESmry
    return sorted({k for k in ESmry(str(smspec)).keys() if k not in _TIME_KEYS} - set(vectors))


def summary_faults(t: list[float], vectors: dict[str, list[float]]) -> list[str]:
    """What makes a summary unfit to store, in words; [] when nothing does (#799). Values are stored by vector and
    time: a repeated time would overwrite one, and a vector of another length has no time for each value. NaN isn't
    a fault: Flow writes it for what is undefined (#184)."""
    if not t:
        return ["it has no time steps"]
    out = []
    if not all(math.isfinite(x) for x in t):
        out.append("a time isn't finite")
    for word, bad in (("repeats", [b for a, b in zip(t, t[1:]) if b == a]),
                      ("goes backward", [b for a, b in zip(t, t[1:]) if b < a])):
        if bad:
            out.append(f"its time {word} at day {bad[0]:g}" + (f" and {len(bad) - 1} more" if bad[1:] else ""))
    for word, names in ((f"not {len(t)} values, one per time step",
                         [k for k, v in vectors.items() if len(v) != len(t)]),
                        ("infinite values", [k for k, v in vectors.items() if any(math.isinf(x) for x in v)])):
        if names:
            names = sorted(names)
            out.append(f"{word}: {', '.join(names[:10])}" + (f" and {len(names) - 10} more" if names[10:] else ""))
    return out


def read_all(smspec: str | Path) -> tuple[list[float], dict[str, list[float]]]:
    """All summary vectors: (time in days, {vector: values})."""
    from opm.io.ecl import ESmry
    s = ESmry(str(smspec))
    t = [float(x) for x in s["TIME"]]
    out = {}
    for k in s.keys():
        if k in _TIME_KEYS:
            continue
        try:
            out[k] = [float(x) for x in s[k]]
        except Exception:  # noqa: BLE001
            continue
    return t, out
