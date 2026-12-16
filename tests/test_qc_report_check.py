"""A version is submitted with a QC report the reviewer can open (#338): a registered file of another kind, a report
no longer on disk, or one whose bytes changed since it was registered is refused, saying what to do."""
import pytest

from arsnt.core import db, models
from arsnt.servers.data_server import DataService, wrap
from tests.test_data_server import build_fluid

AGAIN = "run the QC notebook again (run_qc_notebook) and submit the report it returns"


@pytest.fixture
def draft(cfg):
    fl = DataService("fluid", cfg)
    return fl, build_fluid(fl)


def _submit(fl, vid, fid):
    return wrap(fl, "submit_for_review")(kind="fluid", version_id=vid, qc_report_file_id=fid)


def _status(cfg, vid):
    return models.header(db.connect(cfg.database), "fluid", vid)["status"]


def test_a_file_of_another_kind_is_refused(cfg, draft):
    fl, vid = draft
    lab = cfg.file_store / "inbox" / "lab.xlsx"
    lab.write_bytes(b"a lab report")
    fid = wrap(fl, "register_file")(path=str(lab), kind="lab_report")["file_id"]
    r = _submit(fl, vid, fid)
    assert not r["ok"] and r["code"] == "INVALID_INPUT", r
    assert "(lab.xlsx) is a lab_report, not a QC report" in r["message"] and AGAIN in r["message"]
    assert _status(cfg, vid) == "draft"


def test_a_report_no_longer_on_disk_is_refused(cfg, draft, qc_file):
    fl, vid = draft
    fid = wrap(fl, "register_file")(path=str(qc_file), kind="qc_report")["file_id"]
    qc_file.unlink()
    r = _submit(fl, vid, fid)
    assert not r["ok"] and r["code"] == "NOT_FOUND" and "no longer on disk" in r["message"] and AGAIN in r["message"]
    assert _status(cfg, vid) == "draft"


def test_a_report_changed_since_it_was_registered_is_refused(cfg, draft, qc_file):
    fl, vid = draft
    fid = wrap(fl, "register_file")(path=str(qc_file), kind="qc_report")["file_id"]
    qc_file.write_text("<html>another model's report</html>")      # overwritten under the same path
    r = _submit(fl, vid, fid)
    assert not r["ok"] and "has changed since it was registered" in r["message"] and AGAIN in r["message"]
    assert _status(cfg, vid) == "draft"


def test_no_report_or_an_unknown_one_is_refused(cfg, draft):
    fl, vid = draft
    r = _submit(fl, vid, None)
    assert not r["ok"] and "QC report file" in r["message"] and AGAIN in r["message"]
    r = _submit(fl, vid, 999)
    assert not r["ok"] and "QC report file 999 is not registered" in r["message"]
    assert _status(cfg, vid) == "draft"


def test_the_report_as_registered_is_taken(cfg, draft, qc_file):
    fl, vid = draft
    fid = wrap(fl, "register_file")(path=str(qc_file), kind="qc_report")["file_id"]
    assert _submit(fl, vid, fid)["ok"] and _status(cfg, vid) == "qc_ready"
