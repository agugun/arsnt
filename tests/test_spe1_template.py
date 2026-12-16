"""The SPE1 study the suite starts from (tests/spe1_template.py, #356)."""
import hashlib
import json
from pathlib import Path

from arsnt.core import db
from arsnt.deck import init_review as ir
from tests import spe1_template as S


def test_the_deck_is_opms_as_recorded():
    """The deck in tests/data is the one the SPE1 sample study fetches (tests/data/spe1/NOTICE.md)."""
    assert hashlib.sha256(S.DECK.read_bytes()).hexdigest() == S.DECK_SHA256
    from arsnt import samples
    cases = json.loads((Path(samples.__file__).parent / "cases.json").read_text())   # the package's, as installed
    assert S.DECK_SHA256 in json.dumps(cases)
    assert "Open Database" in S.DECK.read_text().splitlines()[0]


def test_the_study_waits_for_its_initial_state(cfg, spe1):
    con = db.connect(cfg.database)
    assert spe1["study"] == "SPE1" and spe1["init_review"] == "waiting"
    assert ir.state(con, spe1["deck_id"]) == "waiting"
    for kind, vid in spe1["models"].items():
        table = {"well": "well_model_versions"}.get(kind, f"{kind}_model_versions")
        assert con.execute(f"SELECT status FROM {table} WHERE id = ?", (vid,)).fetchone()[0] == "approved", kind
    assert spe1["init_view"]["in_place"]["FOIP"] > 0
    assert str(cfg.file_store) in spe1["path"]                # the copy's own deck, not the template's


def test_the_deck_runs_once_accepted(cfg, spe1_run):
    con = db.connect(cfg.database)
    r = con.execute("SELECT status, smspec_path FROM runs WHERE id = ?", (spe1_run,)).fetchone()
    assert r["status"] == "stored" and r["smspec_path"]          # its results stored
