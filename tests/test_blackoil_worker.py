"""Internal NeqSim adapter contract and independent Core draft integration."""
import ast
from dataclasses import asdict
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from arsnt.pvt import blackoil_worker as worker
from tests.test_atomic_fluid_draft import _HEADER, _tables


def request():
    return {
        "schema": worker.INPUT_SCHEMA,
        "spec": {
            "composition": {"nitrogen": 0.5, "CO2": 1.0, "methane": 30.0,
                            "ethane": 7.0, "propane": 6.0, "i-butane": 1.0,
                            "n-butane": 3.0, "i-pentane": 1.5, "n-pentane": 1.5,
                            "n-hexane": 2.5},
            "tbp_fractions": [], "plus_name": "C7", "plus_mol": 46.0,
            "plus_mw": .220, "plus_density": .86, "temperature_c": 100.0,
            "eos": "PR", "volume_shift": True, "pseudo_components": 6,
            "kij_c1_plus": None, "lbc_parameters": None,
            "plus_mw_multiplier": 1.0, "pseudo_tc_multiplier": 1.0,
            "pseudo_pc_multiplier": 1.0,
        },
        "p_min": 20, "p_max": 400, "n": 10,
        "stages": [{"pressure": 30.0, "temperature": 40.0},
                   {"pressure": 1.01325, "temperature": 15.56}],
        "salinity_ppm": 0, "p_ref_water": None,
    }


def encode(value):
    return json.dumps(value).encode()


def output():
    tables = _tables()
    tables["pvtw"][0]["viscosibility"] = 0.0
    return {"tables": tables, "summary": {"not_admitted": True}}


class ContractTests(unittest.TestCase):
    def test_exact_tables_and_request(self):
        req = request()
        req["spec"]["kij_c1_plus"] = -.05
        req["spec"]["lbc_parameters"] = [.1, .02, .05, -.04, .009]
        req["spec"]["plus_mw_multiplier"] = 1.1
        req["salinity_ppm"] = 1000
        req["p_ref_water"] = 200
        calculated = output()
        with patch.object(worker, "_generate", return_value=calculated) as engine:
            result = worker.compute_black_oil_draft(encode(req))
        engine.assert_called_once_with(req)
        self.assertEqual(json.loads(result), {
            "schema": "arsnt.fluid-draft.v1", "header": _HEADER,
            "tables": calculated["tables"]})

    def test_builds_existing_engine_call_without_dropping_options(self):
        req = request()
        req["spec"]["kij_c1_plus"] = -.05
        req["spec"]["lbc_parameters"] = [.1, .02, .05, -.04, .009]
        req["spec"]["plus_mw_multiplier"] = 1.1
        req["spec"]["pseudo_tc_multiplier"] = .99
        req["spec"]["pseudo_pc_multiplier"] = 1.02
        req["salinity_ppm"] = 1200
        req["p_ref_water"] = 210
        engine = SimpleNamespace(FluidSpec=Mock(return_value="spec"),
                                 Stage=Mock(side_effect=lambda **v: v),
                                 generate_black_oil=Mock(return_value=output()))
        with patch.dict(sys.modules, {"arsnt.pvt.engine": engine}):
            worker.compute_black_oil_draft(encode(req))
        engine.FluidSpec.assert_called_once_with(**req["spec"])
        engine.generate_black_oil.assert_called_once_with(
            "spec", 20, 400, n=10, stages=req["stages"],
            salinity_ppm=1200, p_ref_water=210)

    def test_malformed_inputs_refused_before_engine(self):
        plain = encode(request())
        bad = [b"", b"x" * (worker.MAX_INPUT_BYTES + 1), b"\xff", b"[" * 2000,
               plain + plain, plain.replace(b'"schema":', b'"schema":"duplicate","schema":'),
               plain.replace(b'"plus_mol": 46.0', b'"plus_mol": 1e999')]
        for changes in ({"schema": "other"}, {"database": "/tmp/db"},
                        {"n": True}, {"n": 65}, {"p_min": 400},
                        {"p_max": "400"}, {"stages": []},
                        {"stages": [{"pressure": 1, "temperature": 20, "path": "x"}]},
                        {"salinity_ppm": -1}, {"p_ref_water": 0}):
            bad.append(encode({**request(), **changes}))
        for changes in ({"path": "x"}, {"eos": "other"}, {"plus_mol": float("nan")},
                        {"volume_shift": 1}, {"pseudo_components": 33},
                        {"lbc_parameters": [1, 2]}, {"composition": {"a/b": 100}},
                        {"temperature_c": -273.15}, {"plus_mw_multiplier": 0},
                        {"composition": {"C7": 30}}, {"composition": {"methane": 1}},
                        {"tbp_fractions": [{}]}):
            req = request()
            req["spec"].update(changes)
            bad.append(encode(req))
        req = request()
        del req["spec"]["eos"]
        bad.append(encode(req))
        with patch.object(worker, "_generate") as engine:
            for raw in bad:
                with self.subTest(raw=raw[:100]), self.assertRaises(worker.BlackOilContractError):
                    worker.compute_black_oil_draft(raw)
            engine.assert_not_called()

    def test_invalid_engine_results_and_failure(self):
        for name, row in (("pvto", {"is_saturated": True}),
                          ("density", {"oil": float("inf")}),
                          ("pvdg", {"approval": 1}), ("pvtw", {"bw": "1"})):
            calculated = output()
            calculated["tables"][name][0].update(row)
            with self.subTest(name=name), patch.object(worker, "_generate", return_value=calculated):
                with self.assertRaises(worker.BlackOilContractError):
                    worker.compute_black_oil_draft(encode(request()))
        calculated = output()
        calculated["tables"]["pvdg"] = []
        with patch.object(worker, "_generate", return_value=calculated):
            with self.assertRaises(worker.BlackOilContractError):
                worker.compute_black_oil_draft(encode(request()))
        with patch.object(worker, "_generate", side_effect=RuntimeError("engine failed")):
            with self.assertRaisesRegex(RuntimeError, "engine failed"):
                worker.compute_black_oil_draft(encode(request()))
        with patch.object(worker, "_generate", return_value=output()), patch.object(worker, "MAX_OUTPUT_BYTES", 5):
            with self.assertRaises(worker.BlackOilContractError):
                worker.compute_black_oil_draft(encode(request()))

    def test_adapter_imports_no_core_or_dispatch(self):
        imports = [node for node in ast.walk(ast.parse(Path(worker.__file__).read_text()))
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        for node in imports:
            if isinstance(node, ast.Import):
                self.assertTrue(all(a.name in {"json", "math", "re"} for a in node.names))
            else:
                self.assertIn(node.module, {"__future__", "engine"})


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux artifact store")
class CoreIntegrationTests(unittest.TestCase):
    def persist(self, raw, compute):
        from arsnt.core import db, models
        from arsnt.core.artifact_admission import admit_artifact_bytes
        from arsnt.core.launcher_job import (
            create_launcher_job, prepare_launcher_job, submit_launcher_job,
        )

        workspace = "a" * 64
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db.init_db(root / "model.db")
            con = db.connect(root / "model.db", upgrade=False)
            try:
                store = root / "store"
                store.mkdir(mode=0o700)
                fd = os.open(store, os.O_DIRECTORY | os.O_RDONLY)
                try:
                    receipt = admit_artifact_bytes(fd, raw, claimed_sha256=hashlib.sha256(raw).hexdigest())
                    job = create_launcher_job(fd, receipt, workspace_sha256=workspace,
                                              generation_id="b" * 32, model_name="adapter fixture")
                    verified = prepare_launcher_job(con, fd, job, installed_workspace_sha256=workspace)
                    self.assertEqual(verified, raw)
                    artifact = compute(verified)
                    for table in ("fluid_model_versions", "approvals"):
                        self.assertEqual(con.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
                    first = submit_launcher_job(con, fd, job, io.BytesIO(artifact),
                                                installed_workspace_sha256=workspace)
                    self.assertEqual(first["result"], "recorded_draft")
                    self.assertFalse(first["acceptance_enabled"])
                    self.assertEqual(models.header(con, "fluid", first["version_id"])["status"], "draft")
                    self.assertTrue(models.run_validator(con, "fluid", first["version_id"])["passed"])
                    self.assertFalse(first["replayed"])
                    replay = submit_launcher_job(con, fd, job, io.BytesIO(artifact),
                                                 installed_workspace_sha256=workspace)
                    self.assertEqual(replay, {**first, "replayed": True})
                    self.assertEqual(con.execute("SELECT count(*) FROM fluid_model_versions").fetchone()[0], 1)
                    self.assertEqual(con.execute("SELECT count(*) FROM approvals").fetchone()[0], 0)
                    for table, rows in json.loads(artifact)["tables"].items():
                        self.assertEqual(con.execute("SELECT count(*) FROM " + table).fetchone()[0], len(rows))
                finally:
                    os.close(fd)
            finally:
                con.close()

    def test_mock_engine_artifact_has_real_core_roundtrip(self):
        with patch.object(worker, "_generate", return_value=output()):
            self.persist(encode(request()), worker.compute_black_oil_draft)

    @unittest.skipUnless(importlib.util.find_spec("neqsim"), "NeqSim dependency unavailable")
    def test_real_engine_artifact_has_real_core_roundtrip(self):
        from arsnt.pvt.defaults import DEFAULT_STAGES, default_spec

        req = request()
        req["spec"] = default_spec().to_dict()
        req["stages"] = [asdict(stage) for stage in DEFAULT_STAGES]
        self.persist(encode(req), worker.compute_black_oil_draft)
