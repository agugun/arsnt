"""ARSNT on Windows, through WSL2 (#141): ARSNT, Flow and Claude Code run in the WSL Ubuntu; the engineer's files
and ResInsight are on the Windows side. This module bridges the two:

- is_wsl(): running inside WSL.
- linux_path(): a Windows path as the engineer copies it from Explorer (C:\\Users\\me\\Exports\\A1.las, or
  \\\\wsl.localhost\\Ubuntu-24.04\\home\\me\\...) as the path WSL reads it from (/mnt/c/Users/me/Exports/A1.las, or
  /home/me/...); any other path is returned as it is, so it is safe on every path a user gives.
- windows_path(): a WSL path as a Windows program opens it (/mnt/c/... -> C:\\..., /home/me/... ->
  \\\\wsl.localhost\\<distro>\\home\\me\\...), for ResInsight for Windows.
- windows_resinsight(): ResInsight for Windows where install-arsnt.ps1 puts it (%LOCALAPPDATA%\\Programs\\ResInsight)
  or its installer does (C:\\Program Files\\ResInsight).
"""
from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath

_DRIVE = re.compile(r"^([A-Za-z]):[\\/](.*)$", re.S)
_UNC = re.compile(r"^[\\/]{2}(?:wsl\$|wsl\.localhost)[\\/]([^\\/]+)(.*)$", re.I | re.S)
MOUNT = PurePosixPath("/mnt")


@functools.cache
def is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        return "microsoft" in Path("/proc/sys/kernel/osrelease").read_text().lower()
    except OSError:
        return False


def distro() -> str:
    return os.environ.get("WSL_DISTRO_NAME") or "Ubuntu-24.04"


def linux_path(path: str | os.PathLike) -> str:
    """A Windows path (drive or \\\\wsl$ / \\\\wsl.localhost) as WSL reads it; any other path unchanged."""
    s = os.fspath(path).strip().strip('"')
    m = _DRIVE.match(s)
    if m:
        rest = [p for p in re.split(r"[\\/]+", m.group(2)) if p]
        return str(MOUNT / m.group(1).lower() / PurePosixPath(*rest)) if rest else str(MOUNT / m.group(1).lower())
    m = _UNC.match(s)
    if m:
        rest = [p for p in re.split(r"[\\/]+", m.group(2)) if p]
        return str(PurePosixPath("/", *rest))
    return os.fspath(path)


def windows_path(path: str | os.PathLike) -> str:
    """A WSL path as a Windows program opens it: /mnt/<d>/... as D:\\..., the rest under \\\\wsl.localhost."""
    if is_wsl() and shutil.which("wslpath"):      # WSL's own answer (it knows custom mount points)
        try:
            r = subprocess.run(["wslpath", "-w", os.fspath(path)], capture_output=True, text=True, timeout=10)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    p = PurePosixPath(os.path.abspath(os.fspath(path)))
    if len(p.parts) >= 3 and p.parts[1] == "mnt" and len(p.parts[2]) == 1:
        return p.parts[2].upper() + ":\\" + "\\".join(p.parts[3:])
    return "\\\\wsl.localhost\\" + distro() + "\\".join(("",) + p.parts[1:])


@functools.cache
def _windows_env(name: str) -> str | None:
    """A Windows environment variable (LOCALAPPDATA, ProgramFiles), read through cmd.exe."""
    cmd = shutil.which("cmd.exe") or "/mnt/c/Windows/System32/cmd.exe"
    if not Path(cmd).exists():
        return None
    try:   # run from a Windows folder: cmd.exe warns about a \\wsl.localhost working folder
        out = subprocess.run([cmd, "/d", "/c", f"echo %{name}%"], capture_output=True, text=True, timeout=10,
                             cwd="/mnt/c" if Path("/mnt/c").is_dir() else None).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out if out and out != f"%{name}%" else None


def resinsight_places() -> list[Path]:
    """Where ResInsight for Windows is looked for, as WSL paths."""
    places = []
    for var, sub in (("LOCALAPPDATA", "Programs\\ResInsight"), ("ProgramFiles", "ResInsight")):
        base = _windows_env(var)
        if base:
            places.append(Path(linux_path(base + "\\" + sub)))
    if not places:
        places.append(Path("/mnt/c/Program Files/ResInsight"))
    return places


def windows_resinsight() -> str | None:
    """ResInsight.exe for Windows, when ARSNT runs in WSL; None elsewhere or if it isn't installed."""
    if not is_wsl():
        return None
    for d in resinsight_places():
        for exe in (d / "ResInsight.exe", *sorted(d.glob("*/ResInsight.exe"))):
            if exe.is_file():
                return str(exe)
    return None
