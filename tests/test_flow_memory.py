"""OPM Flow isn't started on a grid too big for the memory (#151): the OOM killer would stop Flow and the session."""
import pytest

from arsnt.core.errors import ToolError
from arsnt.geo import grid_import as gi
from arsnt.sim import memory
from tests import grid_samples as gs


def test_needs_and_refusal(monkeypatch):
    monkeypatch.setattr(memory, "available_bytes", lambda: 10_000_000_000)
    memory.check_flow_memory(1_000_000, "The static view", "later")          # 3 GB: fits
    with pytest.raises(ToolError) as e:
        memory.check_flow_memory(4_481_600, "The static view", "Make it elsewhere.")
    assert e.value.code == memory.NOT_ENOUGH_MEMORY
    assert "13.4 GB for 4,481,600 cells" in e.value.message and "10.0 GB" in e.value.message
    monkeypatch.setattr(memory, "available_bytes", lambda: None)            # not Linux: no guard
    memory.check_flow_memory(10**9, "x", "y")


def test_available_memory_is_read():
    assert (memory.available_bytes() or 1) > 0


def test_import_skips_the_static_view_without_starting_flow(cfg, monkeypatch):
    monkeypatch.setattr(memory, "available_bytes", lambda: 1000)
    started = []
    import subprocess
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda a, *k, **kw: started.append(a) or real(a, *k, **kw))
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / "inbox" / "big"), name="TooBig")
    assert r["ok"] and "static_view" not in r
    assert "The static view was not made" in r["static_view_error"] and "arsnt geo view" in r["static_view_error"]
    assert "OPM Flow needs about" in r["spoken_summary"]
    assert not any("flow" in str(a[0]) for a in started if isinstance(a, (list, tuple)))
