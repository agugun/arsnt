"""Test-only one-shot canonical decision ingress (#682).

No Core CLI, DB, credentials, provider, current review lookup, or writer.
The worker receives bytes on stdin; its only result is shape diagnostics.
Do not deploy or elevate this fixture.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

_THIS = Path(__file__).resolve()
_MODULE = _THIS.parent.parent / "arsnt/core/decision_request_prototype.py"
_VECTORS = _THIS.parent / "fixtures/prototype-decision-request-vectors-v1.json"
# Synthetic enrollment context pinned by the fixture, not environment, cwd,
# argv or a caller-selected config. These are not real authority settings.
_EXPECTED = ("ws-proto-spe1-01", "arsnt-core-prototype-audience",
             "arsnt-core-prototype-issuer", 7)


def _request_module():
    # Isolate this existing parser from test cwd/PYTHONPATH. The absolute
    # module path is part of the fixture's trusted setup, not user input.
    spec = importlib.util.spec_from_file_location("_fixture_decision_parser", _MODULE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _refuse():
    # Do not echo unknown keys, free text, paths or exception messages.
    print('{"result":"refused","acceptance_enabled":false}')
    return 2


def _worker():
    if sys.argv[1:] != ["--fixture-worker"]:
        return _refuse()
    parser = _request_module()
    # Bounded bytes, no user path or shell dispatch. A caller must close
    # stdin; the test supervisor bounds elapsed time externally.
    raw = sys.stdin.buffer.read(parser.MAX_REQUEST_BYTES + 1)
    if not raw or len(raw) > parser.MAX_REQUEST_BYTES:
        return _refuse()
    try:
        request = parser.parse_canonical_decision_request(raw)
    except parser.DecisionRequestError:
        return _refuse()
    ctx = request.context
    if (ctx.workspace_id, ctx.audience, ctx.issuer, ctx.authority_registry_epoch) != _EXPECTED:
        return _refuse()
    # A digest and a structurally valid purpose are never proof of authority.
    # No clock/registry/current evidence lookup or decision has occurred.
    print(json.dumps({
        "result": "staged_shape_only",
        "acceptance_enabled": False,
        "engineering_acceptance": "not_evaluated",
        "request_sha256": hashlib.sha256(raw).hexdigest(),
        "requested_action": request.purpose,
        "selection_count": len(request.selections),
        "proposed_warning_count": sum(len(s.warning_acknowledgments) for s in request.selections),
    }, sort_keys=True, separators=(",", ":")))
    return 0


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


class TestOneShotDecisionIngress(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="arsnt-ingress-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vectors = {v["vector_id"]: v for v in json.loads(_VECTORS.read_text(encoding="utf-8"))["vectors"]}
        self.accept = self.vectors["accept_single_fluid_with_warning"]
        self.reject = self.vectors["reject_single_fluid"]

    def _run(self, raw, *, env=None, extra_args=()):
        return subprocess.run(
            [sys.executable, "-I", str(_THIS), "--fixture-worker", *extra_args],
            input=raw, cwd=self.root, env=env, capture_output=True, timeout=5,
        )

    def _assert_staged(self, response, raw, purpose, selections, warnings):
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(response.stderr, b"")
        self.assertEqual(json.loads(response.stdout), {
            "result": "staged_shape_only", "acceptance_enabled": False,
            "engineering_acceptance": "not_evaluated",
            "request_sha256": hashlib.sha256(raw).hexdigest(),
            "requested_action": purpose, "selection_count": selections,
            "proposed_warning_count": warnings,
        })
        self.assertLess(len(response.stdout), 512)

    def _assert_refused(self, response):
        self.assertEqual(response.returncode, 2, response.stderr)
        self.assertEqual(response.stderr, b"")
        self.assertEqual(json.loads(response.stdout), {"result": "refused", "acceptance_enabled": False})

    def test_exact_accept_and_reject_vectors_are_only_staged(self):
        for vector in (self.accept, self.reject):
            with self.subTest(vector=vector["vector_id"]):
                raw = vector["canonical_json"].encode("utf-8")
                self.assertEqual(hashlib.sha256(raw).hexdigest(), vector["canonical_sha256"])
                self._assert_staged(self._run(raw), raw, vector["expected_purpose"],
                                    vector["expected_selection_count"], vector["expected_warning_count"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_consolidated_shape_with_fixed_context(self):
        vector = self.vectors["accept_consolidated_multi_component"]
        obj = json.loads(vector["canonical_json"])
        # Original fixture is enrolled to a different synthetic workspace.
        self._assert_refused(self._run(_canonical(obj)))
        # Rebind test vector to this fixture's fixed context; not a proof.
        obj["context"]["workspace_id"] = _EXPECTED[0]
        obj["context"]["authority_registry_epoch"] = _EXPECTED[3]
        raw = _canonical(obj)
        self._assert_staged(self._run(raw), raw, "accept", vector["expected_selection_count"],
                            vector["expected_warning_count"])

    def test_each_context_substitution_refuses(self):
        for key, new in (
            ("workspace_id", "different-workspace"), ("audience", "different-audience"),
            ("issuer", "different-issuer"), ("authority_registry_epoch", 8),
        ):
            with self.subTest(key=key):
                obj = json.loads(self.accept["canonical_json"])
                obj["context"][key] = new
                self._assert_refused(self._run(_canonical(obj)))

    def test_changed_valid_intent_changes_staged_digest_not_authority(self):
        obj = json.loads(self.accept["canonical_json"])
        original = _canonical(obj)
        obj["selections"][0]["warning_acknowledgments"][0]["justification"] = "Changed synthetic reason"
        changed = _canonical(obj)
        self.assertNotEqual(hashlib.sha256(original).hexdigest(), hashlib.sha256(changed).hexdigest())
        self._assert_staged(self._run(changed), changed, "accept", 1, 1)

    def test_invalid_or_ambiguous_stream_refuses(self):
        valid = self.accept["canonical_json"].encode("utf-8")
        for raw in (b"", valid + b"\n", valid + valid, b"\xff",
                    b"\xef\xbb\xbf" + valid, b'{"purpose":"accept","purpose":"reject"}',
                    b"x" * (_request_module().MAX_REQUEST_BYTES + 1)):
            with self.subTest(length=len(raw)):
                self._assert_refused(self._run(raw))

    def test_unknown_dispatch_config_identity_and_proof_keys_refuse(self):
        for key in ("command", "path", "config", "actor", "proof", "provider", "acceptance_enabled"):
            with self.subTest(key=key):
                obj = json.loads(self.accept["canonical_json"])
                obj[key] = "synthetic-marker-not-echoed"
                self._assert_refused(self._run(_canonical(obj)))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_caller_arguments_cannot_select_operation_or_config(self):
        raw = self.accept["canonical_json"].encode("utf-8")
        self._assert_refused(self._run(raw, extra_args=("--config", "untrusted.toml")))

    def test_hostile_cwd_and_env_do_not_select_parser_or_config(self):
        # A fixture-only shadow module and invalid config. If the shadow
        # module ran it would write the marker, which must stay absent.
        shadow = self.root / "arsnt/core"
        shadow.mkdir(parents=True)
        (shadow.parent / "__init__.py").write_text("")
        (shadow / "__init__.py").write_text("")
        (shadow / "decision_request_prototype.py").write_text(
            "from pathlib import Path\nPath('shadow-ran').write_text('unexpected')\n"
        )
        (self.root / "sitecustomize.py").write_text(
            "from pathlib import Path\nPath('site-ran').write_text('unexpected')\n"
        )
        conf = self.root / "arsnt.toml"
        conf.write_text("not valid TOML")
        env = {**os.environ, "PYTHONPATH": str(self.root), "ARSNT_CONFIG": str(conf),
               "OPMAGENT_CONFIG": str(conf), "ARSNT_REVIEWER": "untrusted"}
        raw = self.accept["canonical_json"].encode("utf-8")
        self._assert_staged(self._run(raw, env=env), raw, "accept", 1, 1)
        self.assertFalse((self.root / "shadow-ran").exists())
        self.assertFalse((self.root / "site-ran").exists())
        self.assertEqual(conf.read_text(), "not valid TOML")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture-worker"]:
        sys.exit(_worker())
    unittest.main()
