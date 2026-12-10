"""A deck whose include file is missing (#304): refused with the file's name. OPM's default ends the process, so a
regression here would end the test process too: the read runs in one of its own."""
import subprocess
import sys
from pathlib import Path

import pytest

from arsnt.core import db, studies

DECK = "RUNSPEC\nDIMENS\n 1 1 1 /\nOIL\nWATER\nMETRIC\nINCLUDE\n 'INCLUDE/GONE.INC' /\n"

READ = """
import sys
from arsnt.core import config
from arsnt.servers.data_server import DataService, wrap
svc = DataService("data", config.load(sys.argv[1]))
for check_only in (True, False):
    print(wrap(svc, "load_deck_data")(name="GONE", deck_path="T.DATA", check_only=check_only))
print(wrap(svc, "study_status")(name="GONE")["ok"], "still alive")
"""


def test_the_server_refuses_it_and_keeps_running(cfg, tmp_path):
    pytest.importorskip("opm.io")
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "GONE", "a deck with a missing include")
    folder = con.execute("SELECT folder FROM studies WHERE name = 'GONE'").fetchone()[0]
    inbox = Path(folder) / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "T.DATA").write_text(DECK)
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    r = subprocess.run([sys.executable, "-c", READ, str(toml)], capture_output=True, text=True, timeout=120)
    out = r.stdout.splitlines()
    assert r.returncode == 0 and out[-1] == "True still alive", r.stdout + r.stderr
    for refused in out[-3:-1]:
        assert "IMPORT_UNSUPPORTED" in refused and "T.DATA includes INCLUDE/GONE.INC, which isn't there" in refused
