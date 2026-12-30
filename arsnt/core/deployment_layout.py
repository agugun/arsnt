"""Internal owner-controlled deployment preflight candidate, never a launcher.

Trusted bootstrap supplies paths and enrolled identities, not request data.
Checks Linux DAC/layout and measured bytes only; no privilege transition,
Python import provenance, host/administrator protection, or authorization.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
import re
import stat
import sys

MAX_MANIFEST = 256 * 1024
MAX_WORKSPACE_CONFIG = 4096
MAX_FILES = 1024
MAX_BUNDLE_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 16
_PART = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_SHA = re.compile(r"[0-9a-f]{64}")
_REQUIRED = {"supervisor.py", "workspace.json"}
_MANIFEST = "manifest.json"


class DeploymentLayoutError(ValueError):
    """Candidate layout failed preflight; never launch on failure."""


def _parts(path: str, *, absolute: bool = False) -> tuple[str, ...]:
    if type(path) is not str or path.startswith("/") != absolute:
        raise DeploymentLayoutError("noncanonical path")
    parts = tuple((path[1:] if absolute else path).split("/"))
    if (not 1 <= len(parts) <= MAX_DEPTH
            or any(p in (".", "..") or not _PART.fullmatch(p) for p in parts)):
        raise DeploymentLayoutError("noncanonical path")
    return parts


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DeploymentLayoutError("duplicate manifest key")
        result[key] = value
    return result


def _entry(value):
    if (type(value) is not dict or set(value) != {"sha256", "size_bytes"}
            or type(value["sha256"]) is not str or not _SHA.fullmatch(value["sha256"])
            or type(value["size_bytes"]) is not int
            or not 0 <= value["size_bytes"] <= MAX_BUNDLE_BYTES):
        raise DeploymentLayoutError("invalid manifest file identity")
    return value


def parse_bundle_manifest(raw: bytes) -> dict:
    """Strict bounded canonical manifest, rooted in an independently trusted owner."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_MANIFEST:
        raise DeploymentLayoutError("manifest byte bound")
    try:
        data = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False).encode("ascii")
    except (ValueError, RecursionError) as exc:
        raise DeploymentLayoutError("invalid manifest JSON") from exc
    if (raw != canonical or type(data) is not dict or set(data) != {"schema", "interpreter", "files"}
            or data["schema"] != "arsnt.launcher-bundle.v1" or type(data["files"]) is not dict):
        raise DeploymentLayoutError("invalid canonical manifest envelope")
    files = data["files"]
    if not _REQUIRED <= files.keys() or not 1 <= len(files) <= MAX_FILES:
        raise DeploymentLayoutError("bundle files missing or exceed limit")
    _entry(data["interpreter"])
    if not data["interpreter"]["size_bytes"]:
        raise DeploymentLayoutError("empty interpreter")
    total = 0
    for name, entry in files.items():
        parts = _parts(name)
        if parts[0] == _MANIFEST or any("/".join(parts[:i]) in files for i in range(1, len(parts))):
            raise DeploymentLayoutError("reserved or conflicting bundle path")
        total += _entry(entry)["size_bytes"]
    if total > MAX_BUNDLE_BYTES:
        raise DeploymentLayoutError("bundle byte bound")
    if any(not files[name]["size_bytes"] for name in _REQUIRED):
        raise DeploymentLayoutError("empty fixed launcher/config")
    return data


def parse_workspace_enrollment(raw: bytes) -> dict:
    """Canonical owner-enrolled workspace metadata, not authorization."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_WORKSPACE_CONFIG:
        raise DeploymentLayoutError("workspace config byte bound")
    try:
        data = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False).encode("ascii")
    except (ValueError, RecursionError) as exc:
        raise DeploymentLayoutError("invalid workspace config JSON") from exc
    if (raw != canonical or type(data) is not dict or set(data) != {
            "schema", "enrollment_id", "workspace_path", "core_uid", "core_gid", "modeler_uid"}
            or data["schema"] != "arsnt.launcher-workspace.v1"
            or type(data["enrollment_id"]) is not str or not _SHA.fullmatch(data["enrollment_id"])
            or any(type(data[k]) is not int or not 1 <= data[k] < 2**32-1
                   for k in ("core_uid", "core_gid", "modeler_uid"))
            or data["core_uid"] == data["modeler_uid"]):
        raise DeploymentLayoutError("invalid workspace enrollment")
    _parts(data["workspace_path"], absolute=True)
    return data


def _directory(st, uid, gid=None, *, private=False):
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != uid
            or (gid is not None and st.st_gid != gid)
            or (stat.S_IMODE(st.st_mode) != 0o700 if private else stat.S_IMODE(st.st_mode) & 0o7022)):
        raise DeploymentLayoutError("unsafe directory ownership or mode")


def _regular(st, uid, gid=None, *, private=False):
    mode = stat.S_IMODE(st.st_mode)
    if (not stat.S_ISREG(st.st_mode) or st.st_uid != uid or st.st_nlink != 1
            or (gid is not None and st.st_gid != gid)
            or (mode != 0o600 if private else mode & 0o7022)):
        raise DeploymentLayoutError("unsafe file ownership, alias or mode")


_DIR = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
_FILE = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)


@contextmanager
def _open_dir_at(parent, name, uid, gid=None, *, private=False):
    fd = os.open(name, _DIR, dir_fd=parent)
    try:
        _directory(os.fstat(fd), uid, gid, private=private)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _root_directory(parts, *, core_identity=None):
    # Walk absolute path from /, no resolve()/symlink following, all parents
    # root-owned and not writable by Core/modeler. Only final data dir is Core.
    fd = os.open("/", _DIR)
    try:
        _directory(os.fstat(fd), 0)
        for i, part in enumerate(parts):
            nxt = os.open(part, _DIR, dir_fd=fd)
            try:
                if core_identity is not None and i == len(parts)-1:
                    _directory(os.fstat(nxt), *core_identity, private=True)
                else:
                    _directory(os.fstat(nxt), 0)
            except BaseException:
                os.close(nxt)
                raise
            os.close(fd)
            fd = nxt
        yield fd
    finally:
        os.close(fd)


def _signature(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid, st.st_nlink,
            st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _measure(parent, name, limit, *, collect=False):
    named = os.stat(name, dir_fd=parent, follow_symlinks=False)
    _regular(named, 0)
    fd = os.open(name, _FILE, dir_fd=parent)
    try:
        before = os.fstat(fd)
        _regular(before, 0)
        if _signature(named) != _signature(before):
            raise DeploymentLayoutError("installed object changed before open")
        if not 0 <= before.st_size <= limit:
            raise DeploymentLayoutError("installed file size bound")
        digest = hashlib.sha256()
        data = bytearray()
        count = 0
        while True:
            chunk = os.read(fd, min(65536, limit+1-count))
            if not chunk:
                break
            count += len(chunk)
            if count > limit:
                raise DeploymentLayoutError("installed file grew beyond bound")
            digest.update(chunk)
            if collect:
                data.extend(chunk)
        after = os.fstat(fd)
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if count != before.st_size or _signature(before) != _signature(after) or _signature(after) != _signature(current):
            raise DeploymentLayoutError("installed file changed during measurement")
        return {"sha256": digest.hexdigest(), "size_bytes": count}, bytes(data)
    finally:
        os.close(fd)


def _verify_bundle(fd, files, *, collect_workspace=False):
    # Compare exact manifest path set, including implied directories. No
    # extra modules, cache directories, links or special filesystem objects.
    expected_dirs = {"/".join(_parts(p)[:i]) for p in files for i in range(1, len(_parts(p)))}
    seen = set()
    workspace_raw = None

    def walk(parent, prefix=""):
        nonlocal workspace_raw
        with os.scandir(parent) as entries:
            for entry in entries:
                name = entry.name
                path = prefix + name
                if path == _MANIFEST:
                    continue
                if path in expected_dirs:
                    with _open_dir_at(parent, name, 0) as child:
                        walk(child, path + "/")
                elif path in files:
                    collect = collect_workspace and path == "workspace.json"
                    limit = files[path]["size_bytes"]
                    if collect and limit > MAX_WORKSPACE_CONFIG:
                        raise DeploymentLayoutError("workspace config byte bound")
                    actual, raw = _measure(parent, name, limit, collect=collect)
                    if collect:
                        workspace_raw = raw
                    if actual != files[path]:
                        raise DeploymentLayoutError("installed file digest mismatch")
                    seen.add(path)
                else:
                    raise DeploymentLayoutError("unexpected installed path")

    walk(fd)
    if seen != files.keys():
        raise DeploymentLayoutError("manifest file missing")
    return workspace_raw


def _verify_workspace(fd, uid, gid):
    required = {"model.db", "store"}
    optional = {"model.db-wal", "model.db-shm", "model.db-journal", "backup.db"}
    seen = set()
    with os.scandir(fd) as entries:
        for entry in entries:
            name = entry.name
            if name == "store":
                with _open_dir_at(fd, name, uid, gid, private=True):
                    pass
            elif name == "model.db" or name in optional:
                named = os.stat(name, dir_fd=fd, follow_symlinks=False)
                _regular(named, uid, gid, private=True)
                child = os.open(name, _FILE, dir_fd=fd)
                try:
                    st = os.fstat(child)
                    _regular(st, uid, gid, private=True)
                    if _signature(named) != _signature(st):
                        raise DeploymentLayoutError("workspace object changed before open")
                    if name == "model.db" and not st.st_size:
                        raise DeploymentLayoutError("empty database")
                    if _signature(st) != _signature(os.stat(name, dir_fd=fd, follow_symlinks=False)):
                        raise DeploymentLayoutError("workspace file changed during check")
                finally:
                    os.close(child)
            else:
                raise DeploymentLayoutError("unexpected workspace path")
            seen.add(name)
    if not required <= seen:
        raise DeploymentLayoutError("required workspace objects missing")


def _audit_layout(*, bundle_path: str, interpreter_path: str, workspace_path: str,
                  core_uid: int, core_gid: int, modeler_uid: int,
                  expected_manifest_sha256: str | None = None) -> dict:
    """Shared point-in-time layout measurement; optional pinned enrollment."""
    if not sys.platform.startswith("linux"):
        raise DeploymentLayoutError("Linux candidate only")
    if (any(type(v) is not int or not 1 <= v < 2**32-1 for v in (core_uid, core_gid, modeler_uid))
            or core_uid == modeler_uid or os.getresuid() != (core_uid,)*3
            or os.getresgid() != (core_gid,)*3 or os.getgroups()):
        raise DeploymentLayoutError("wrong Core identity or supplementary groups")
    return _measure_layout(bundle_path=bundle_path, interpreter_path=interpreter_path,
                           workspace_path=workspace_path, core_uid=core_uid, core_gid=core_gid,
                           modeler_uid=modeler_uid, expected_manifest_sha256=expected_manifest_sha256)


def _measure_layout(*, bundle_path, interpreter_path, workspace_path, core_uid, core_gid,
                    modeler_uid, expected_manifest_sha256):
    # Only the identity-gated Core and owner audit paths may call this.
    bundle = _parts(bundle_path, absolute=True)
    interpreter = _parts(interpreter_path, absolute=True)
    workspace = _parts(workspace_path, absolute=True)
    try:
        with _root_directory(bundle) as fd:
            manifest_id, raw = _measure(fd, _MANIFEST, MAX_MANIFEST, collect=True)
            if (expected_manifest_sha256 is not None
                    and manifest_id["sha256"] != expected_manifest_sha256):
                raise DeploymentLayoutError("installed manifest differs from owner pin")
            manifest = parse_bundle_manifest(raw)
            config_raw = _verify_bundle(fd, manifest["files"],
                                        collect_workspace=expected_manifest_sha256 is not None)
            if config_raw is not None:
                enrollment = parse_workspace_enrollment(config_raw)
                if (enrollment["workspace_path"], enrollment["core_uid"], enrollment["core_gid"],
                        enrollment["modeler_uid"]) != (workspace_path, core_uid, core_gid, modeler_uid):
                    raise DeploymentLayoutError("workspace enrollment differs from bootstrap")
        with _root_directory(interpreter[:-1]) as fd:
            actual, _ = _measure(fd, interpreter[-1], manifest["interpreter"]["size_bytes"])
            if actual != manifest["interpreter"]:
                raise DeploymentLayoutError("interpreter digest mismatch")
            if not os.stat(interpreter[-1], dir_fd=fd, follow_symlinks=False).st_mode & stat.S_IXUSR:
                raise DeploymentLayoutError("interpreter is not executable")
        with _root_directory(workspace, core_identity=(core_uid, core_gid)) as fd:
            _verify_workspace(fd, core_uid, core_gid)
    except OSError as exc:
        raise DeploymentLayoutError("deployment path unavailable or unsafe") from exc
    result = {"result": "layout_checked", "manifest_sha256": manifest_id["sha256"],
              "acceptance_enabled": False}
    if config_raw is not None:
        result["workspace_sha256"] = hashlib.sha256(config_raw).hexdigest()
    return result


def audit_deployment_layout(*, bundle_path: str, interpreter_path: str, workspace_path: str,
                            core_uid: int, core_gid: int, modeler_uid: int) -> dict:
    """Legacy internal layout-only measurement; never a launch permit."""
    return _audit_layout(bundle_path=bundle_path, interpreter_path=interpreter_path,
                         workspace_path=workspace_path, core_uid=core_uid,
                         core_gid=core_gid, modeler_uid=modeler_uid)


def audit_enrolled_workspace(*, expected_manifest_sha256: str, bundle_path: str,
                             interpreter_path: str, workspace_path: str, core_uid: int,
                             core_gid: int, modeler_uid: int) -> dict:
    """Measure layout and derive job workspace identity from verified config.

    The expected manifest pin and all bootstrap settings must come from
    independently owner-controlled state, never worker request data. No
    SQLite open, privilege transition, deployment or execution authorization.
    """
    if type(expected_manifest_sha256) is not str or not _SHA.fullmatch(expected_manifest_sha256):
        raise DeploymentLayoutError("invalid owner manifest pin")
    result = _audit_layout(bundle_path=bundle_path, interpreter_path=interpreter_path,
                           workspace_path=workspace_path, core_uid=core_uid,
                           core_gid=core_gid, modeler_uid=modeler_uid,
                           expected_manifest_sha256=expected_manifest_sha256)
    if "workspace_sha256" not in result:
        raise DeploymentLayoutError("workspace enrollment missing")
    return result


def _require_owner_supervisor():
    """Candidate root fixture/bootstrap only, never a Core writer identity."""
    if (not sys.platform.startswith("linux") or os.getresuid() != (0,)*3
            or os.getresgid() != (0,)*3 or any(g != 0 for g in os.getgroups())):
        raise DeploymentLayoutError("wrong owner supervisor identity")


def audit_owner_enrolled_workspace(*, expected_manifest_sha256: str, bundle_path: str,
                                   interpreter_path: str, workspace_path: str, core_uid: int,
                                   core_gid: int, modeler_uid: int) -> dict:
    """Owner-only read-only measurement before dispatch; Core rechecks as Core."""
    _require_owner_supervisor()
    if (type(expected_manifest_sha256) is not str or not _SHA.fullmatch(expected_manifest_sha256)
            or any(type(v) is not int or not 1 <= v < 2**32-1
                   for v in (core_uid, core_gid, modeler_uid))
            or core_uid == modeler_uid):
        raise DeploymentLayoutError("invalid owner enrollment settings")
    result = _measure_layout(bundle_path=bundle_path, interpreter_path=interpreter_path,
                             workspace_path=workspace_path, core_uid=core_uid, core_gid=core_gid,
                             modeler_uid=modeler_uid,
                             expected_manifest_sha256=expected_manifest_sha256)
    if "workspace_sha256" not in result:
        raise DeploymentLayoutError("workspace enrollment missing")
    return result
