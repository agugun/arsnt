"""Volve from Equinor's share on Databricks (#271), with no Databricks: a stand-in volume (a local folder laid out as
Equinor's), a share that isn't there or was emptied, and a file that isn't the one ARSNT expects."""
import hashlib
import shutil
from pathlib import Path

import pytest

from arsnt import samples as S
from arsnt.cli import main
from arsnt.samples import catalog
from arsnt.samples import databricks as DB
from arsnt.samples.catalog import Dataset, File

DECK = b"RUNSPEC\nDIMENS\n 1 1 1 /\n"
PICKS = b"Well,Surface,MD\nF-1,Hugin Fm. Top,3000\n"
EDM = b"<edm>" + b"x" * 5000 + b"</edm>"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Folder:
    """A stand-in for Equinor's volume: a local folder in its layout. empty: the share as lapsed access leaves it."""

    def __init__(self, root: Path, empty=False):
        self.root, self.empty, self.reads = root, empty, []

    def check(self):
        if self.empty:
            raise DB.AccessError(DB.ACCESS)

    def read(self, path, out):
        self.reads.append(path)
        p = self.root / path
        if not p.is_file():
            raise FileNotFoundError(path)
        with open(p, "rb") as f:
            shutil.copyfileobj(f, out)


@pytest.fixture
def share(monkeypatch, tmp_path):
    """volve and volve-raw as small data sets, and a volume holding their files where Equinor's are."""
    sets = [Dataset("volve", "Volve deck", "manual", "volve/eclipse", "Equinor", "Equinor", "there", "a deck", "tests",
                    files=(File("volve/eclipse/VOLVE_2016.DATA", _sha(DECK), len(DECK)),), note="by hand"),
            Dataset("volve-raw", "Volve raw", "manual", "volve/raw", "Equinor", "Equinor", "there", "raw", "tests",
                    files=(File("volve/raw/Geophysical_Interpretations/Wells/picks.csv", _sha(PICKS), len(PICKS)),
                           File("volve/raw/Well_technical_data/EDM.XML/Volve F.edm.xml", _sha(EDM), len(EDM))),
                    note="by hand")]
    for mod in (catalog, S):
        monkeypatch.setattr(mod, "DATASETS", sets)
        monkeypatch.setattr(mod, "BY_NAME", {d.name: d for d in sets})
    vol = tmp_path / "volume"
    for rel, b in ((f"{DB.FOLDERS['volve']}/VOLVE_2016.DATA", DECK),
                   ("Geophysical_Interpretations/Wells/picks.csv", PICKS),
                   ("Well_technical_data/EDM.XML/Volve F.edm.xml", EDM)):
        (vol / rel).parent.mkdir(parents=True, exist_ok=True)
        (vol / rel).write_bytes(b)
    return {"volume": vol, "base": tmp_path / "samples"}


def test_both_data_sets_from_the_share_each_file_checked(share):
    vol = Folder(share["volume"])
    r = S.fetch("volve-raw", share["base"], databricks=vol, say=lambda s: None)
    assert r["status"] == "2 downloaded"
    assert (share["base"] / "volve/raw/Well_technical_data/EDM.XML/Volve F.edm.xml").read_bytes() == EDM
    r = S.fetch("volve", share["base"], databricks=vol, say=lambda s: None)
    assert r["status"] == "1 downloaded" and (share["base"] / "volve/eclipse/VOLVE_2016.DATA").read_bytes() == DECK
    assert f"{DB.FOLDERS['volve']}/VOLVE_2016.DATA" in vol.reads                 # where Equinor keeps the deck
    vol.reads.clear()
    assert S.fetch("volve-raw", share["base"], databricks=vol)["status"] == "2 present" and vol.reads == []
    assert not list(share["base"].rglob("*.part"))


def test_a_file_that_differs_is_refused_by_name_and_the_others_kept(share):
    (share["volume"] / "Geophysical_Interpretations/Wells/picks.csv").write_bytes(PICKS.replace(b"3000", b"3001"))
    with pytest.raises(S.SamplesError, match=r"sha256 differs\), not kept: Geophysical_Interpretations/Wells/picks"):
        S.fetch("volve-raw", share["base"], databricks=Folder(share["volume"]), say=lambda s: None)
    assert not (share["base"] / "volve/raw/Geophysical_Interpretations/Wells/picks.csv").exists()
    assert (share["base"] / "volve/raw/Well_technical_data/EDM.XML/Volve F.edm.xml").read_bytes() == EDM
    assert not list(share["base"].rglob("*.part"))


def test_a_share_that_isnt_there_gives_the_marketplace_step(share):
    with pytest.raises(S.SamplesError, match="Get instant access .*again, if it says installed"):
        S.fetch("volve-raw", share["base"], databricks=Folder(share["volume"], empty=True))
    shutil.rmtree(share["volume"])          # the root answers, but none of the files is there: the same advice
    with pytest.raises(S.SamplesError, match="Volve Data Village"):
        S.fetch("volve", share["base"], databricks=Folder(share["volume"]), say=lambda s: None)


def test_only_the_volve_data_sets_come_from_the_share(tmp_path):
    with pytest.raises(S.SamplesError, match="--databricks is for volve-raw and volve .*not opm-tests"):
        S.fetch("opm-tests", tmp_path, databricks=Folder(tmp_path))


def test_from_and_databricks_together_are_refused(share, tmp_path, monkeypatch):
    monkeypatch.setenv("ARSNT_SAMPLES", str(share["base"]))
    with pytest.raises(SystemExit, match="--from or --databricks, not both"):
        main(["samples", "fetch", "volve", "--databricks", "P", "--from", str(tmp_path)])


def test_the_cli_takes_a_profile(share, monkeypatch, capsys):
    """--databricks <profile> reads the share with that profile's login (a stand-in volume here)."""
    monkeypatch.setenv("ARSNT_SAMPLES", str(share["base"]))
    seen = []
    monkeypatch.setattr(DB, "Volume", lambda profile: seen.append(profile) or Folder(share["volume"]))
    main(["samples", "fetch", "volve", "volve-raw", "--databricks", "Gugun"])
    out = capsys.readouterr().out
    assert seen == ["Gugun", "Gugun"] and "volve: 1 downloaded" in out and "volve-raw: 2 downloaded" in out


def test_a_profile_that_isnt_set_up_says_how(monkeypatch, tmp_path):
    monkeypatch.setattr(DB.shutil, "which", lambda name: "/usr/bin/databricks")
    monkeypatch.setenv("DATABRICKS_CONFIG_FILE", str(tmp_path / "none.cfg"))
    with pytest.raises(DB.AccessError, match="databricks auth login --profile Nobody"):
        DB.Volume("Nobody")
    monkeypatch.setattr(DB.shutil, "which", lambda name: None)
    with pytest.raises(DB.AccessError, match="the Databricks CLI isn't installed"):
        DB.Volume("Nobody")


def test_the_real_data_sets_are_where_equinor_keeps_them():
    """volve's 33 files under the Eclipse model folder, volve-raw's 102 at their own paths (checked on the share
    2026-12-09, #271)."""
    deck, raw = catalog.BY_NAME["volve"], catalog.BY_NAME["volve-raw"]
    assert len(deck.files) == 33 and len(raw.files) == 102
    assert DB.source("volve", "VOLVE_2016.DATA").startswith("Reservoir_Model-Eclipse_model/")
    assert all(not f.path.removeprefix("volve/raw/").startswith("/") for f in raw.files)


class Flaky(Folder):
    """Ends the first read of each file early, as the Files API sometimes does, with no error."""

    def __init__(self, root, cuts=1):
        super().__init__(root)
        self.cuts = cuts

    def read(self, path, out):
        if self.reads.count(path) < self.cuts:
            self.reads.append(path)
            out.write((self.root / path).read_bytes()[:10])
            return
        super().read(path, out)


def test_a_download_cut_short_is_tried_again(share):
    vol = Flaky(share["volume"])
    assert S.fetch("volve-raw", share["base"], databricks=vol, say=lambda s: None)["status"] == "2 downloaded"
    assert (share["base"] / "volve/raw/Well_technical_data/EDM.XML/Volve F.edm.xml").read_bytes() == EDM


def test_a_download_cut_short_every_time_says_so(share):
    with pytest.raises(S.SamplesError, match="cut short 3 times, not kept .*run the fetch again"):
        S.fetch("volve-raw", share["base"], databricks=Flaky(share["volume"], cuts=9), say=lambda s: None)
    assert not list(share["base"].rglob("*.part"))
