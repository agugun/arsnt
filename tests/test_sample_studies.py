"""Choosing a sample study (#273): the list with each one's download, needs and time; SPE1 recommended and started by
`--sample` alone; a sample fetches only the opm-tests files it reads."""
import dataclasses
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from arsnt import samples as S
from arsnt.cli import main
from arsnt.samples import cases as C
from arsnt.samples import studies as SS
from arsnt.samples.catalog import File


def _fake_opm(base: Path, folders=("spe1",)) -> Path:
    """A samples folder whose opm-tests holds each listed folder's recorded source files (tiny stand-ins)."""
    for case in folders:
        for rel in C.recorded_sources(case):
            p = base / "opm-tests" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"-- {p.name}\nRUNSPEC\nEND\n")
    return base


def test_the_list_marks_spe1_and_says_what_each_takes(tmp_path):
    rows = SS.listing(tmp_path)
    assert [r["sample"] for r in rows] == ["spe1", "spe9", "norne", "spe10"]
    assert [r["sample"] for r in rows if r["recommended"]] == ["spe1"]
    for r in rows:
        assert r["download"] and r["time"] and r["disk"] and r["teaches"], r
        assert r["here"] is False                                   # nothing fetched in an empty folder
    spe1 = SS.describe("spe1", tmp_path)
    assert "recommended to start" in spe1 and "arsnt samples fetch --for spe1" in spe1 and "ODbL" in spe1
    assert "Then: norne" in spe1
    for alias in ("troll-west", "troll_west", "trollwest", "Troll-West"):
        with pytest.raises(S.SamplesError, match="removed in 1.0"):
            SS.describe(alias, tmp_path)
        with pytest.raises(S.SamplesError, match="removed in 1.0"):
            SS.fill_inbox(alias, tmp_path / "study", tmp_path)


def test_a_missing_sample_says_how_to_fetch_it_and_how_much(tmp_path):
    msg = SS.lacking("norne", tmp_path)
    assert "arsnt samples fetch --for norne" in msg and "MB to download" in msg
    assert SS.lacking("spe1", _fake_opm(tmp_path, ("spe1",))) == ""


def test_each_sample_reads_only_its_recorded_files():
    """The recorded sources are each case's own: SPE1 one deck, no other case's files."""
    for k, s in SS.SAMPLE_STUDIES.items():
        src = C.recorded_sources(s["case"])
        assert src and all(p.split("/")[0] == s["case"] for p in src), k
    assert C.recorded_sources("spe1") == ["spe1/SPE1CASE1.DATA"]


def test_the_inbox_is_the_case_folders(tmp_path):
    base = _fake_opm(tmp_path / "samples", ("spe9",))
    (base / "opm-tests/spe9/SPE9.DATA").write_text("RUNSPEC\nGRID\nINCLUDE\n 'PERMVALUES.DATA' /\nINCLUDE\n"
                                                   " 'TOPSVALUES.DATA' /\nEND\n")
    files = SS.fill_inbox("spe9", tmp_path / "study", base)
    assert sorted(files) == ["PERMVALUES.DATA", "SPE9.DATA", "TOPSVALUES.DATA"]
    assert (tmp_path / "study/inbox/SPE9.DATA").is_file()


def test_sample_alone_starts_spe1_and_spe10_gets_its_flow_options(cfg, tmp_path, monkeypatch, capsys):
    base = _fake_opm(tmp_path / "samples", ("spe1", "spe10"))
    monkeypatch.setenv("ARSNT_SAMPLES", str(base))
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    main(["--config", str(toml), "study", "init", "FIRST", "--sample"])
    out = capsys.readouterr().out
    assert "created from the sample spe1" in out and "SPE1CASE1.DATA" in out
    study = json.loads(next(Path(cfg.file_store).rglob("FIRST/study.json")).read_text())
    assert study.get("sample") == "spe1"
    main(["--config", str(toml), "study", "init", "BIG", "--sample", "spe10"])
    capsys.readouterr()
    main(["--config", str(toml), "study", "flow-options", "BIG"])
    assert "--check-satfunc-consistency=false" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="arsnt samples fetch --for norne"):
        main(["--config", str(toml), "study", "init", "N", "--sample", "norne"])


def _origin(tmp_path: Path) -> tuple[Path, str]:
    """A local git repository standing in for opm-tests: SPE1's deck and a large result file beside it."""
    repo = tmp_path / "origin"
    (repo / "spe1/results").mkdir(parents=True)
    (repo / "spe1/SPE1CASE1.DATA").write_text("RUNSPEC\nEND\n")
    (repo / "spe1/results/BIG.UNRST").write_bytes(b"x" * 100_000)
    (repo / "norne").mkdir()
    (repo / "norne/NORNE.DATA").write_text("RUNSPEC\nEND\n")
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True,  # noqa: E731
                                    text=True).stdout.strip()
    git("init", "-q")
    git("config", "uploadpack.allowFilter", "true")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "opm-tests")
    return repo, git("rev-parse", "HEAD")


def test_fetch_for_a_sample_gets_only_its_files(tmp_path, monkeypatch):
    """#273: SPE1 fetches its one deck, not the folder's results; a later fetch adds to the checkout."""
    repo, commit = _origin(tmp_path)
    d = S.dataset("opm-tests")
    deck = repo / "spe1/SPE1CASE1.DATA"
    fake = dataclasses.replace(d, git={**d.git, "url": f"file://{repo}", "commit": commit},
                               files=(File("opm-tests/spe1/SPE1CASE1.DATA",
                                           hashlib.sha256(deck.read_bytes()).hexdigest(), 0),))
    monkeypatch.setattr(S, "dataset", lambda name: fake if name == "opm-tests" else d)
    base = tmp_path / "samples"
    r = S.fetch("opm-tests", base, paths=["spe1/SPE1CASE1.DATA"])
    assert r["status"] == "downloaded"
    assert (base / "opm-tests/spe1/SPE1CASE1.DATA").is_file()
    assert not (base / "opm-tests/spe1/results/BIG.UNRST").exists()       # the folder's other files stay out
    assert S.fetch("opm-tests", base, paths=["spe1/SPE1CASE1.DATA"])["status"] == "present"
    S.fetch("opm-tests", base, paths=["norne/NORNE.DATA"])
    assert (base / "opm-tests/norne/NORNE.DATA").is_file() and (base / "opm-tests/spe1/SPE1CASE1.DATA").is_file()
