"""The rock dataset reports the res version's stored ROCK record selector (#487): in the revision, the pore-volume
record selection and the ROCKNUM evidence, and in the stored-source fingerprint (format v2). Evidence only."""
import json
import pytest

from arsnt.contract import COMMANDS
from arsnt.validators import rock_qc_dataset as dataset
from arsnt.validators.rock_qc_dataset import read_rock_qc_dataset
from tests.test_rock_endpoints import con, insert, swof, version  # noqa: F401  (con is a fixture)


def _version(con, name, selector=None):
    vid = version(con, name)
    if selector:
        con.execute("UPDATE res_model_versions SET rock_selector = ? WHERE id = ?", (selector, vid))
    swof(con, vid)
    insert(con, vid, "rock", region=1, p_ref=200.0, cr=1e-4)
    insert(con, vid, "rock", region=2, p_ref=250.0, cr=5e-5)
    return vid


def _read(con, vid):
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    return ds


@pytest.mark.parametrize("selector, built, label", [
    ("PVTNUM", "PVTNUM: ARSNT writes no ROCKOPTS", "do not label ROCK records as ROCKNUM regions"),
    ("ROCKNUM", "ROCKNUM: ARSNT writes the ROCKNUM array, ROCKOPTS before ROCK and TABDIMS item 13",
     "record n is ROCKNUM region n"),
])
def test_the_stored_selector_is_reported(con, selector, built, label):
    ds = _read(con, _version(con, "S" + selector, selector if selector == "ROCKNUM" else None))
    assert ds["revision"]["rock_selector"] == selector
    s = ds["rock_pore_volume"]["record_selection"]
    assert (s["res_version_basis"], s["stored_selector"]) == ("stored_selector", selector)
    assert s["arsnt_built_decks"].startswith(built) and label in s["note"]
    assert s["default_selector"] == "PVTNUM" and s["opm_rule"].startswith("ROCKOPTS item 3 selects")
    ev = ds["rocknum_rock_evidence"]
    assert ev["rock_selector"] == selector and ev["rule"] is None
    assert ("#485" in ev["note"]) == (selector == "ROCKNUM")


def test_the_scope_gap_is_narrowed(con):
    gaps = _read(con, _version(con, "G"))["scope_gaps"]
    assert "deck_rockopts_may_override_stored_selector" in gaps
    assert "rock_record_selector_not_determined" not in gaps


def test_the_fingerprint_covers_the_selector(con):
    a, b = _version(con, "FA"), _version(con, "FB", "ROCKNUM")
    fa, fb = _read(con, a)["stored_source_fingerprint"], _read(con, b)["stored_source_fingerprint"]
    assert fa["format"] == fb["format"] == "arsnt.rock_qc_source.v2" and "rock_selector" in dataset.FINGERPRINT_HEADER
    # the same rows on another version differ by id anyway: compare one version before and after its selector
    con.execute("UPDATE res_model_versions SET rock_selector = 'ROCKNUM' WHERE id = ?", (a,))
    assert _read(con, a)["stored_source_fingerprint"]["sha256"] != fa["sha256"]
    con.execute("UPDATE res_model_versions SET rock_selector = 'PVTNUM' WHERE id = ?", (a,))
    assert _read(con, a)["stored_source_fingerprint"] == fa
    con.execute("UPDATE res_models SET name = 'RENAMED' WHERE id = (SELECT res_model_id FROM res_model_versions "
                "WHERE id = ?)", (a,))                    # a rename still leaves it unchanged
    assert _read(con, a)["stored_source_fingerprint"] == fa


def test_an_unknown_selector_is_refused(con):
    vid = _version(con, "U")
    header, props, tables = dataset._capture(con, vid)
    with pytest.raises(ValueError, match="unknown stored rock_selector 'SATNUM'"):
        dataset.build({**header, "rock_selector": "SATNUM"}, props, tables)


def test_no_new_outcome_and_the_contract_keys_are_unchanged(con):
    ds = _read(con, _version(con, "K", "ROCKNUM"))
    assert list(ds) == COMMANDS["res qc-data"]["json"]
    assert not any("selector" in o["rule_id"] for o in ds["outcomes"])
    assert [r["state"] for r in ds["rock_pore_volume"]["records"]] == ["applied", "applied"]


def test_the_transport_carries_the_selector(cfg, con, tmp_path, capsys):
    from tests.test_rock_qc_contract import _command
    vid = _version(con, "T", "ROCKNUM")
    con.commit()
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0, err
    ds = json.loads(out)
    assert ds == json.loads(json.dumps(read_rock_qc_dataset(con, vid)))       # the in-process reader's dataset
    assert ds["revision"]["rock_selector"] == "ROCKNUM" == ds["rock_pore_volume"]["record_selection"]["stored_selector"]
