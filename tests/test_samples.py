"""arsnt samples (#144): the catalog, fetching from a local copy with sha256 checks, digests, verify, and the guided
sample study. No network: the downloads themselves are checked by hand (arsnt samples fetch all --derive)."""
import hashlib
import zipfile
from pathlib import Path

import pytest

from arsnt import samples as S
from arsnt.samples import catalog
from arsnt.samples.catalog import Dataset, File


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.fixture
def toy(monkeypatch, tmp_path):
    """A one-file download data set and a manual one, in place of the catalog; the samples folder in tmp."""
    a = b"PVT report, page 1\n"
    v = b"RUNSPEC\nDIMENS\n 1 1 1 /\n"
    sets = [Dataset("toy-pdf", "a report", "download", "pvt/toy", "test", "nobody", "here", "a page", "tests",
                    files=(File("pvt/toy/report.pdf", _sha(a), len(a), "https://example.invalid/report.pdf"),)),
            Dataset("toy-manual", "a model", "manual", "volve/toy", "test", "nobody", "there", "a deck", "tests",
                    files=(File("volve/toy/eclipse/MODEL.DATA", _sha(v), len(v)),), note="download it by hand")]
    monkeypatch.setattr(catalog, "DATASETS", sets)
    monkeypatch.setattr(S, "DATASETS", sets)
    monkeypatch.setattr(S, "BY_NAME", {d.name: d for d in sets})
    monkeypatch.setenv("ARSNT_SAMPLES", str(tmp_path / "samples"))
    return {"pdf": a, "deck": v, "root": tmp_path / "samples", "tmp": tmp_path}


def test_catalog_is_consistent():
    from arsnt.samples.derived import DERIVE
    names = [d.name for d in catalog.DATASETS]
    assert len(names) == len(set(names))
    for d in catalog.DATASETS:
        assert d.kind in ("download", "git", "manual", "derived")
        assert d.source and d.licence and d.credit and d.holds and d.use, d.name
        assert all(n in catalog.BY_NAME for n in d.needs), d.name
        for f in d.files:
            assert f.path.startswith(d.folder + "/") or d.kind == "git", f.path
            assert len(f.sha256) == 64
            assert d.kind != "download" or f.url, f.path
        assert bool(d.derived) == (d.name in DERIVE), d.name
    ref = S.reference()
    assert sorted(ref) == sorted(r for d in catalog.DATASETS for r in d.derived), "reference.json covers derive"


def test_root_and_env(monkeypatch, tmp_path):
    monkeypatch.delenv("ARSNT_SAMPLES", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert S.root() == tmp_path / "arsnt/samples"
    monkeypatch.setenv("ARSNT_SAMPLES", str(tmp_path / "x"))
    e = S.env()
    assert e["OPM_TESTS_DIR"] == str(tmp_path / "x/opm-tests")
    assert e["VOLVE_RAW"] == str(tmp_path / "x/volve/raw") and "FORCE_2020" not in e
    assert S.path("volve-raw") == tmp_path / "x/volve/raw"


def test_fetch_from_a_local_copy(toy):
    usb = toy["tmp"] / "usb/subsurface-data-sample/pvt/toy"
    usb.mkdir(parents=True)
    (usb / "report.pdf").write_bytes(toy["pdf"])
    assert S.status("toy-pdf")["state"] == "missing"
    assert S.fetch("toy-pdf", src=toy["tmp"] / "usb")["status"] == "1 copied"
    assert (toy["root"] / "pvt/toy/report.pdf").read_bytes() == toy["pdf"]
    assert S.fetch("toy-pdf", src=toy["tmp"] / "usb")["status"] == "1 present"
    assert S.status("toy-pdf")["state"] == "complete"


def test_a_changed_file_is_refused_and_reported(toy):
    usb = toy["tmp"] / "usb/pvt/toy"
    usb.mkdir(parents=True)
    (usb / "report.pdf").write_bytes(b"something else")
    with pytest.raises(S.SamplesError, match="sha256 differs"):
        S.fetch("toy-pdf", src=toy["tmp"] / "usb")
    assert not (toy["root"] / "pvt/toy/report.pdf").exists()
    (toy["root"] / "pvt/toy/report.pdf").write_bytes(b"edited")
    st = S.status("toy-pdf")
    assert st["state"] == "changed" and st["changed"] == ["pvt/toy/report.pdf"]


def test_download_checks_sha256(toy, monkeypatch):
    import io
    import urllib.request
    seen = {}

    def fake(req, timeout):
        seen["ua"] = req.get_header("User-agent")
        return io.BytesIO(fake.body)
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    fake.body = b"cut sho"
    with pytest.raises(S.SamplesError, match="not kept"):
        S.fetch("toy-pdf", say=lambda *_: None)
    assert not list((toy["root"] / "pvt/toy").iterdir())         # no .part left
    fake.body = toy["pdf"]
    assert S.fetch("toy-pdf", say=lambda *_: None)["status"] == "1 downloaded"
    assert seen["ua"] == S.USER_AGENT


def test_manual_data_set_from_its_zip(toy):
    with pytest.raises(S.SamplesError, match="download it by hand"):
        S.fetch("toy-manual")
    z = toy["tmp"] / "Volve.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Reservoir_Model/Eclipse/MODEL.DATA", toy["deck"])
        f.writestr("Reservoir_Model/Eclipse/README", b"other")
    assert S.fetch("toy-manual", src=z)["status"] == "1 copied"
    assert (toy["root"] / "volve/toy/eclipse/MODEL.DATA").read_bytes() == toy["deck"]


def test_xlsx_digest_is_its_cells(tmp_path):
    from openpyxl import Workbook
    import time
    paths = []
    for i, v in enumerate((1.5, 1.5, 2.5)):
        wb = Workbook()
        wb.active.append(["Pressure", v])
        p = tmp_path / f"w{i}.xlsx"
        wb.save(p)
        paths.append(p)
        time.sleep(1.1 if i == 0 else 0)
    d = [S.digest(p) for p in paths]
    assert d[0] == d[1] != d[2] and d[0].startswith("cells:")
    t = tmp_path / "a.csv"
    t.write_text("x\n")
    assert S.digest(t) == S.sha256(t) == _sha(b"x\n")


def test_order_puts_needs_first():
    o = S.order(["norne-history", "volve"])
    assert o.index("opm-tests") < o.index("norne-history") and "volve" in o


def test_only_data_with_clear_terms():
    """#267: the six data sets (SPE1, SPE3, SPE9, SPE10 Model 2 and Norne in opm-tests, Norne's history, Volve's deck
    and raw data); no Sodir document, no Troll."""
    assert [d.name for d in catalog.DATASETS] == ["opm-tests", "norne-history", "volve", "volve-raw"]
    assert catalog.BY_NAME["opm-tests"].git["sparse"] == ["spe1", "spe3", "spe9", "spe10", "norne"]
    text = repr(catalog.DATASETS).lower()
    assert "sodir" not in text and "troll" not in text and "31/2" not in text
    raw = catalog.BY_NAME["volve-raw"]
    assert len(raw.files) == 102 and any(f.path.endswith("EDM.XML/Volve F.edm.xml") for f in raw.files)


def test_cli_where_and_list(toy, capsys):
    from arsnt.cli import main
    main(["samples", "where", "toy-pdf"])
    assert capsys.readouterr().out.strip() == str(toy["root"] / "pvt/toy")
    main(["samples", "where", "--env"])
    assert f'export OPM_TESTS_DIR="{toy["root"]}/opm-tests"' in capsys.readouterr().out
    main(["samples", "list", "-v"])
    out = capsys.readouterr().out
    assert "toy-pdf" in out and "missing" in out and "licence: test" in out
    with pytest.raises(SystemExit) as e:
        main(["samples", "verify", "toy-pdf"])
    assert e.value.code == 1


def test_study_init_sample_needs_the_data(cfg, monkeypatch, tmp_path, capsys):
    from arsnt.cli import main
    monkeypatch.setenv("ARSNT_SAMPLES", str(tmp_path / "empty"))
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    with pytest.raises(SystemExit, match=r"arsnt samples fetch --for norne \(about 60 MB"):
        main(["--config", str(toml), "study", "init", "N1", "--sample", "norne"])
    with pytest.raises(SystemExit, match="removed in 1.0 .*--sample norne"):           # #267
        main(["--config", str(toml), "study", "init", "TW", "--sample", "troll-west"])
    with pytest.raises(SystemExit, match="no sample study"):
        main(["--config", str(toml), "study", "init", "TW", "--sample", "nowhere"])
    with pytest.raises(SystemExit, match="--requirement is needed"):
        main(["--config", str(toml), "study", "init", "TW"])


def _stand_in_library(base):
    """A samples folder holding opm-tests' catalogued files and a few of Norne's includes (their paths as text)."""
    for r in (*(f.path for f in catalog.BY_NAME["opm-tests"].files), "opm-tests/norne/INCLUDE/PVT/PVT-WET-GAS.INC",
              "opm-tests/norne/INCLUDE/GRID/IRAP_1005.GRDECL"):
        (base / r).parent.mkdir(parents=True, exist_ok=True)
        (base / r).write_text(r)
    return base


def test_study_fill_puts_back_only_a_sample_studys_own_files(cfg, tmp_path, monkeypatch, capsys):
    """#254: a sample study missing a file takes it back from the library (none overwritten); any other study is
    refused, and so is `samples fetch --root` into a study."""
    from arsnt.cli import main
    from arsnt.core import db, studies as core
    from arsnt.core.errors import ToolError
    from arsnt.samples import studies
    base = _stand_in_library(tmp_path / "lib")
    con = db.connect(cfg.database)
    sample = studies.SAMPLE_STUDIES["norne"]
    st = core.init_study(con, cfg.studies_dir, "N1", sample["requirement"], sample="norne")["study"]
    box = Path(st["folder"]) / "inbox"
    studies.fill_inbox("norne", Path(st["folder"]), base)
    assert core._study(con, "N1")["spec"]["sample"] == "norne"
    (box / "INCLUDE/PVT/PVT-WET-GAS.INC").unlink()                       # the PVT tables gone
    (box / "INCLUDE/GRID/IRAP_1005.GRDECL").write_text("the user's own edit")
    r = core.fill_from_sample(con, "N1", base)
    assert r["added"] == ["INCLUDE/PVT/PVT-WET-GAS.INC"] and "INCLUDE/GRID/IRAP_1005.GRDECL" in r["kept"]
    assert (box / "INCLUDE/GRID/IRAP_1005.GRDECL").read_text() == "the user's own edit"     # never overwritten
    assert core.fill_from_sample(con, "N1", base)["added"] == []
    # a study made before the sample was recorded: known by the sample's requirement
    con.execute("UPDATE studies SET spec_json = json_remove(spec_json, '$.sample') WHERE name = 'N1'")
    assert core.fill_from_sample(con, "N1", base)["sample"] == "norne"
    core.init_study(con, cfg.studies_dir, "MINE", "my own field")
    with pytest.raises(ToolError, match="wasn't started from a sample"):
        core.fill_from_sample(con, "MINE", base)
    with pytest.raises(SystemExit, match="inside the study N1"):
        main(["samples", "fetch", "opm-tests", "--derive", "--root", str(box)])
    with pytest.raises(SystemExit, match="inside the study MINE"):
        main(["samples", "derive", "norne-history", "--root", str(cfg.studies_dir / "MINE" / "inbox" / "x")])


def test_each_printed_next_step_is_a_command_that_parses(monkeypatch):
    """The sample study's next steps are commands as they stand: each `arsnt ...` line parses, its options exist
    (#260: `arsnt data load` without --complete left the data task undone, and the next step refused)."""
    import argparse
    import re
    import shlex

    from arsnt.cli import main
    from arsnt.samples.studies import SAMPLE_STUDIES

    class Grabbed(Exception):
        pass

    grabbed = {}

    def grab(self, *a, **k):
        grabbed["parser"] = self
        raise Grabbed

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", grab)
    with pytest.raises(Grabbed):
        main([])
    monkeypatch.undo()
    parser = grabbed["parser"]
    for key, sample in SAMPLE_STUDIES.items():
        lines = [ln.strip() for ln in sample["next"].format(name="TW1").splitlines()]
        cmds = [re.split(r"\s{2,}", ln)[0] for ln in lines if ln.startswith("arsnt ")]
        assert cmds, key
        for cmd in cmds:
            argv = shlex.split(cmd.replace("<deck id>", "1").replace("<run id>", "1"))[1:]
            parser.parse_args(argv)          # SystemExit(2) on an unknown command or option
        # the data step completes the data task, so the next step isn't refused (#260)
        assert [c for c in cmds if c.startswith("arsnt data ") and c.endswith(" --complete")], key


def test_norne_sample_study_inbox(tmp_path, monkeypatch):
    """#265: the norne inbox is the deck and everything under its INCLUDE folder, laid out as the deck reads it."""
    from arsnt.samples import studies
    monkeypatch.setattr(studies, "lacking", lambda sample, base=None: "")       # only Norne's files are laid out
    base = tmp_path / "s"
    norne = base / "opm-tests/norne"
    for rel in ("NORNE_ATW2013.DATA", "INCLUDE/GRID/IRAP_1005.GRID", "INCLUDE/PVT/PVT-WET-GAS.INC",
                "INCLUDE/BC0407_HIST01122006.SCH", "ECL.2014.2/NORNE_ATW2013.SMSPEC", "NORNE_ATW2013_1A_MSW.DATA"):
        (norne / rel).parent.mkdir(parents=True, exist_ok=True)
        (norne / rel).write_text(rel)
    files = studies.fill_inbox("norne", tmp_path / "study", base)
    box = tmp_path / "study/inbox"
    assert files == ["NORNE_ATW2013.DATA", "INCLUDE/BC0407_HIST01122006.SCH", "INCLUDE/GRID/IRAP_1005.GRID",
                     "INCLUDE/PVT/PVT-WET-GAS.INC"]                       # not the Eclipse results, not other decks
    assert (box / "INCLUDE/GRID/IRAP_1005.GRID").read_text() == "INCLUDE/GRID/IRAP_1005.GRID"
    sample = studies.SAMPLE_STUDIES["norne"]
    assert sample["needs"] == ["opm-tests"] and (sample["start_date"], sample["end_date"]) == ("1997-11-06",
                                                                                                "2006-12-01")
    assert "arsnt data from-deck {name} NORNE_ATW2013.DATA --complete" in sample["next"]


def test_study_init_sample_norne_takes_the_decks_period(cfg, tmp_path, monkeypatch, capsys):
    """#265: `study init --sample norne` starts the study on Norne's period (no warning when the deck is read), and
    `study fill` puts a lost include file back."""
    from arsnt.cli import main
    from arsnt.core import db, studies as core
    from arsnt.samples import studies
    lib = tmp_path / "lib"
    monkeypatch.setenv("ARSNT_SAMPLES", str(lib))
    monkeypatch.setattr("arsnt.samples.missing", lambda name, base=None: [])
    for rel in ("NORNE_ATW2013.DATA", "INCLUDE/PVT/PVT-WET-GAS.INC"):
        (lib / "opm-tests/norne" / rel).parent.mkdir(parents=True, exist_ok=True)
        (lib / "opm-tests/norne" / rel).write_text(rel)
    monkeypatch.setattr(studies, "lacking", lambda sample, base=None: "")
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    main(["--config", str(toml), "study", "init", "N1", "--sample", "norne"])
    out = capsys.readouterr().out
    assert "created from the sample norne" in out and "2 files in its inbox" in out
    con = db.connect(cfg.database)
    spec = core._study(con, "N1")["spec"]
    assert spec["sample"] == "norne" and spec["start_date"] == "1997-11-06" and core.end_date(spec) == "2006-12-01"
    box = Path(core._study(con, "N1")["folder"]) / "inbox"
    (box / "INCLUDE/PVT/PVT-WET-GAS.INC").unlink()
    assert core.fill_from_sample(con, "N1", lib)["added"] == ["INCLUDE/PVT/PVT-WET-GAS.INC"]
