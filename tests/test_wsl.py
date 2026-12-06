"""ARSNT on Windows through WSL2 (#141): Windows paths in and out, ResInsight for Windows, an inbox linked to a
Windows folder. WSL is faked (is_wsl, the Windows places); wslpath is not needed."""
import os
from pathlib import Path

import pytest

from arsnt import viewer, wsl
from arsnt.core import db, files


@pytest.mark.parametrize("given, wanted", [
    (r"C:\Users\me\Exports\A1.las", "/mnt/c/Users/me/Exports/A1.las"),
    ("C:/Users/me/Exports/A1.las", "/mnt/c/Users/me/Exports/A1.las"),
    (r'"D:\Field data\tops.csv"', "/mnt/d/Field data/tops.csv"),   # as Explorer's "Copy as path" quotes it
    ("C:\\", "/mnt/c"),
    (r"\\wsl.localhost\Ubuntu-24.04\home\me\opm-agents", "/home/me/opm-agents"),
    (r"\\wsl$\Ubuntu-24.04\home\me", "/home/me"),
    ("/mnt/c/Users/me/A1.las", "/mnt/c/Users/me/A1.las"),           # already a WSL path
    ("~/data/A1.las", "~/data/A1.las"),
    ("relative/A1.las", "relative/A1.las"),
])
def test_linux_path(given, wanted):
    assert wsl.linux_path(given) == wanted


def test_windows_path(monkeypatch):
    monkeypatch.setattr(wsl, "is_wsl", lambda: False)     # no wslpath: ARSNT's own translation
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu-24.04")
    assert wsl.windows_path("/mnt/c/Users/me/run/CASE.EGRID") == r"C:\Users\me\run\CASE.EGRID"
    assert wsl.windows_path("/home/me/opm-agents/runs/1/CASE.EGRID") == \
        r"\\wsl.localhost\Ubuntu-24.04\home\me\opm-agents\runs\1\CASE.EGRID"


def _windows_resinsight(tmp_path, monkeypatch) -> Path:
    place = tmp_path / "LocalAppData" / "Programs" / "ResInsight"
    exe = place / "ResInsight-2026.11.1_win64" / "ResInsight.exe"     # as the zip unpacks: one folder down
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setattr(wsl, "is_wsl", lambda: True)
    monkeypatch.setattr(wsl, "resinsight_places", lambda: [place])
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu-24.04")
    return exe


def test_resinsight_for_windows_comes_first_in_wsl(tmp_path, monkeypatch):
    linux = tmp_path / "bin" / "resinsight"
    linux.parent.mkdir()
    linux.write_text("#!/bin/sh\n")
    linux.chmod(0o755)
    monkeypatch.setenv("PATH", str(linux.parent))
    assert viewer.find_resinsight() == str(linux)                     # not WSL: the Linux one
    exe = _windows_resinsight(tmp_path, monkeypatch)
    assert viewer.find_resinsight() == str(exe)                       # WSL: ResInsight for Windows
    monkeypatch.setattr(wsl, "MOUNT", tmp_path / "mnt")
    configured = tmp_path / "mnt" / "e" / "Tools" / "ResInsight.exe"
    configured.parent.mkdir(parents=True)
    configured.write_text("")
    assert viewer.find_resinsight(r"E:\Tools\ResInsight.exe") == str(configured)   # a configured Windows path


def test_the_viewer_hands_ResInsight_for_Windows_a_windows_path(tmp_path, monkeypatch):
    exe = _windows_resinsight(tmp_path, monkeypatch)
    monkeypatch.setattr(wsl, "is_wsl", lambda: False)     # the translation without wslpath ...
    monkeypatch.setattr(wsl, "windows_resinsight", lambda: str(exe))   # ... and the Windows ResInsight found
    monkeypatch.delenv("DISPLAY", raising=False)          # Windows draws it: no X display needed
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    run = tmp_path / "home" / "opm-agents" / "runs" / "1"
    run.mkdir(parents=True)
    (run / "CASE.EGRID").write_text("")
    cfg = type("Cfg", (), {"resinsight_bin": None, "database": tmp_path / "opm.db"})()
    v = viewer.open_in_resinsight(cfg, case=str(run), dry_run=True)
    assert v["ok"], v
    assert v["command"][0] == str(exe)
    assert v["command"][2] == r"\\wsl.localhost\Ubuntu-24.04" + str(run / "CASE.EGRID").replace("/", "\\")


def test_doctor_hint_in_wsl(monkeypatch):
    monkeypatch.setattr(wsl, "is_wsl", lambda: True)
    assert "install-arsnt.ps1" in viewer.install_hint()
    monkeypatch.setattr(wsl, "is_wsl", lambda: False)
    assert "/opt/ResInsight" in viewer.install_hint()


def test_a_file_on_the_windows_side_is_catalogued_by_its_windows_path(tmp_path, monkeypatch):
    monkeypatch.setattr(wsl, "MOUNT", tmp_path / "mnt")
    las = tmp_path / "mnt" / "c" / "Users" / "me" / "Exports" / "A1.las"
    las.parent.mkdir(parents=True)
    las.write_text("~VERSION\n")
    db.init_db(tmp_path / "opm.db")
    con = db.connect(tmp_path / "opm.db")
    fid = files.register_file(con, r"C:\Users\me\Exports\A1.las", "well_log")
    assert files.get_file(con, fid)["path"] == str(las)
    assert files.register_file(con, str(las), "well_log") == fid      # the same file by its /mnt/c path


def test_an_inbox_follows_a_linked_folder(tmp_path):
    exports = tmp_path / "mnt" / "c" / "Exports"                      # Windows exports, linked into the inbox
    (exports / "logs").mkdir(parents=True)
    (exports / "logs" / "A1.las").write_text("")
    (exports / "tops.csv").write_text("")
    (exports / "logs" / "back").symlink_to(exports)                  # a link back up: not followed again
    inbox = tmp_path / "study" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "pvt.xlsx").write_text("")
    (inbox / "exports").symlink_to(exports)
    got = [str(p.relative_to(inbox)) for p in files.walk_files(inbox)]
    assert got == ["exports/logs/A1.las", "exports/tops.csv", "pvt.xlsx"]
    assert [Path(h).name for h in files.find_in_inbox(inbox, "tops")] == ["tops.csv"]
    assert os.path.islink(inbox / "exports")
