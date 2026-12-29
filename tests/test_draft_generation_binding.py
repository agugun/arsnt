import dataclasses
import hashlib
import unittest

from arsnt.core.draft_generation_binding import (
    DraftGenerationContext, GenerationArtifactBinding, GenerationBindingError,
    bind_generation_artifact, verify_generation_artifact,
)


def context(**changes):
    return dataclasses.replace(DraftGenerationContext(
        workspace_sha256="a" * 64,
        generation_id="b" * 32,
        model_name="Fluid α",
        input_sha256="c" * 64,
        expected_latest_version_id=7,
        expected_latest_snapshot_sha256="d" * 64,
    ), **changes)


class DraftGenerationBindingTests(unittest.TestCase):
    raw = b"bounded example\x00bytes"

    def test_verifies_exact_immutable_bytes(self):
        ctx = context()
        binding = bind_generation_artifact(ctx, self.raw)
        self.assertIs(verify_generation_artifact(binding, ctx, self.raw), self.raw)
        self.assertEqual(binding.artifact_sha256, hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(binding.size_bytes, len(self.raw))
        self.assertEqual(binding, bind_generation_artifact(context(), self.raw))

    def test_golden_digest(self):
        binding = bind_generation_artifact(context(), self.raw)
        self.assertEqual(binding.binding_sha256, "c53e09fb7d72892673ee608045a753216690d849c66f1e6cdac5d419e844795e")

    def test_context_swaps_refused_even_for_identical_artifact(self):
        original = context()
        binding = bind_generation_artifact(original, self.raw)
        for changes in (
            {"workspace_sha256": "e" * 64},
            {"generation_id": "1" * 32},
            {"model_name": "Fluid β"},
            {"model_name": " Fluid α"},
            {"input_sha256": "e" * 64},
            {"expected_latest_version_id": 8},
            {"expected_latest_snapshot_sha256": "e" * 64},
            {"expected_latest_version_id": None, "expected_latest_snapshot_sha256": None},
        ):
            with self.subTest(changes=changes):
                current = context(**changes)
                self.assertNotEqual(bind_generation_artifact(current, self.raw).binding_sha256,
                                    binding.binding_sha256)
                with self.assertRaises(GenerationBindingError):
                    verify_generation_artifact(binding, current, self.raw)

    def test_content_swap_and_truncation(self):
        ctx = context()
        binding = bind_generation_artifact(ctx, self.raw)
        for raw in (b"x" * len(self.raw), self.raw[:-1], self.raw + b"x"):
            with self.subTest(raw=raw), self.assertRaises(GenerationBindingError):
                verify_generation_artifact(binding, ctx, raw)

    def test_binding_field_tampering(self):
        ctx = context()
        binding = bind_generation_artifact(ctx, self.raw)
        for changes in ({"artifact_sha256": "e" * 64}, {"size_bytes": len(self.raw)+1},
                        {"binding_sha256": "e" * 64}, {"size_bytes": True},
                        {"artifact_sha256": "E" * 64}, {"binding_sha256": 1}):
            with self.subTest(changes=changes), self.assertRaises(GenerationBindingError):
                verify_generation_artifact(dataclasses.replace(binding, **changes), ctx, self.raw)

    def test_new_model_context(self):
        ctx = context(expected_latest_version_id=None, expected_latest_snapshot_sha256=None)
        binding = bind_generation_artifact(ctx, self.raw)
        self.assertEqual(verify_generation_artifact(binding, ctx, self.raw), self.raw)
        with self.assertRaises(GenerationBindingError):
            verify_generation_artifact(binding, context(), self.raw)

    def test_invalid_context_fields(self):
        for changes in (
            {"workspace_sha256": "A" * 64}, {"input_sha256": "z" * 64},
            {"generation_id": "abc"}, {"generation_id": 1},
            {"model_name": ""}, {"model_name": " "}, {"model_name": "a\x00b"},
            {"model_name": "α" * 129}, {"model_name": "\ud800"},
            {"expected_latest_version_id": True}, {"expected_latest_version_id": 0},
            {"expected_latest_version_id": 1 << 63},
            {"expected_latest_version_id": None}, {"expected_latest_snapshot_sha256": None},
            {"expected_latest_snapshot_sha256": "bad"},
        ):
            with self.subTest(changes=changes), self.assertRaises(GenerationBindingError):
                bind_generation_artifact(context(**changes), self.raw)

    def test_artifact_bounds_and_types(self):
        ctx = context()
        for raw in (b"", b"x" * (4 * 1024 * 1024 + 1), bytearray(b"x"), "x", memoryview(b"x")):
            with self.subTest(kind=type(raw)), self.assertRaises(GenerationBindingError):
                bind_generation_artifact(ctx, raw)
        raw = b"x" * (4 * 1024 * 1024)
        binding = bind_generation_artifact(ctx, raw)
        self.assertIs(verify_generation_artifact(binding, ctx, raw), raw)

    def test_no_implicit_unicode_normalization(self):
        a = context(model_name="Café")
        b = context(model_name="Cafe\u0301")
        binding = bind_generation_artifact(a, self.raw)
        with self.assertRaises(GenerationBindingError):
            verify_generation_artifact(binding, b, self.raw)

    def test_reject_untyped_records(self):
        ctx = context()
        with self.assertRaises(GenerationBindingError):
            bind_generation_artifact(dataclasses.asdict(ctx), self.raw)
        with self.assertRaises(GenerationBindingError):
            verify_generation_artifact({}, ctx, self.raw)

    def test_frozen_context_and_binding(self):
        ctx = context()
        binding = bind_generation_artifact(ctx, self.raw)
        self.assertIsInstance(binding, GenerationArtifactBinding)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            ctx.model_name = "other"
        with self.assertRaises(dataclasses.FrozenInstanceError):
            binding.size_bytes = 1


if __name__ == "__main__":
    unittest.main()
