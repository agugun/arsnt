"""A file in an inbox folder named after one of the study's wells is that well's (#128): '31_2-5' is 31/2-5, found by
study_files(well=...); a numbered folder that names no well is a warning, and its files are kept without one."""
import pandas as pd


def test_files_in_a_well_folder_are_that_well_s(cfg):
    from arsnt.servers.data_server import DataService, wrap
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = call("deck", "init_study", name="FileWell", requirement="files by well")["study"]["folder"]
    pd.DataFrame([["31/2-5", "APPRAISAL", 523507.71, 6737535.76, 32.0]],
                 columns=["Wellbore", "Purpose", "Easting", "Northing", "KB (m)"]).to_csv(f"{folder}/inbox/wells.csv",
                                                                                         index=False)
    jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 16
    for rel in ("31_2-5/210_07_1547-1549m.jpg", "31_2-5/core 15/210_15.jpg", "31 2-6/other.jpg", "reports/r.pdf"):
        p = __import__("pathlib").Path(folder, "inbox", rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(jpg if rel.endswith(".jpg") else b"%PDF-1.4\n")
    call("data", "start_task", name="FileWell")
    m = call("data", "load_study_data", name="FileWell")
    by = {f["original"]: f["well_name"] for f in call("geo", "study_files", name="FileWell")["files"]}
    assert by["31_2-5/210_07_1547-1549m.jpg"] == "31/2-5" and by["31_2-5/core 15/210_15.jpg"] == "31/2-5"
    assert by["31 2-6/other.jpg"] is None and by["reports/r.pdf"] is None
    assert {f["original"] for f in call("geo", "study_files", name="FileWell", well="31/2-5")["files"]} == {
        "31_2-5/210_07_1547-1549m.jpg", "31_2-5/core 15/210_15.jpg"}
    said = [i["message"] for i in m["issues"] if i["modeler"] == "data" and "names no well" in i["message"]]
    assert said == ["inbox folder 31 2-6 names no well of the study (wells, tops, logs): its files are kept without a "
                    "well"], said
