"""A table whose column names carry units is read (#123): "Oil (Sm3)", "Gas [Sm3]", "oil_sm3" match on the name alone
and the unit is kept with the source; "Month" is a date and "Days on" producing time (x 24 h). A table no role takes is
reported with the columns it lacked."""
import pandas as pd

from arsnt.data.load import _role, _well_table, canonical
from tests.study_start import start_study

NORNE = ["Wellbore", "Month", "Oil (Sm3)", "Water (Sm3)", "Gas (Sm3)", "Water injected (Sm3)", "Gas injected (Sm3)",
         "Days on"]


def test_names_with_units_match_and_keep_the_unit():
    c = canonical(pd.DataFrame(columns=NORNE))
    assert list(c.columns) == ["well_name", "date", "oil", "water", "gas", "water_inj", "gas_inj", "days_on"]
    assert c.attrs["units"] == {k: "Sm3" for k in ("oil", "water", "gas", "water_inj", "gas_inj")}
    assert _role(c) == "history"
    assert list(canonical(pd.DataFrame(columns=["WELL", "Gas [Sm3]", "oil_sm3", "MD_m", "TVD_m", "oil_rate"])).columns) \
        == ["well_name", "gas", "oil", "md", "tvd", "oil_rate"]        # oil taken once: oil_rate stays as it is


def test_days_on_becomes_hours():
    df = _well_table("history", canonical(pd.DataFrame([["B-1H", "2006-01-01", 100.0, 0, 0, 0, 0, 20]], columns=NORNE)))
    assert df["hours"].iloc[0] == 480.0 and df["date"].iloc[0] == "2006-01-01"


def test_a_study_loads_the_table_and_says_what_another_lacks(cfg, tmp_path):
    from arsnt.core import db
    from arsnt.servers.data_server import DataService, wrap
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = start_study(cfg, name="Units", requirement="units in column names")["study"]["folder"]
    pd.DataFrame([["B-1H", "PRODUCER", "OIL", 1, 1], ["C-1H", "INJECTOR", "WATER", 2, 2]],
                 columns=["Well", "Type", "Phase", "I", "J"]).to_csv(f"{folder}/inbox/wells.csv", index=False)
    pd.DataFrame([["B-1H", "2006-01-01", 100.0, 5.0, 9000.0, 0, 0, 31], ["C-1H", "2006-01-01", 0, 0, 0, 800.0, 0, 30]],
                 columns=NORNE).to_csv(f"{folder}/inbox/monthly.csv", index=False)
    pd.DataFrame([["B-1H", 0.3]], columns=["Wellbore", "Porosity"]).to_csv(f"{folder}/inbox/notes.csv", index=False)
    call("data", "start_task", name="Units")
    m = call("data", "load_study_data", name="Units")
    con = db.connect(cfg.database)
    rows = con.execute("SELECT well_name, oil, water_inj, hours FROM data_production ORDER BY well_name").fetchall()
    assert [tuple(r) for r in rows] == [("B-1H", 100.0, 0.0, 744.0), ("C-1H", 0.0, 800.0, 720.0)]
    assert any("units: oil Sm3" in s for s in m["datasets"]["history"]["sources"]), m["datasets"]["history"]
    said = [i["message"] for i in m["issues"] if i["item"] == "not recognised"]
    assert len(said) == 1 and said[0].startswith("notes.csv: not recognised as a table (columns Wellbore, Porosity)")
    assert "which needs" in said[0], said
