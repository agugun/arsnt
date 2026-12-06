"""Will OPM Flow fit in this machine's memory? Checked before ARSNT starts Flow by itself (the static view after a
geo build, the initialisation view after a deck build): on a grid too big for the memory the kernel's OOM killer
stops Flow, and with it the session (a terminal's, or Claude's) that started it (#151)."""
from __future__ import annotations

from ..core.errors import ToolError

# OPM Flow's dry run held 12.3 GB for the CompStrat sector model's 4.48 million cells: about 2.7 kB a cell
FLOW_BYTES_PER_CELL = 3000
NOT_ENOUGH_MEMORY = "NOT_ENOUGH_MEMORY"


def available_bytes() -> int | None:
    """Memory the system can give a new process without swapping (MemAvailable); None where it can't be read."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def flow_needs(cells: int) -> int:
    return int(cells) * FLOW_BYTES_PER_CELL


def _gb(b: float) -> str:
    return f"{b / 1e9:.1f}"


def check_flow_memory(cells: int, what: str, later: str) -> None:
    """Refuse to start Flow on `cells` cells when it needs more memory than is available (swap not counted: Flow
    swapping takes hours). `what` names the view, `later` says how to make it once there is memory."""
    avail = available_bytes()
    if avail is None:
        return
    need = flow_needs(cells)
    if need > avail:
        raise ToolError(NOT_ENOUGH_MEMORY,
                        f"{what} was not made: OPM Flow needs about {_gb(need)} GB for {int(cells):,} cells, and "
                        f"{_gb(avail)} GB of memory is available. {later}",
                        {"cells": int(cells), "needed_bytes": need, "available_bytes": avail})
