"""Landmark EDM XML (Volve's well technical data, #192): wellbores as wells with wellhead and KB, their definitive
ACTUAL surveys as x, y, TVDSS stations, in metres (EDM keeps feet)."""
import pandas as pd
import pytest

from arsnt.core import db, studies
from arsnt.data import edm
from arsnt.data.load import load

FT = 0.3048
EDM = """<?xml version="1.0" standalone="no"?>
<?DataServices DB_Major_Version=14;DB_Version=EDM 5000.14.0 (14.00.00.000);expandPoint=CD_SITE;?>
<export>
<TOPLEVEL>
<CD_PROJECT project_id="P" geo_system_id="UTM" geo_zone_id="UTM-31N" geo_datum_id="ED50" project_name="SLEIPNER" />
<CD_WELL well_id="W1" site_id="S" well_common_name="F-12" well_legal_name="NO 15/9-F-12"
   geo_offset_east="1427333.0" geo_offset_north="21255141.0" />
<CD_DATUM datum_id="D0" well_id="W1" datum_elevation="100.0" is_default="N" />
<CD_DATUM datum_id="D1" well_id="W1" datum_elevation="180.1181102355" is_default="Y" />
<CD_WELLBORE well_id="W1" wellbore_id="B1" wellbore_name="F-12" well_legal_name="NO 15/9-F-12" />
<CD_WELLBORE well_id="W1" wellbore_id="B2" wellbore_name="Relief well 508m West" />
<CD_DEFINITIVE_SURVEY_HEADER well_id="W1" wellbore_id="B1" def_survey_header_id="H_PLAN" phase="PLAN" />
<CD_DEFINITIVE_SURVEY_HEADER well_id="W1" wellbore_id="B1" def_survey_header_id="H_ACT" phase="ACTUAL"
   is_definitive="Y" effective_date="{ts '2007-11-01 00:00:00'}" />
<CD_DEFINITIVE_SURVEY_STATION def_survey_header_id="H_ACT" md="298.556430445" tvd="298.556430445"
   offset_east="0.0" offset_north="0.0" inclination="0.0" azimuth="0.0" />
<CD_DEFINITIVE_SURVEY_STATION def_survey_header_id="H_ACT" md="10000.0" tvd="9000.0"
   offset_east="1000.0" offset_north="-500.0" inclination="30.0" azimuth="120.0" />
<CD_DEFINITIVE_SURVEY_STATION def_survey_header_id="H_PLAN" md="10000.0" tvd="9500.0"
   offset_east="0.0" offset_north="0.0" inclination="10.0" azimuth="0.0" />
<CD_ASSEMBLY assembly_id="A1" />
</TOPLEVEL>
</export>
"""


def test_read_edm(tmp_path):
    p = tmp_path / "Volve F.edm.xml"
    p.write_text(EDM)
    assert edm.is_edm(p)
    r = edm.read_edm(p)
    assert r["crs"] == "ED50 UTM UTM-31N" and r["counts"] == {"casing and string assemblies": 1}
    w = r["wells"].iloc[0]
    assert list(r["wells"]["well_name"]) == ["15/9-F-12"]                    # the legal name, without NO
    assert w["x"] == pytest.approx(1427333.0 * FT, abs=0.01) and w["kb"] == pytest.approx(54.9, abs=0.01)
    s = r["surveys"]
    assert len(s) == 2 and s["md"].tolist() == pytest.approx([91.0, 3048.0], abs=0.01)      # ACTUAL, not PLAN
    assert s["tvd"].iloc[-1] == pytest.approx(9000 * FT - 54.9, abs=0.01)                  # TVDSS
    assert s["x"].iloc[-1] - w["x"] == pytest.approx(304.8, abs=0.01)
    assert s["y"].iloc[-1] - w["y"] == pytest.approx(-152.4, abs=0.01)
    assert any("Relief well 508m West" in n for n in r["notes"])


def test_loaded_as_wells_and_surveys(cfg):
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "EDM", "EDM")
    (cfg.studies_dir / "EDM" / "inbox" / "Volve F.edm.xml").write_text(EDM)
    m = load(con, "EDM")
    w = pd.read_sql("SELECT well_name, x, y, kb FROM data_wells", con)
    s = pd.read_sql("SELECT well_name, md, x, y, tvd, inc, azi FROM data_surveys ORDER BY md", con)
    assert w["well_name"].tolist() == ["15/9-F-12"] and len(s) == 2 and s["inc"].tolist() == [0.0, 30.0]
    msgs = " ".join(i["message"] for i in m["issues"])
    assert "Relief well 508m West" in msgs and "also holds 1 casing and string assemblies: not used yet" in msgs, msgs
    assert "Volve F.edm.xml" not in m["unrecognised"]
