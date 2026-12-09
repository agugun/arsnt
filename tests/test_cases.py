"""Case folders (#267): each test case's input, ready to copy into a study's inbox. The deck's include files followed,
the manifest's provenance and sha256, the README's words for reverse-engineered input; with the sample data here,
every case folder built, the Norne one the sample study's inbox, and a copied folder giving the case's numbers."""
import csv
import shutil
from pathlib import Path

import pytest

from arsnt import samples as S
from arsnt.samples import cases as C


def test_deck_files_follow_includes_and_paths(tmp_path):
    (tmp_path / "include").mkdir()
    (tmp_path / "include/PERM.inc").write_text("PERMX\n 1 /\n")
    (tmp_path / "TOPS.INC").write_text("TOPS\n 1 /\nINCLUDE\n 'include/PERM.inc' /\n")
    (tmp_path / "unused.inc").write_text("")
    (tmp_path / "D.DATA").write_text("RUNSPEC\nPATHS\n 'INC' 'include' /\n/\nGRID\n-- INCLUDE\n-- 'unused.inc' /\n"
                                     "INCLUDE\n\n  TOPS.INC /\nINCLUDE\n '$INC/PERM.inc' /\nEND\n")
    assert [p.relative_to(tmp_path).as_posix() for p in C.deck_files(tmp_path / "D.DATA")] == [
        "D.DATA", "TOPS.INC", "include/PERM.inc"]


def test_a_case_folder_says_where_each_file_comes_from(tmp_path, monkeypatch):
    """The manifest has each file's provenance, source, licence and sha256; reverse-engineered input is said in
    words; a changed or added file is found."""
    src = tmp_path / "src.DATA"
    src.write_text("RUNSPEC\n")

    def files(base, case):
        (case / "inbox").mkdir(parents=True)
        (case / "inbox/geo.json").write_text("{}")
        return [C.Entry("inbox/X.DATA", src), C.Entry("inbox/geo.json", None, "reverse-engineered", how="from a deck")]
    toy = C.Case("toy", "A toy", ["TC-99"], [], [C.Study("TOY", '--requirement "x"', C.RAW_STEPS)], "it loads",
                 files)
    monkeypatch.setitem(C.BY_KEY, "toy", toy)
    r = C.build("toy", tmp_path / "out", tmp_path)
    folder = Path(r["folder"])
    rows = list(csv.DictReader(open(folder / "MANIFEST.csv")))
    assert [x["file"] for x in rows] == ["inbox/X.DATA", "inbox/geo.json"]
    assert list(rows[0]) == C.COLUMNS and rows[1]["provenance"] == "reverse-engineered"
    assert rows[0]["sha256"] == S.sha256(src) and rows[0]["licence"].startswith("ODbL")
    text = (folder / "README.md").read_text()
    assert "reverse-engineered from a simulation deck, not measured data" in text
    assert "arsnt study init TOY" in text and 'cp -r inbox/. "$ARSWS_STUDIES/TOY/inbox/"' in text
    assert "Volve's data may not be sold" not in text                  # only OPM's here
    assert C.check(folder) == []
    (folder / "inbox/geo.json").write_text('{"edited": 1}')
    (folder / "inbox/extra.csv").write_text("x")
    assert sorted(C.check(folder)) == ["inbox/extra.csv: not in MANIFEST.csv", "inbox/geo.json: changed or missing"]


def test_every_case_names_a_verify_case_and_its_data():
    from arsnt import verify
    from arsnt.samples.catalog import BY_NAME
    assert [c.key for c in C.CASES] == ["spe1", "spe3", "spe9", "spe10", "norne", "volve-geo", "volve-wells",
                                        "files", "volve-whole"]
    for c in C.CASES:
        assert c.verify and all(v in verify.BY_ID for v in c.verify), c.key
        assert c.needs and all(n in BY_NAME for n in c.needs), c.key
        assert c.studies and c.result, c.key
    assert "REVERSE-ENGINEERED" in " ".join(C.BY_KEY["volve-whole"].notes)


def _have(*names):
    return not any(S.missing(n) for n in names)


@pytest.mark.skipif(not _have("opm-tests"), reason="needs the sample data: arsnt samples fetch opm-tests")
def test_the_deck_case_folders_and_the_norne_sample_study(tmp_path):
    """Built from the sample data: each file as the manifest says; Norne's inbox is the sample study's (one
    definition)."""
    from arsnt.samples.studies import fill_inbox
    for key in ("spe1", "spe3", "spe9", "spe10", "norne"):
        r = C.build(key, tmp_path / "cases")
        assert C.check(Path(r["folder"])) == [], key
        assert r["provenance"]["original"] == r["files"], key            # OPM's decks: every file as it came
    fill_inbox("norne", tmp_path / "study")
    study = {p.relative_to(tmp_path / "study/inbox").as_posix() for p in (tmp_path / "study/inbox").rglob("*")
             if p.is_file()}
    folder = {p.relative_to(tmp_path / "cases/norne/inbox").as_posix()
              for p in (tmp_path / "cases/norne/inbox").rglob("*") if p.is_file()}
    assert study == folder and "NORNE_ATW2013.DATA" in folder
    spe10 = (tmp_path / "cases/spe10/MANIFEST.csv").read_text()
    assert "inbox/include/SPE10-MOD02-PERM.inc" in spe10                 # through PATHS '$SPE10'


@pytest.mark.skipif(not _have("opm-tests"), reason="needs the sample data: arsnt samples fetch opm-tests")
def test_a_copied_case_folder_gives_the_cases_numbers(tmp_path, monkeypatch):
    """SPE3-ECL runs from its case folder (its inbox copied into the study's): Flow's oil at the end against
    Eclipse's (the folder's reference/) as verify's reference says, and the run PASSes."""
    import json

    from arsnt import verify
    monkeypatch.delenv("ARSNT_CONFIG", raising=False)
    rep = verify.run(["SPE3-ECL"], tmp_path / "out", quiet=True, keep=True)
    case = rep["cases"][0]
    assert case["status"] == "PASS", json.dumps(case)[:800]
    got = {m["key"]: m for m in case["checks"] if m.get("key")}
    assert got["fopt_diff_pct"]["ok"] and abs(got["fopt_diff_pct"]["value"]) < 0.5
    assert list((tmp_path / "out").rglob("cases/spe3/inbox/SPE3CASE1.DATA"))


@pytest.mark.skipif(not _have("volve-raw", "volve", "opm-tests"),
                    reason="needs Volve's data: arsnt samples fetch volve volve-raw --from <folder>")
def test_the_volve_case_folders(tmp_path):
    """The Volve folders: the verify cases' own files (one list each); TC-08's deck-made input marked
    reverse-engineered, the raw files it changed marked derived."""
    from arsnt.verify import tc04_geo, tc05_wells
    for key in ("volve-geo", "volve-wells", "files", "volve-whole"):
        r = C.build(key, tmp_path / "cases")
        assert C.check(Path(r["folder"])) == [], key
    rows = {r["file"]: r for r in csv.DictReader(open(tmp_path / "cases/volve-whole/MANIFEST.csv"))}
    assert {f for f, r in rows.items() if r["provenance"] == "reverse-engineered"} == {
        "inbox/geo.json", "inbox/wells from the deck.csv", "inbox/perforations from the deck.csv"}
    assert rows["inbox/Production_data/Volve production data.xlsx"]["provenance"] == "derived"
    assert all("Equinor" in r["licence"] for r in rows.values())
    assert "REVERSE-ENGINEERED" in (tmp_path / "cases/volve-whole/README.md").read_text()
    geo = {r["file"] for r in csv.DictReader(open(tmp_path / "cases/volve-geo/MANIFEST.csv"))}
    assert {f"GEO_INPUTS/inbox/{f}" for f in tc04_geo.inbox()} <= geo and "VOLVE_GEO/inbox/geo.json" in geo
    wells = {r["file"] for r in csv.DictReader(open(tmp_path / "cases/volve-wells/MANIFEST.csv"))}
    assert wells == {f"inbox/{f}" for f in tc05_wells.INBOX}
    shutil.rmtree(tmp_path / "cases")
