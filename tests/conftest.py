import os
from pathlib import Path

import pytest

from arsnt.core import config as cfgmod
from arsnt.core import db
from arsnt.core.config import Config


def pytest_addoption(parser):
    parser.addoption("--real-qc", action="store_true",
                     help="run every QC notebook for real, not only in tests marked qc (tests/qc_stand_in.py)")


def pytest_configure(config):
    from tests import hello_template
    hello_template.REAL_QC = bool(config.getoption("--real-qc"))


@pytest.fixture(autouse=True)
def _qc_stand_in(request, monkeypatch):
    """The QC notebook's stand-in (tests/qc_stand_in.py), unless the test is marked qc or the run has --real-qc."""
    if request.config.getoption("--real-qc") or request.node.get_closest_marker("qc"):
        return
    from arsnt.notebooks import runner
    from tests.qc_stand_in import stand_in_run_qc
    monkeypatch.setattr(runner, "run_qc", stand_in_run_qc)


@pytest.fixture(autouse=True)
def _no_default_workspace(monkeypatch):
    """Tests never fall back to the user's real workspace (cwd or ~/.config/arsnt/arsnt.toml): a config is
    passed explicitly, or comes from ARSNT_CONFIG set by the test."""
    monkeypatch.setattr(cfgmod, "DEFAULT_PATHS", [Path(os.environ.get("ARSNT_CONFIG", ""))])


@pytest.fixture(scope="session", autouse=True)
def _hello_template_root(tmp_path_factory):
    """Where the hello template is built once for the run (tests/hello_template.py): with pytest-xdist, the folder
    every worker shares, so one worker builds it and the others copy it."""
    from tests import hello_template
    base = tmp_path_factory.getbasetemp()
    hello_template.set_root(base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base)


@pytest.fixture
def cfg(tmp_path):
    # history matching: 2 cases at once, 1 Flow thread each. The suite already runs a test per CPU, and the test decks
    # are tiny: the default (cores / 2 x 2 threads) oversubscribes the CPUs and slows every test (#88)
    # and no memory or disk headroom asked of it: tmp_path is on /tmp, often a tmpfs the suite's own files fill, and
    # a batch that can't start a case waits (#354)
    c = Config(database=tmp_path / "opm.db", file_store=tmp_path / "files", hm_threads=1, hm_parallel=2,
               hm_min_free_mb=0, hm_min_free_disk_mb=0)
    db.init_db(c.database)
    for sub in ("inbox", "qc"):
        (c.file_store / sub).mkdir(parents=True, exist_ok=True)
    return c


@pytest.fixture
def hello_deck(cfg):
    """The hello deck: its four demo models approved and its initial state accepted, as a person would."""
    pytest.importorskip("opm.simulators")
    from arsnt.deck.init_review import accept, state
    from tests.hello_template import clone
    deck = clone(cfg)["deck_id"]                 # built once per run, copied for this test
    con = db.connect(cfg.database)
    if state(con, deck) == "waiting":
        accept(cfg, con, deck, "tester")
    return deck


@pytest.fixture
def hello_run(cfg, hello_deck):
    """A finished run of the hello deck (through the run agent's server)."""
    from arsnt.servers.sim_server import SimService
    from arsnt.servers.sim_server import wrap as swrap
    sim = SimService(cfg)
    a = swrap(sim, "run_simulation")(deck_id=hello_deck)
    assert a["ok"], a
    done = swrap(sim, "wait")(run_id=a["run_id"], timeout_s=300)
    assert done["ok"], done
    return a["run_id"]


@pytest.fixture
def qc_file(cfg):
    p = cfg.file_store / "qc" / "report.html"
    p.write_text("<html>qc</html>")
    return p


# A small, physically consistent black-oil fluid (METRIC)
PVTO = [
    # rs, p, bo, mu, sat
    (20, 50, 1.10, 1.20, 1), (20, 150, 1.09, 1.30, 0),
    (60, 120, 1.20, 0.90, 1), (60, 250, 1.18, 1.00, 0),
    (100, 200, 1.30, 0.70, 1), (100, 300, 1.28, 0.75, 0), (100, 400, 1.26, 0.80, 0),
]
PVDG = [(50, 0.025, 0.013), (150, 0.008, 0.016), (300, 0.0045, 0.022), (400, 0.0038, 0.025)]


def fluid_rows():
    return {
        "pvto": [dict(rs=r, pressure=p, bo=b, mu_o=m, is_saturated=s) for r, p, b, m, s in PVTO],
        "pvdg": [dict(pressure=p, bg=b, mu_g=m) for p, b, m in PVDG],
        "pvtw": [dict(p_ref=200, bw=1.02, cw=4.5e-5, mu_w=0.4)],
        "density": [dict(oil=850, water=1020, gas=0.9)],
    }
