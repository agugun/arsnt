"""`arsnt mode` from an install hands over to a launcher that knows package installs (#222)."""
from pathlib import Path

import pytest

from arsnt import cli

PACKAGE_LAUNCHER = Path(cli.__file__).resolve().with_name("launcher.py")


def handover(monkeypatch, tmp_path, launcher_text=None):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(cli.sys, "argv", [str(tmp_path / "venv" / "bin" / "arsnt"), "mode"])
    if launcher_text is not None:
        on_path = tmp_path / ".local" / "bin" / "arsnt"
        on_path.parent.mkdir(parents=True)
        on_path.write_text(launcher_text)

    class Exec(Exception):
        pass

    def execv(exe, args):
        raise Exec(args[1])

    monkeypatch.setattr(cli.os, "execv", execv)
    with pytest.raises(Exec) as e:
        cli._mode(["user"])
    return Path(str(e.value.args[0]))


def test_a_launcher_that_knows_packages(monkeypatch, tmp_path):
    assert handover(monkeypatch, tmp_path, PACKAGE_LAUNCHER.read_text()) == tmp_path / ".local" / "bin" / "arsnt"


def test_an_older_launcher_is_passed_over(monkeypatch, tmp_path):
    """0.6's launcher knows only checkouts: it would call the package "not installed"."""
    old = '#!/usr/bin/env python3\n"""arsnt on PATH: runs the right install\'s arsnt."""\n'
    assert handover(monkeypatch, tmp_path, old) == PACKAGE_LAUNCHER


def test_no_launcher_on_path(monkeypatch, tmp_path):
    assert handover(monkeypatch, tmp_path) == PACKAGE_LAUNCHER
