"""Test-only fluid draft compute/persist boundary (#685).

Synthetic tables, actual Core validator/model functions, disposable databases.
No real solver, OS isolation, production route, submission or approval.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

# The child loads only the fixture checkout, not caller-selected modules.
if __name__ == "__main__" and sys.argv[1:] == ["--fixture-compute"]:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arsnt.core import db, models
from arsnt.core.errors import ToolError


_LIMIT = 65536
_HEADER = {"unit_system": "METRIC", "phases": "OIL,WATER,GAS",
           "model_type": "black_oil", "has_disgas": 1, "has_vapoil": 0}
_COLUMNS = {
    "pvto": ("rs", "pressure", "bo", "mu_o", "is_saturated"),
    "pvdg": ("pressure", "bg", "mu_g"),
    "pvtw": ("p_ref", "bw", "cw", "mu_w"),
    "density": ("oil", "water", "gas"),
}


class DraftRefused(ValueError):
    pass


def _synthetic_tables():
    # Not NeqSim output: small finite test vectors for the real legacy validator.
    return {
        "pvto": [dict(rs=r, pressure=p, bo=b, mu_o=m, is_saturated=s)
                 for r, p, b, m, s in ((20, 50, 1.10, 1.20, 1), (20, 150, 1.09, 1.30, 0),
                                       (60, 120, 1.20, .90, 1), (60, 250, 1.18, 1.00, 0),
                                       (100, 200, 1.30, .70, 1), (100, 300, 1.28, .80, 0),
                                       (100, 400, 1.26, .90, 0))],
        "pvdg": [dict(pressure=p, bg=b, mu_g=m) for p, b, m in
                 ((50, .025, .013), (150, .008, .016), (300, .0045, .022), (400, .0038, .025))],
        "pvtw": [dict(p_ref=200, bw=1.02, cw=4.5e-5, mu_w=.4)],
        "density": [dict(oil=850, water=1020, gas=.9)],
    }


def _encode(tables):
    return json.dumps({"format": "synthetic-fluid-draft-v1", "tables": tables},
                      sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise DraftRefused("duplicate key")
        out[k] = v
    return out


def _nonfinite(_):
    raise DraftRefused("nonfinite literal")


def _decode(raw):
    if type(raw) is not bytes or not raw or len(raw) > _LIMIT:
        raise DraftRefused("proposal byte bound")
    try:
        obj = json.loads(raw.decode("ascii"), object_pairs_hook=_unique, parse_constant=_nonfinite)
    except (ValueError, RecursionError) as exc:
        raise DraftRefused("invalid proposal") from exc
    if type(obj) is not dict or set(obj) != {"format", "tables"} or obj["format"] != "synthetic-fluid-draft-v1":
        raise DraftRefused("unsupported proposal fields")
    tables = obj["tables"]
    if type(tables) is not dict or set(tables) != set(_COLUMNS):
        raise DraftRefused("unexpected table set")
    for table, columns in _COLUMNS.items():
        rows = tables[table]
        if type(rows) is not list or not 1 <= len(rows) <= 32:
            raise DraftRefused("row bound")
        for row in rows:
            if type(row) is not dict or set(row) != set(columns):
                raise DraftRefused("unexpected row columns")
            for col, val in row.items():
                if col == "is_saturated":
                    if type(val) is not int or val not in (0, 1):
                        raise DraftRefused("bad saturation marker")
                elif type(val) not in (int, float) or abs(val) > 1e12 or not math.isfinite(val):
                    raise DraftRefused("invalid numeric field")
    return tables


def _write_draft(con, tables):
    # No caller-provided header, model ID, source path, status or QC result.
    vid = models.create_version(con, "fluid", "synthetic split draft", _HEADER)["version_id"]
    for table in _COLUMNS:
        models.write_tables(con, "fluid", vid, table, tables[table])
    return vid


def _validate_in_scratch(tables):
    # Independent real validator on the exact admitted values, not an agent
    # supplied success flag. All temporary files owned by this fixture only.
    with TemporaryDirectory(prefix="arsnt-compute-scratch-") as td:
        path = Path(td) / "scratch.sqlite"
        db.init_db(path)
        con = db.connect(path)
        try:
            vid = _write_draft(con, tables)
            val = models.run_validator(con, "fluid", vid)
            if not val["passed"]:
                raise DraftRefused("Core validator refused draft")
        finally:
            con.close()


def _admit(con, raw):
    tables = _decode(raw)
    # Prevalidate all rows in independent scratch before touching the
    # candidate writer database; this is not an approved-policy/QC gate.
    try:
        _validate_in_scratch(tables)
    except ToolError as exc:
        raise DraftRefused("Core scratch write refused") from exc
    vid = _write_draft(con, tables)
    val = models.run_validator(con, "fluid", vid)
    if not val["passed"]:
        raise DraftRefused("writer validator refused draft; remains draft")
    return vid


def _compute():
    # Synthetic worker: tests real deterministic validation in its own
    # scratch workspace. No candidate writer path or connection is passed.
    tables = _synthetic_tables()
    _validate_in_scratch(tables)
    sys.stdout.buffer.write(_encode(tables))


class TestFluidComputePersistenceSplit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="arsnt-split-writer-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "writer.sqlite"
        db.init_db(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)

    def _assert_never_accepted(self):
        for table in ("approvals", "decks", "init_reviews", "studies"):
            self.assertEqual(self.con.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
        self.assertEqual(self.con.execute(
            "SELECT count(*) FROM fluid_model_versions WHERE status<>'draft'").fetchone()[0], 0)

    def _assert_empty(self):
        self.assertEqual(self.con.execute("SELECT count(*) FROM fluid_model_versions").fetchone()[0], 0)
        self.assertEqual(self.con.execute("SELECT count(*) FROM fluid_models").fetchone()[0], 0)
        self._assert_never_accepted()

    def test_worker_computes_in_scratch_then_core_persists_draft(self):
        before = self.path.read_bytes()
        with TemporaryDirectory(prefix="arsnt-split-worker-") as cwd:
            worker = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--fixture-compute"],
                                    cwd=cwd, env={"PATH": os.defpath, "LANG": "C.UTF-8"},
                                    stdin=subprocess.DEVNULL, close_fds=True, capture_output=True, timeout=15)
            self.assertEqual(worker.returncode, 0, worker.stderr)
            self.assertEqual(list(Path(cwd).iterdir()), [])
        self.assertEqual(self.path.read_bytes(), before)
        self._assert_empty()
        vid = _admit(self.con, worker.stdout)
        self.assertEqual(models.header(self.con, "fluid", vid)["status"], "draft")
        self.assertTrue(models.run_validator(self.con, "fluid", vid)["passed"])
        for table, rows in _synthetic_tables().items():
            recorded = self.con.execute("SELECT count(*) FROM " + table + " WHERE version_id=?", (vid,)).fetchone()[0]
            self.assertEqual(recorded, len(rows))
        self._assert_never_accepted()

    def test_untrusted_authority_paths_and_status_are_not_admitted(self):
        for key in ("status", "approved", "qc_report", "passed", "command", "database", "model_id"):
            with self.subTest(key=key):
                obj = json.loads(_encode(_synthetic_tables()))
                obj[key] = "untrusted"
                with self.assertRaises(DraftRefused):
                    _admit(self.con, json.dumps(obj).encode("ascii"))
                self._assert_empty()

    def test_wrong_table_or_row_columns_refused(self):
        for mode in ("table", "row", "nonfinite"):
            with self.subTest(mode=mode):
                tables = _synthetic_tables()
                if mode == "table":
                    tables["approvals"] = [{"decision": "approved"}]
                elif mode == "row":
                    tables["pvto"][0]["version_id"] = 17
                else:
                    tables["pvto"][0]["bo"] = float("inf")
                raw = json.dumps({"format": "synthetic-fluid-draft-v1", "tables": tables}).encode("ascii")
                with self.assertRaises(DraftRefused):
                    _admit(self.con, raw)
                self._assert_empty()

    def test_oversized_and_duplicate_key_refused(self):
        for raw in (b"x" * (_LIMIT + 1), b'{"format":"x","format":"y","tables":{}}'):
            with self.assertRaises(DraftRefused):
                _admit(self.con, raw)
            self._assert_empty()

    def test_validator_refuses_physical_curve_error_before_writer_changes(self):
        tables = _synthetic_tables()
        tables["pvto"][1]["bo"] = 1.50  # Bo rises above bubble point; legacy error
        with self.assertRaisesRegex(DraftRefused, "Core validator refused"):
            _admit(self.con, _encode(tables))
        self._assert_empty()

    def test_database_constraints_refuse_duplicate_rows_before_writer_changes(self):
        tables = _synthetic_tables()
        tables["pvto"].append(dict(tables["pvto"][0]))
        with self.assertRaisesRegex(DraftRefused, "scratch write refused"):
            _admit(self.con, _encode(tables))
        self._assert_empty()

    def test_real_writer_later_table_failure_keeps_only_incomplete_draft(self):
        # Existing helpers commit per create/write operation. This exposes
        # the atomic-build gap rather than claiming all-or-none persistence.
        self.con.execute("CREATE TRIGGER test_writer_failure BEFORE INSERT ON density "
                         "BEGIN SELECT RAISE(ABORT, 'injected writer failure'); END")
        with self.assertRaises(ToolError):
            _admit(self.con, _encode(_synthetic_tables()))
        self.assertEqual(self.con.execute("SELECT count(*) FROM fluid_model_versions").fetchone()[0], 1)
        self.assertGreater(self.con.execute("SELECT count(*) FROM pvto").fetchone()[0], 0)
        self.assertEqual(self.con.execute("SELECT count(*) FROM density").fetchone()[0], 0)
        self.assertFalse(self.con.in_transaction)
        self._assert_never_accepted()


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture-compute"]:
        _compute()
    else:
        unittest.main()
