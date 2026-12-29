"""Black-oil direct-import renderer + OPM Flow verification tests (#658)."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import shutil

import pytest

from arsnt.core import files as core_files, models
from arsnt.deck import render
from arsnt.deck.importer import import_deck
from arsnt.fluid import acceptance_preflight
from arsnt.fluid.blackoil_profile_verification import (
    PROFILE_SCHEMA,
    VERIFICATION_SCHEMA,
    assess_direct_import_profile,
    run_flow_init_comparison,
)
from tests.test_fluid_qc_dataset import connection, insert  # noqa: F401


def _metric_deck(*, water: bool = True, ntpvt: int = 1, init_curve: str = "RSVD") -> str:
    phases = "OIL\nWATER\nGAS\nDISGAS\n" if water else "OIL\nGAS\nDISGAS\n"
    pvto_r1 = """-- Rs(sm3/sm3) P(bar) Bo(rm3/sm3) mu(cP)
 20.0   50.0  1.10  1.80 /
 80.0  150.0  1.22  1.20
       250.0  1.19  1.30
       400.0  1.15  1.45 /
 160.0 260.0  1.38  0.85
       400.0  1.33  0.98 /
/"""
    pvto_r2 = """-- Region 2 slightly heavier oil
 15.0   50.0  1.08  2.10 /
 65.0  150.0  1.18  1.40
       250.0  1.15  1.52
       400.0  1.12  1.68 /
 130.0 260.0  1.32  1.00
       400.0  1.28  1.12 /
/"""
    pvdg_r1 = """ 50.0   0.0220  0.014
 150.0  0.0075  0.017
 260.0  0.0046  0.021
 400.0  0.0033  0.026 /"""
    pvdg_r2 = """ 50.0   0.0230  0.015
 150.0  0.0079  0.018
 260.0  0.0049  0.022
 400.0  0.0035  0.027 /"""

    pvto = pvto_r1 + ("\n" + pvto_r2 if ntpvt == 2 else "")
    pvdg = pvdg_r1 + ("\n" + pvdg_r2 if ntpvt == 2 else "")
    pvtw = ""
    if water:
        pvtw = "PVTW\n 200.0 1.02 4.5E-5 0.50 0.0 /\n"
        if ntpvt == 2:
            pvtw += " 200.0 1.01 4.2E-5 0.55 0.0 /\n"
    density = "DENSITY\n 820.0 1010.0 0.85 /\n"
    if ntpvt == 2:
        density += " 860.0 1025.0 0.90 /\n"
    rock = "ROCK\n 200.0 4.0E-5 /\n" + (" 200.0 4.0E-5 /\n" if ntpvt == 2 else "")

    if water:
        sat = """SWOF
 0.20 0.00 1.00 0.0
 0.50 0.25 0.30 0.0
 1.00 1.00 0.00 0.0 /
SGOF
 0.00 0.00 1.00 0.0
 0.30 0.25 0.30 0.0
 0.70 0.85 0.00 0.0
 0.80 1.00 0.00 0.0 /"""
    else:
        sat = """SGFN
 0.00 0.00 0.0
 0.40 0.35 0.0
 1.00 1.00 0.0 /
SOF2
 0.00 0.00
 0.60 0.35
 1.00 1.00 /"""

    pvtnum = "1 2 1 2" if ntpvt == 2 else "4*1"
    if init_curve == "RSVD":
        equil = "EQUIL\n 2000.0 220.0 2050.0 0.0 1980.0 0.0 1 0 0 /\n"
        curve = "RSVD\n 1950.0 95.0\n 2100.0 95.0 /\n"
    else:
        equil = "EQUIL\n 2000.0 220.0 2050.0 0.0 1980.0 0.0 1 0 0 /\n"
        curve = "PBVD\n 1950.0 180.0\n 2100.0 180.0 /\n"

    summary = "FOIP\nFGIP\nFWIP\nFOIPL\nFGIPG\nFGIPL\nFPR\n" if water else "FOIP\nFGIP\nFOIPL\nFGIPG\nFGIPL\nFPR\n"

    return f"""RUNSPEC
TITLE
 Black-oil direct-import verification fixture (METRIC)
DIMENS
 2 1 2 /
{phases}METRIC
TABDIMS
 1 {ntpvt} 20 20 1 20 /
EQLDIMS
 1 100 20 1 20 /
START
 1 'JAN' 2026 /
UNIFOUT

GRID
DX
 4*100.0 /
DY
 4*100.0 /
DZ
 4*10.0 /
TOPS
 2*2000.0 /
PORO
 4*0.20 /
PERMX
 4*100.0 /
PERMY
 4*100.0 /
PERMZ
 4*10.0 /
INIT

PROPS
PVTO
{pvto}
PVDG
{pvdg}
{pvtw}{density}{rock}{sat}

REGIONS
PVTNUM
 {pvtnum} /
SATNUM
 4*1 /
EQLNUM
 4*1 /

SOLUTION
{equil}{curve}
SUMMARY
{summary}
SCHEDULE
TSTEP
 1.0 /
END
"""


def _field_deck() -> str:
    return """RUNSPEC
TITLE
 Black-oil direct-import verification fixture (FIELD)
DIMENS
 2 1 2 /
OIL
WATER
GAS
DISGAS
FIELD
TABDIMS
 1 1 20 20 1 20 /
EQLDIMS
 1 100 20 1 20 /
START
 1 'JAN' 2026 /
UNIFOUT

GRID
DX
 4*300.0 /
DY
 4*300.0 /
DZ
 4*30.0 /
TOPS
 2*6500.0 /
PORO
 4*0.20 /
PERMX
 4*100.0 /
PERMY
 4*100.0 /
PERMZ
 4*10.0 /
INIT

PROPS
PVTO
 0.15  700.0  1.10  1.80 /
 0.50 2200.0  1.22  1.20
      3500.0  1.19  1.30
      5500.0  1.15  1.45 /
 1.00 3800.0  1.38  0.85
      5500.0  1.33  0.98 /
/
PVDG
  700.0  4.20  0.014
 2200.0  1.45  0.017
 3800.0  0.90  0.021
 5500.0  0.65  0.026 /
PVTW
 3000.0 1.02 3.0E-6 0.50 0.0 /
DENSITY
 51.0 63.0 0.053 /
ROCK
 3000.0 3.0E-6 /
SWOF
 0.20 0.00 1.00 0.0
 0.50 0.25 0.30 0.0
 1.00 1.00 0.00 0.0 /
SGOF
 0.00 0.00 1.00 0.0
 0.30 0.25 0.30 0.0
 0.70 0.85 0.00 0.0
 0.80 1.00 0.00 0.0 /

REGIONS
PVTNUM
 4*1 /
SATNUM
 4*1 /
EQLNUM
 4*1 /

SOLUTION
EQUIL
 6500.0 3200.0 6700.0 0.0 6450.0 0.0 1 0 0 /
RSVD
 6400.0 0.60
 6800.0 0.60 /

SUMMARY
FOIP
FGIP
FWIP
FOIPL
FGIPG
FGIPL
FPR

SCHEDULE
TSTEP
 1.0 /
END
"""


def _import_store_and_render(con, deck_text: str, tmp_path: Path, name: str):
    src_deck = tmp_path / f"{name}.DATA"
    src_deck.write_text(deck_text, encoding="utf-8")
    imp_out = tmp_path / f"{name}_imp"
    imp_out.mkdir()
    imp = import_deck(src_deck, imp_out)

    # Store imported fluid, geo, res, well rows into real SQLite (matching import_pipeline._make_all)
    fv = models.create_version(con, "fluid", f"{name}_FLUID", imp["fluid"]["header"], origin="imported")["version_id"]
    for t, rows in imp["fluid"]["tables"].items():
        if rows:
            models.write_tables(con, "fluid", fv, t, rows)

    g = imp["geo"]
    gh = dict(g["header"])
    if gh.get("grid_file"):
        gh["grid_file_id"] = core_files.register_file(con, gh.pop("grid_file"), "grid")
    gprops = []
    for p in g["props"]:
        if "file" in p:
            gprops.append({"keyword": p["keyword"], "file_id": core_files.register_file(con, p["file"], "property")})
        else:
            gprops.append({"keyword": p["keyword"], "const_value": p["const_value"]})
    gv = models.create_version(con, "geo", f"{name}_GEO", gh, origin="imported")["version_id"]
    for t, rows in {**g["tables"], "geo_properties": gprops}.items():
        if rows:
            models.write_tables(con, "geo", gv, t, rows)

    r = imp["res"]
    rprops = []
    for p in r["props"]:
        if "file" in p:
            rprops.append({"keyword": p["keyword"], "file_id": core_files.register_file(con, p["file"], "property")})
        else:
            rprops.append({"keyword": p["keyword"], "const_value": p["const_value"]})
    res_header = {**r["header"], "geo_version_id": gv}
    rv = models.create_version(con, "res", f"{name}_RES", res_header, origin="imported")["version_id"]
    for t, rows in {**r["tables"], "res_properties": rprops}.items():
        if rows:
            models.write_tables(con, "res", rv, t, rows)

    wv = models.create_version(con, "well", f"{name}_WELL", {**imp["well"]["header"], "geo_version_id": gv}, origin="imported")["version_id"]
    for t, rows in imp["well"]["tables"].items():
        if rows:
            models.write_tables(con, "well", wv, t, rows)

    fluid = models.get_model(con, "fluid", fv)
    geo = render.combine(models.get_model(con, "geo", gv), models.get_model(con, "res", rv))
    well = models.get_model(con, "well", wv)
    spec = {**imp["spec"], "name": f"{name}_RENDERED"}
    file_map = {
        row["id"]: str(Path(row["path"]).resolve())
        for row in con.execute("SELECT id, path FROM files").fetchall()
    }
    rendered = render.render(spec, fluid, geo, well, file_map)
    return src_deck, fluid, rendered


@pytest.mark.parametrize(
    "case_id,deck_text,expected_unit,expected_water,expected_ntpvt,expected_rsvd,expected_pbvd",
    [
        ("metric_3phase_rsvd", _metric_deck(water=True, ntpvt=1, init_curve="RSVD"), "METRIC", True, 1, True, False),
        ("field_3phase_rsvd", _field_deck(), "FIELD", True, 1, True, False),
        ("metric_2phase_pbvd", _metric_deck(water=False, ntpvt=1, init_curve="PBVD"), "METRIC", False, 1, False, True),
        ("metric_3phase_ntpvt2", _metric_deck(water=True, ntpvt=2, init_curve="RSVD"), "METRIC", True, 2, True, False),
    ],
)
def test_direct_import_blackoil_renderer_matches_opm_flow(
    connection,
    tmp_path,
    case_id,
    deck_text,
    expected_unit,
    expected_water,
    expected_ntpvt,
    expected_rsvd,
    expected_pbvd,
):
    src_deck, fluid, rendered = _import_store_and_render(connection, deck_text, tmp_path, case_id)

    profile = assess_direct_import_profile(fluid)
    assert profile["schema"] == PROFILE_SCHEMA
    assert profile["in_profile"] is True, profile["blockers"]
    assert profile["unit_system"] == expected_unit
    assert profile["has_water"] is expected_water
    assert profile["ntpvt"] == expected_ntpvt
    assert profile["has_rsvd"] is expected_rsvd
    assert profile["has_pbvd"] is expected_pbvd
    assert profile["engineering_acceptance"] == "not_evaluated"

    if not shutil.which("flow"):
        pytest.skip("OPM Flow binary not available in this environment")

    result = run_flow_init_comparison(src_deck, rendered, tmp_path / f"{case_id}_flow")
    assert result["schema"] == VERIFICATION_SCHEMA
    assert result["status"] == "verified", result
    assert result["source_exit_code"] == 0
    assert result["rendered_exit_code"] == 0
    assert result["engineering_acceptance"] == "not_evaluated"
    assert {"FOIP", "FGIP", "FPR"} <= set(result["metrics"])
    if expected_water:
        assert "FWIP" in result["metrics"]
    for key, comp in result["metrics"].items():
        assert comp["within_tolerance"] is True, f"{case_id} {key}: {comp}"


def _valid_imported_fluid(con, *, water: bool = True, ntpvt: int = 1, origin: str = "imported") -> dict:
    phases = "OIL,WATER,GAS" if water else "OIL,GAS"
    vid = models.create_version(
        con,
        "fluid",
        f"neg-{origin}",
        {
            "unit_system": "METRIC",
            "phases": phases,
            "has_disgas": 1,
            "has_vapoil": 0,
            "model_type": "black_oil",
        },
        origin=origin,
    )["version_id"]
    for reg in range(1, ntpvt + 1):
        insert(con, vid, "pvto", pvtnum=reg, rs=20, pressure=100, bo=1.2, mu_o=1.3, is_saturated=1)
        insert(con, vid, "pvto", pvtnum=reg, rs=20, pressure=200, bo=1.18, mu_o=1.4, is_saturated=0)
        insert(con, vid, "pvdg", pvtnum=reg, pressure=100, bg=0.02, mu_g=0.02)
        insert(con, vid, "density", pvtnum=reg, oil=850, water=1020, gas=0.9)
        if water:
            insert(con, vid, "pvtw", pvtnum=reg, p_ref=100, bw=1.0, mu_w=0.5, cw=4e-5, viscosibility=0.0)
    return models.get_model(con, "fluid", vid)


def test_out_of_profile_cases_are_explicitly_blocked(connection):
    # 1. Built origin is not direct-import profile
    built = _valid_imported_fluid(connection, origin="built")
    p_built = assess_direct_import_profile(built)
    assert p_built["in_profile"] is False
    assert "origin_not_imported" in p_built["blockers"]

    # 2. Populated alternate family (PVDO / PVTG) blocks rather than silently dropping
    base = _valid_imported_fluid(connection, water=True, ntpvt=1)
    with_pvdo = deepcopy(base)
    with_pvdo["tables"]["pvdo"] = [{"pvtnum": 1, "pressure": 100.0, "bo": 1.1, "mu_o": 1.0}]
    assert "alternate_table_populated:pvdo" in assess_direct_import_profile(with_pvdo)["blockers"]

    with_pvtg = deepcopy(base)
    with_pvtg["tables"]["pvtg"] = [{"pvtnum": 1, "pressure": 100.0, "rv": 0.01, "bg": 0.02, "mu_g": 0.02, "is_saturated": 1}]
    assert "alternate_table_populated:pvtg" in assess_direct_import_profile(with_pvtg)["blockers"]

    # 3. VAPOIL / dry-dead oil (DISGAS=0) blocked
    vapoil = deepcopy(base)
    vapoil["header"]["has_vapoil"] = 1
    assert "vapoil_not_supported" in assess_direct_import_profile(vapoil)["blockers"]

    dead_oil = deepcopy(base)
    dead_oil["header"]["has_disgas"] = 0
    assert "disgas_not_enabled" in assess_direct_import_profile(dead_oil)["blockers"]

    # 4. Undeclared WATER with populated PVTW blocked; declared WATER missing PVTW blocked
    no_water = _valid_imported_fluid(connection, water=False)
    no_water["tables"]["pvtw"] = [{"pvtnum": 1, "p_ref": 100.0, "bw": 1.0, "mu_w": 0.5, "cw": 4e-5, "viscosibility": 0.0}]
    assert "undeclared_phase_table_populated:pvtw" in assess_direct_import_profile(no_water)["blockers"]

    missing_pvtw = deepcopy(base)
    missing_pvtw["tables"]["pvtw"] = []
    assert "missing_required_table:pvtw" in assess_direct_import_profile(missing_pvtw)["blockers"]

    # 5. Incomplete multi-region coverage (PVTO has region 2, PVDG only has region 1)
    two_reg = _valid_imported_fluid(connection, water=True, ntpvt=2)
    two_reg["tables"]["pvdg"] = [r for r in two_reg["tables"]["pvdg"] if r["pvtnum"] == 1]
    assert "incomplete_region_coverage:pvdg" in assess_direct_import_profile(two_reg)["blockers"]

    # 6. Conflicting RSVD and PBVD simultaneously
    both_init = deepcopy(base)
    both_init["tables"]["rsvd"] = [{"eqlnum": 1, "depth": 2000.0, "rs": 80.0}]
    both_init["tables"]["pbvd"] = [{"eqlnum": 1, "depth": 2000.0, "pb": 150.0}]
    assert "conflicting_rsvd_and_pbvd" in assess_direct_import_profile(both_init)["blockers"]


def test_flow_unavailable_reports_explicit_skipped_and_acceptance_stays_locked(tmp_path):
    src = tmp_path / "dummy.DATA"
    src.write_text("RUNSPEC\n", encoding="utf-8")
    out = run_flow_init_comparison(src, "RUNSPEC\n", tmp_path / "run", flow_bin="nonexistent-opm-flow-binary")
    assert out["status"] == "skipped"
    assert out["reason"] == "opm_flow_unavailable"
    assert out["engineering_acceptance"] == "not_evaluated"
    assert acceptance_preflight.FluidAcceptancePreflight.__dataclass_fields__["acceptance_enabled"].default is False
    assert acceptance_preflight.FluidAcceptancePreflight.__dataclass_fields__["engineering_acceptance"].default == "not_evaluated"
