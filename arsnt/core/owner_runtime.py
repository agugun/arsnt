"""Uninstalled owner-managed runtime tree measurement, not runtime attestation.

The already trusted bootstrap selects an independent manifest pin and root
directory. This checks only the exact declared managed tree; the Python
process doing this measurement and host loader/stdlib remain trusted.
"""
from __future__ import annotations

import json
import os
import stat

from .deployment_layout import (
    _measure, _open_dir_at, _parts, _require_owner_supervisor, _root_directory,
    _unique, _verify_bundle, _SHA,
)

MAX_RUNTIME_MANIFEST = 1024 * 1024
MAX_RUNTIME_FILES = 4096
MAX_RUNTIME_FILE_BYTES = 256 * 1024 * 1024
MAX_RUNTIME_BYTES = 512 * 1024 * 1024
RUNTIME_INTERPRETER = "bin/python3"


class OwnerRuntimeError(ValueError):
    """Refused managed runtime; do not launch or fall back."""


def parse_runtime_manifest(raw: bytes) -> dict:
    """Bounded, canonical exact file inventory for the fixed runtime tree."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_RUNTIME_MANIFEST:
        raise OwnerRuntimeError("runtime manifest byte bound")
    try:
        value = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False).encode("ascii")
    except (ValueError, RecursionError) as exc:
        raise OwnerRuntimeError("invalid runtime manifest JSON") from exc
    if (type(value) is not dict or set(value) != {"schema", "files"}
            or value["schema"] != "arsnt.owner-managed-runtime.v1" or raw != canonical
            or type(value["files"]) is not dict):
        raise OwnerRuntimeError("invalid canonical runtime manifest")
    files = value["files"]
    if RUNTIME_INTERPRETER not in files or not 1 <= len(files) <= MAX_RUNTIME_FILES:
        raise OwnerRuntimeError("fixed interpreter missing or runtime file count bound")
    total = 0
    for path, entry in files.items():
        parts = _parts(path)
        if parts[0] == "manifest.json" or any("/".join(parts[:i]) in files for i in range(1, len(parts))):
            raise OwnerRuntimeError("reserved or conflicting runtime path")
        if (type(entry) is not dict or set(entry) != {"sha256", "size_bytes"}
                or type(entry["sha256"]) is not str or not _SHA.fullmatch(entry["sha256"])
                or type(entry["size_bytes"]) is not int
                or not 0 <= entry["size_bytes"] <= MAX_RUNTIME_FILE_BYTES):
            raise OwnerRuntimeError("invalid runtime file identity")
        total += entry["size_bytes"]
        if total > MAX_RUNTIME_BYTES:
            raise OwnerRuntimeError("managed runtime total byte bound")
    if files[RUNTIME_INTERPRETER]["size_bytes"] == 0:
        raise OwnerRuntimeError("empty fixed interpreter")
    return value


def audit_owner_managed_runtime(*, runtime_path: str, expected_manifest_sha256: str,
                                interpreter_path: str) -> dict:
    """Check exact tree, fixed enrolled interpreter and independently pinned manifest.

    No process is spawned. Root namespace, host libraries, actual import
    resolution, and updates by a noncooperating owner are outside this proof.
    The caller must not treat this point-in-time check as permission to run
    arbitrary code or as an independently trusted installed entry point.
    """
    _require_owner_supervisor()
    parts = _parts(runtime_path, absolute=True)
    _parts(interpreter_path, absolute=True)
    if (type(expected_manifest_sha256) is not str or not _SHA.fullmatch(expected_manifest_sha256)
            or interpreter_path != runtime_path + "/" + RUNTIME_INTERPRETER):
        raise OwnerRuntimeError("runtime pin or fixed interpreter path mismatch")
    try:
        with _root_directory(parts) as fd:
            identity, raw = _measure(fd, "manifest.json", MAX_RUNTIME_MANIFEST, collect=True)
            if identity["sha256"] != expected_manifest_sha256:
                raise OwnerRuntimeError("runtime manifest differs from owner pin")
            manifest = parse_runtime_manifest(raw)
            _verify_bundle(fd, manifest["files"])
            # Fixed real file, no link/alternate executable. Tree measurement
            # already checked the file identity and root-controlled layout.
            with _open_dir_at(fd, "bin", 0) as child:
                mode = os.stat("python3", dir_fd=child, follow_symlinks=False).st_mode
                required = stat.S_IXUSR | stat.S_IXOTH | stat.S_IROTH
                if not stat.S_ISREG(mode) or (mode & required) != required:
                    raise OwnerRuntimeError("fixed runtime interpreter is not executable/readable")
    except OSError as exc:
        raise OwnerRuntimeError("managed runtime unavailable or unsafe") from exc
    return {"result": "managed_runtime_checked", "manifest_sha256": identity["sha256"],
            "interpreter_path": interpreter_path, "acceptance_enabled": False}
