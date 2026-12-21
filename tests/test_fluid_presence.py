"""M0A.3a: explicit, phase-aware presence results with exact legacy parity."""
import sqlite3

import pytest

from arsnt.core import db
from arsnt.validators import fluid
from arsnt.validators.fluid_presence import RULES, TABLES, evaluate_presence, read_presence


def header(phases="OIL,GAS,WATER", disgas=1, vapoil=0, vid=7):
    return {"id": vid, "phases": phases, "has_disgas": disgas, "has_vapoil": vapoil}


def by_table(outcomes):
    return {outcome.rule.table: outcome for outcome in outcomes}


def counts(n=0):
    return dict.fromkeys(TABLES, n)


@pytest.mark.parametrize(
    "phases, disgas, vapoil, expected",
    [
        ("OIL,GAS,WATER", 1, 0, {"pvto", "pvdg", "pvtw", "density"}),
        ("OIL,GAS,WATER", 0, 1, {"pvdo", "pvtg", "pvtw", "density"}),
        ("OIL", 1, 0, {"pvto", "density"}),
        ("OIL", 0, 0, {"pvdo", "density"}),
        ("GAS", 0, 1, {"pvtg", "density"}),
        ("GAS", 0, 0, {"pvdg", "density"}),
        ("WATER", 0, 0, {"pvtw", "density"}),
        (" oil , gas ", 0, 1, {"pvdo", "pvtg", "density"}),
    ],
)
@pytest.mark.parametrize("n", [0, 1, 2])
def test_explicit_phase_family_and_count_boundaries(phases, disgas, vapoil, expected, n):
    results = by_table(evaluate_presence(header(phases, disgas, vapoil), counts(n)))
    assert set(results) == TABLES
    for table, result in results.items():
        assert result.version_id == 7
        assert result.row_count == n
        assert result.rule.rule_id == f"fluid.table_presence.{table}"
        assert result.rule.version == 1
        assert result.rule.category == "structural"
        assert result.rule.minimum_rows == 1
        assert result.phases == phases
        assert result.has_disgas == disgas and result.has_vapoil == vapoil
        if table in expected:
            assert result.applicability == "applicable"
            assert result.result == ("pass" if n else "fail")
            assert result.reason == ("table_present" if n else "required_table_empty")
            assert (result.legacy_error is not None) == (n == 0)
        else:
            assert result.applicability == "not_applicable"
            assert result.result == "not_evaluated"
            assert result.reason == (
                "phase_absent" if result.rule.phase not in {p.strip().upper() for p in phases.split(",")}
                else "alternate_pvt_family"
            )
            assert result.legacy_error is None


@pytest.mark.parametrize("declaration", ["", "OIL,STEAM", "OIL,", "NONE"])
def test_unsupported_phase_declaration_does_not_claim_na_or_pass(declaration):
    outcomes = by_table(evaluate_presence(header(declaration), counts(1)))
    for table in TABLES - {"density"}:
        outcome = outcomes[table]
        assert (outcome.applicability, outcome.result, outcome.reason) == (
            "unknown", "not_evaluated", "unsupported_phase_declaration",
        )
    assert outcomes["density"].result == "pass"  # not dependent on the phase declaration


@pytest.mark.parametrize("flag", [2, -1, "yes", 0.5])
def test_nonbinary_phase_flag_is_unknown_but_legacy_projection_is_unchanged(flag):
    outcomes = by_table(evaluate_presence(header("OIL,GAS", flag, flag), counts()))
    for table in ("pvto", "pvdo", "pvtg", "pvdg"):
        assert (outcomes[table].applicability, outcomes[table].result, outcomes[table].reason) == (
            "unknown", "not_evaluated", "invalid_phase_switch",
        )
    assert outcomes["pvto"].legacy_error == "DISGAS is on but PVTO is empty"
    assert outcomes["pvtg"].legacy_error == "gas phase needs PVTG"
    assert outcomes["pvdo"].legacy_error is None
    assert outcomes["pvdg"].legacy_error is None


def test_inactive_phase_needs_no_switch_to_prove_na():
    outcomes = by_table(evaluate_presence(header("WATER", 2, -1), counts()))
    assert outcomes["pvto"].reason == outcomes["pvtg"].reason == "phase_absent"
    assert outcomes["pvtw"].result == "fail"


@pytest.mark.parametrize("invalid", [-1, None, True, 1.0, "1"])
def test_invalid_count_is_refused(invalid):
    with pytest.raises(ValueError, match="nonnegative integers"):
        evaluate_presence(header(), {**counts(), "pvto": invalid})


def test_missing_or_unknown_count_and_missing_header_are_refused():
    missing = counts()
    del missing["pvto"]
    with pytest.raises(ValueError, match="exactly the six"):
        evaluate_presence(header(), missing)
    with pytest.raises(ValueError, match="exactly the six"):
        evaluate_presence(header(), {**counts(), "unknown": 0})
    with pytest.raises(KeyError):
        evaluate_presence({}, counts())


@pytest.fixture
def con(cfg):
    with db.connect(cfg.database) as connection:
        connection.execute("INSERT INTO fluid_models(name) VALUES('Presence fixture')")
        yield connection
    connection.close()


def insert_version(con, phases, disgas, vapoil):
    return con.execute(
        "INSERT INTO fluid_model_versions(fluid_model_id, unit_system, phases, has_disgas, has_vapoil) "
        "VALUES(1, 'METRIC', ?, ?, ?)", (phases, disgas, vapoil),
    ).lastrowid


def populate(con, vid, table):
    # Presence alone requires one row. Other validator rules (e.g. PVDG
    # minimum size or PVTO top undersaturated branch) remain independent.
    values = {
        "pvto": (1, 10, 100, 1.2, 1.1, 1),
        "pvdo": (1, 100, 1.2, 1.1),
        "pvdg": (1, 100, 0.01, 0.02),
        "pvtg": (1, 100, 0.01, 0.01, 0.02, 1),
        "pvtw": (1, 100, 1.02, 0.00004, 0.5, 0),
        "density": (1, 850, 1020, 0.9),
    }[table]
    placeholders = ",".join("?" for _ in range(len(values) + 1))
    con.execute(f"INSERT INTO {table} VALUES({placeholders})", (vid, *values))


@pytest.mark.parametrize(
    "phases, disgas, vapoil, messages",
    [
        ("OIL,GAS,WATER", 1, 0, ["DISGAS is on but PVTO is empty", "gas phase needs PVDG",
                                "water phase needs PVTW", "DENSITY is empty"]),
        ("OIL,GAS,WATER", 0, 1, ["dead oil needs PVDO", "gas phase needs PVTG",
                                "water phase needs PVTW", "DENSITY is empty"]),
        ("OIL,STEAM", 2, 0, ["DISGAS is on but PVTO is empty", "DENSITY is empty"]),
        ("WATER", 0, 2, ["water phase needs PVTW", "DENSITY is empty"]),
        ("", 1, 1, ["DENSITY is empty"]),
    ],
)
def test_real_sqlite_legacy_errors_exact_messages_order_and_shape(con, phases, disgas, vapoil, messages):
    vid = insert_version(con, phases, disgas, vapoil)
    legacy = [{"rule": "required", "severity": "error", "message": m} for m in messages]
    assert fluid.validate(con, vid) == legacy
    assert [o.legacy_error for o in read_presence(con, vid) if o.legacy_error] == messages


def test_real_sqlite_read_is_scoped_to_version_and_does_not_write(con):
    first = insert_version(con, "OIL,GAS,WATER", 1, 0)
    second = insert_version(con, "OIL,GAS,WATER", 0, 1)
    for table in ("pvto", "pvdg", "pvtw", "density"):
        populate(con, first, table)
    for table in ("pvdo", "pvtg", "density"):
        populate(con, second, table)
    before = con.total_changes
    a, b = by_table(read_presence(con, first)), by_table(read_presence(con, second))
    assert {table for table, o in a.items() if o.result == "pass"} == {"pvto", "pvdg", "pvtw", "density"}
    assert {table for table, o in b.items() if o.result == "pass"} == {"pvdo", "pvtg", "density"}
    assert b["pvtw"].row_count == 0 and b["pvtw"].result == "fail"
    assert a["pvdo"].row_count == 0 and a["pvdo"].reason == "alternate_pvt_family"
    assert con.total_changes == before
    assert fluid.validate(con, second) == [
        {"rule": "required", "severity": "error", "message": "water phase needs PVTW"},
        {"rule": "table_size", "severity": "error", "message": "PVDO needs at least 2 rows",
         "where": "PVDO region 1"},
    ]
    # A present table is not a passing full model.
    assert a["pvto"].result == "pass"
    assert any(i["rule"] == "pvto_undersat_top" for i in fluid.validate(con, first))
    assert any(i["rule"] == "table_size" for i in fluid.validate(con, first))


def test_unknown_version_and_unavailable_read_do_not_return_observations(con):
    with pytest.raises(LookupError, match="fluid version 123 not found"):
        read_presence(con, 123)
    assert fluid.validate(con, 123) == [
        {"rule": "exists", "severity": "error", "message": "fluid version 123 not found"},
    ]
    # Use a separate, schema-less DB to verify read errors do not become zeros.
    with sqlite3.connect(":memory:") as empty:
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            read_presence(empty, 123)


def test_rule_ids_are_unique_and_stable():
    assert tuple(rule.rule_id for rule in RULES) == (
        "fluid.table_presence.pvto", "fluid.table_presence.pvdo", "fluid.table_presence.pvtg",
        "fluid.table_presence.pvdg", "fluid.table_presence.pvtw", "fluid.table_presence.density",
    )


def test_existing_submission_gate_and_explicit_import_exception_are_unchanged(con, qc_file, tmp_path):
    from arsnt.core import files, models
    from arsnt.core.errors import ToolError, VALIDATION_FAILED

    report = files.register_file(con, qc_file, "qc_report")
    built = insert_version(con, "WATER", 0, 0)
    with pytest.raises(ToolError) as error:
        models.submit_for_review(con, "fluid", built, report, accept_validator_errors=True)
    assert error.value.code == VALIDATION_FAILED
    assert models.header(con, "fluid", built)["status"] == "draft"

    source = tmp_path / "source.DATA"
    source.write_text("-- Synthetic source for checking the legacy import exception only\n")
    source_id = files.register_file(con, source, "deck")
    imported = con.execute(
        "INSERT INTO fluid_model_versions(fluid_model_id,unit_system,phases,origin,source_deck_file_id) "
        "VALUES(1,'METRIC','WATER','imported',?)", (source_id,),
    ).lastrowid
    with pytest.raises(ToolError) as error:
        models.submit_for_review(con, "fluid", imported, report)
    assert error.value.code == VALIDATION_FAILED
    submitted = models.submit_for_review(
        con, "fluid", imported, report, accept_validator_errors=True,
    )
    assert submitted["status"] == "qc_ready"
    assert submitted["qc_json"]["validator"]["accepted_as_imported"]
    assert [e["message"] for e in submitted["qc_json"]["validator"]["error_list"]] == [
        "water phase needs PVTW", "DENSITY is empty",
    ]
