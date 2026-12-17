"""ARSNT Studio in `arsnt doctor` (#402): optional, like OPM Flow and ResInsight; reported, never a failure."""
import os

from arsnt import doctor


def fake_studio(folder, body):
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / "arsnt-studio"
    exe.write_text(f"#!/bin/bash\n{body}\n")
    exe.chmod(0o755)
    return exe


def test_not_installed_is_information_with_how(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    st, detail = doctor.studio(tmp_path / "opt" / "arsnt-studio")
    assert st == "info" and detail.startswith("not installed (optional") and "WITH_STUDIO=1" in detail


def test_installed_on_path_gives_its_version(tmp_path, monkeypatch):
    exe = fake_studio(tmp_path / "bin", 'echo "arsnt-studio 1.2.0"')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}/usr/bin:/bin")
    assert doctor.studio(tmp_path / "none") == ("ok", f"arsnt-studio 1.2.0 ({exe})")


def test_the_package_off_path_is_found(tmp_path, monkeypatch):
    exe = fake_studio(tmp_path / "opt", 'echo "arsnt-studio 1.3.0"')
    monkeypatch.setenv("PATH", f"{tmp_path / 'empty'}{os.pathsep}/usr/bin:/bin")
    assert doctor.studio(exe) == ("ok", f"arsnt-studio 1.3.0 ({exe})")


def test_one_that_does_not_answer_is_a_warning(tmp_path, monkeypatch):
    fake_studio(tmp_path / "bin", 'echo "error: unrecognized arguments: --version" >&2; exit 2')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}/usr/bin:/bin")
    st, detail = doctor.studio(tmp_path / "none")
    assert st == "warn" and "unrecognized arguments: --version" in detail and "older than 1.2.0" in detail
