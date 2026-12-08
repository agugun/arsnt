"""A file in an inbox folder named after one of the study's wells is that well's (#128): '15_9-F-5' is 15/9-F-5, found by
study_files(well=...); a numbered folder that names no well is a warning, and its files are kept without one."""
import pandas as pd
from tests.study_start import start_study


def test_files_in_a_well_folder_are_that_well_s(cfg):
    from arsnt.servers.data_server import DataService, wrap
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = start_study(cfg, name="FileWell", requirement="files by well")["study"]["folder"]
    pd.DataFrame([["15/9-F-5", "APPRAISAL", 523507.71, 6737535.76, 32.0]],
                 columns=["Wellbore", "Purpose", "Easting", "Northing", "KB (m)"]).to_csv(f"{folder}/inbox/wells.csv",
                                                                                         index=False)
    jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 16
    for rel in ("15_9-F-5/210_07_1547-1549m.jpg", "15_9-F-5/core 15/210_15.jpg", "15 9-F-6/other.jpg", "reports/r.pdf"):
        p = __import__("pathlib").Path(folder, "inbox", rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(jpg if rel.endswith(".jpg") else b"%PDF-1.4\n")
    call("data", "start_task", name="FileWell")
    m = call("data", "load_study_data", name="FileWell")
    by = {f["original"]: f["well_name"] for f in call("geo", "study_files", name="FileWell")["files"]}
    assert by["15_9-F-5/210_07_1547-1549m.jpg"] == "15/9-F-5" and by["15_9-F-5/core 15/210_15.jpg"] == "15/9-F-5"
    assert by["15 9-F-6/other.jpg"] is None and by["reports/r.pdf"] is None
    assert {f["original"] for f in call("geo", "study_files", name="FileWell", well="15/9-F-5")["files"]} == {
        "15_9-F-5/210_07_1547-1549m.jpg", "15_9-F-5/core 15/210_15.jpg"}
    said = [i["message"] for i in m["issues"] if i["modeler"] == "data" and "names no well" in i["message"]]
    assert said == ["inbox folder 15 9-F-6 names no well of the study (wells, tops, logs): its files are kept without a "
                    "well"], said


def test_vsp_data_is_its_well_s_not_a_log(cfg):
    """Volve's Seismic/VSP/15_9_F_15A_VSP: its LAS is borehole seismic of 15/9-F-15 A, not a log the geo modeler needs,
    and its checkshot and listing .ASC files are filed (#193)."""
    import lasio
    import numpy as np
    from arsnt.servers.data_server import DataService, wrap
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = start_study(cfg, name="VSP", requirement="VSP files")["study"]["folder"]
    inbox = __import__("pathlib").Path(folder, "inbox")
    pd.DataFrame([["15/9-F-15 A", 435000.0, 6478000.0, 54.0], ["15/9-F-1", 435100.0, 6478100.0, 54.0]],
                 columns=["Wellbore", "Easting", "Northing", "KB (m)"]).to_csv(inbox / "wells.csv", index=False)
    vsp = inbox / "Seismic" / "VSP" / "15_9_F_15A_VSP" / "VSPNI_COMPUTED"
    vsp.mkdir(parents=True)
    las = lasio.LASFile()
    las.well.WELL.value = "15/9-F-15A"
    las.append_curve("DEPT", np.arange(1000.0, 1010.0), unit="M")
    las.append_curve("TWT", np.arange(10.0), unit="MS")
    las.write(str(vsp / "VSPNI_COMPUTED_VSPCS.LAS"))
    (vsp / "VSPNI_COMPUTED_INF.ASC").write_text("VSP info\n")
    (inbox / "Seismic" / "VSP" / "Checkshots").mkdir()
    (inbox / "Seismic" / "VSP" / "Checkshots" / "checkshot_15_9_F_1.ASC").write_text("MD TWT\n100 90\n")
    call("data", "start_task", name="VSP")
    m = call("data", "load_study_data", name="VSP")
    files = {f["original"]: f for f in call("geo", "study_files", name="VSP")["files"]}
    las_f = files["Seismic/VSP/15_9_F_15A_VSP/VSPNI_COMPUTED/VSPNI_COMPUTED_VSPCS.LAS"]
    assert las_f["well_name"] == "15/9-F-15 A" and las_f["category"] == "seismic" and las_f["format"] == "vsp_las"
    assert files["Seismic/VSP/15_9_F_15A_VSP/VSPNI_COMPUTED/VSPNI_COMPUTED_INF.ASC"]["well_name"] == "15/9-F-15 A"
    assert files["Seismic/VSP/Checkshots/checkshot_15_9_F_1.ASC"]["category"] == "well_data"
    msgs = [i["message"] for i in m["issues"]]
    assert not [x for x in msgs if "porosity" in x and "15/9-F-15" in x], msgs
    assert not [x for x in msgs if "names no well" in x and "15_9_F_15A" in x], msgs
    assert m["unrecognised"] == [] or not [u for u in m["unrecognised"] if u.lower().endswith(".asc")]
