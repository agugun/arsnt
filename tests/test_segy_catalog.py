"""SEG-Y is inspected with segyio, part of arsnt's geo extra (#129): a file catalogues with its traces, samples and
sample interval; one segyio can't read, or no segyio, is still catalogued, and a warning says why."""
import sys

import numpy as np
import pytest
from tests.study_start import start_study

segyio = pytest.importorskip("segyio")


def test_a_segy_catalogues_with_its_inspection_or_says_why_not(cfg, tmp_path):
    from arsnt.servers.data_server import DataService, wrap
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = start_study(cfg, name="Segy", requirement="SEG-Y catalog")["study"]["folder"]
    segyio.tools.from_array(f"{folder}/inbox/line.sgy", np.zeros((12, 250), dtype=np.float32), dt=2000)
    open(f"{folder}/inbox/broken.sgy", "wb").write(b"\x00" * 1000)
    call("data", "start_task", name="Segy")
    m = call("data", "load_study_data", name="Segy")
    by = {f["original"]: f for f in call("geo", "study_files", name="Segy", category="seismic")["files"]}
    assert by["line.sgy"]["meta"] == {"traces": 12, "samples": 250, "sample_interval_ms": 2.0}
    assert by["broken.sgy"]["meta"] is None
    said = [i["message"] for i in m["issues"] if i["item"] == "broken.sgy"]
    assert len(said) == 1 and said[0].startswith("broken.sgy: not inspected, catalogued as it came (segyio can't read")


def test_without_segyio_the_inspector_says_how_to_get_it(monkeypatch, tmp_path):
    from arsnt.data.formats import segy_inspect
    monkeypatch.setitem(sys.modules, "segyio", None)
    with pytest.raises(RuntimeError, match=r"segyio isn't installed \(it comes with arsnt's geo extra"):
        segy_inspect(tmp_path / "x.sgy")


def test_segyio_is_in_the_geo_extra():
    import tomllib
    from pathlib import Path
    extras = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["optional-dependencies"]
    assert "segyio" in extras["geo"]
