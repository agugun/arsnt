"""A version's QC output is its own (#379): names alike after the slug ('Field A', 'Field_A') no longer share a folder
or a report, a version made before keeps its folder, and a decision on a report changed since submission is refused."""
import shutil
from pathlib import Path

from arsnt.core import db, models
from arsnt.notebooks import runner
from arsnt.servers.data_server import DataService, wrap
from tests import spe1_models as sm


def _report(cfg, vid) -> Path:
    con = db.connect(cfg.database)
    fid = models.header(con, "fluid", vid)["qc_report_file_id"]
    return Path(con.execute("SELECT path FROM files WHERE id = ?", (fid,)).fetchone()[0]), fid


def test_names_alike_after_the_slug_keep_their_own_qc(cfg):
    a = sm.build_fluid(cfg, name="Field A")["version_id"]
    b = sm.build_fluid(cfg, name="Field_A")["version_id"]          # QC after a's: it overwrote a's report before
    (ra, fa), (rb, _) = _report(cfg, a), _report(cfg, b)
    assert ra != rb and ra.is_file() and rb.is_file()
    models.check_qc_report(db.connect(cfg.database), fa)              # a's report is still what was submitted
    r = wrap(DataService("reviewer", cfg), "approve")(kind="fluid", version_id=a, qc_report_file_id=fa)
    assert r["ok"], r
    fa_dir = runner.qc_dir(cfg.file_store, "Field A", 1, "fluid", version_id=a)
    fb_dir = runner.qc_dir(cfg.file_store, "Field_A", 1, "fluid", version_id=b)
    assert fa_dir != fb_dir and fa_dir.name == f"fluid_Field_A_v1_id{a}"


def test_a_version_made_before_keeps_its_folder(cfg):
    """A 1.1 workspace's version: its QC in <kind>_<model>_v<N>, found while its summary says it is that version's;
    another model whose name slugs alike isn't given it."""
    from arsnt.fluid.review_views import load_version
    vid = sm.build_fluid(cfg, name="Old Oil")["version_id"]
    new = runner.qc_dir(cfg.file_store, "Old Oil", 1, "fluid", version_id=vid)
    old = new.with_name("fluid_Old_Oil_v1")
    shutil.move(new, old)                                             # as 1.1 laid it out
    assert runner.qc_dir(cfg.file_store, "Old Oil", 1, "fluid", version_id=vid) == old
    con = db.connect(cfg.database)
    assert load_version(cfg, con, vid)["findings"], "the review workbench reads its findings"
    inv = wrap(DataService("fluid", cfg), "create_investigation_notebook")(version_id=vid, purpose="check Psat")
    assert inv["ok"] and Path(inv["path"]).parent.parent == old, inv
    other = sm.build_fluid(cfg, name="Old_Oil")["version_id"]         # v1 of another model: not the old folder
    assert runner.qc_dir(cfg.file_store, "Old_Oil", 1, "fluid", version_id=other).name == f"fluid_Old_Oil_v1_id{other}"
    assert runner.qc_dir(cfg.file_store, "Old Oil", 1, "fluid", version_id=vid) == old


def test_a_decision_on_a_report_changed_since_submission_is_refused(cfg):
    rv = DataService("reviewer", cfg)
    approvals = lambda: rv.con.execute("SELECT COUNT(*) FROM approvals").fetchone()[0]  # noqa: E731
    vid = sm.build_fluid(cfg, name="Changed")["version_id"]
    path, fid = _report(cfg, vid)
    path.write_text("<html>another model's report</html>")
    for tool, kw in (("approve", {}), ("reject", {"comment": "Psat high"})):
        r = wrap(rv, tool)(kind="fluid", version_id=vid, qc_report_file_id=fid, **kw)
        assert not r["ok"] and "has changed since it was submitted" in r["message"], r
        assert "returns the version to draft, runs QC again and resubmits" in r["message"]
        assert "nothing was recorded" in r["message"]
    path.unlink()
    r = wrap(rv, "approve")(kind="fluid", version_id=vid, qc_report_file_id=fid)
    assert not r["ok"] and "is no longer on disk" in r["message"], r
    assert approvals() == 0 and models.header(rv.con, "fluid", vid)["status"] == "qc_ready"
