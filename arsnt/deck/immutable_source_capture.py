"""Immutable, parser-consumed source and INCLUDE closure capture for direct fluid import (#657).

Unlike `import_source_observation` (which brackets an external deck before and
after import), this module copies the exact root deck and nested literal
INCLUDE files into a Core-managed read-only snapshot BEFORE parsing so the
importer consumes immutable snapshot bytes directly.

Explicit boundaries:
- Captures bounded, regular-file, case-root-relative literal INCLUDE closures
  only; fails closed on symlinks, path escapes, cycles, missing/unreadable
  files, mid-read mutation, unsupported directives, or size/depth limits.
- Never stores raw external paths in `spec_json` or dependency evidence.
- Preserves `acceptance_enabled=False`, all draft blockers, and historical
  receipt readback; does not prove solver validation or engineering acceptance.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

from . import import_source_observation as obs

SCHEMA = "arsnt.immutable_source_closure.v1"
SPEC_KEY = "immutable_source_closure"
SCOPE = "parser_consumed_immutable_include_closure"
MANIFEST_NAME = "closure_manifest.json"
LIMITS = dict(obs.LIMITS)
_NOT_EVALUATED = [
    "binary_external_dependencies",
    "pvt_derivation",
    "case_dependencies",
    "solver_validation",
    "engineering_acceptance",
]


def _digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    ).hexdigest()


def _chmod_tree_writable(root: Path) -> None:
    if not root.exists():
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dp = Path(dirpath)
        try:
            os.chmod(dp, 0o700)
        except OSError:
            pass
        for name in filenames:
            try:
                os.chmod(dp / name, 0o600)
            except OSError:
                pass


def cleanup_snapshot_dir(snapshot_dir: Path) -> None:
    """Safely remove a read-only snapshot directory during rollback or failure."""
    _chmod_tree_writable(snapshot_dir)
    shutil.rmtree(snapshot_dir, ignore_errors=True)


def _seal(
    *,
    result: str,
    reason: str,
    root_file_id: str | None,
    root_sha256: str | None,
    root_locator_sha256: str | None,
    snapshot_dir_sha256: str | None,
    files: list[dict],
    includes: list[dict],
    issues: list[dict],
) -> dict:
    body = {
        "schema": SCHEMA,
        "scope": SCOPE,
        "result": result,
        "reason": reason,
        "root_file_id": root_file_id,
        "root_sha256": root_sha256,
        "root_locator_sha256": root_locator_sha256,
        "snapshot_dir_sha256": snapshot_dir_sha256,
        "limits": dict(LIMITS),
        "files": files,
        "includes": includes,
        "issues": issues,
        "not_evaluated": list(_NOT_EVALUATED),
        "engineering_acceptance": "not_evaluated",
    }
    return {**body, "sha256": _digest(body)}


def capture_immutable_closure(deck_path: str | Path, snapshot_dir: str | Path) -> tuple[dict, Path | None]:
    """Capture root + nested INCLUDE bytes into a fresh read-only Core snapshot.

    Returns ``(sealed_record, snapshot_root_path)``. On any failure, cleans up
    partial files and returns ``(sealed_not_captured_record, None)``.
    """
    snap = Path(snapshot_dir)
    if snap.exists():
        record = _seal(
            result="not_captured",
            reason="snapshot_dir_already_exists",
            root_file_id=None,
            root_sha256=None,
            root_locator_sha256=None,
            snapshot_dir_sha256=None,
            files=[],
            includes=[],
            issues=[{"file_id": "", "reason": "snapshot_dir_already_exists"}],
        )
        return record, None

    files_public: list[dict] = []
    manifest_entries: list[dict] = []
    edges: list[dict] = []
    issues: set[tuple[str, str]] = set()
    seen: set[str] = set()
    active: set[str] = set()
    limits = dict(LIMITS)
    budget = limits["bytes"]
    written_files: list[Path] = []

    def issue(file_id: str, reason: str) -> None:
        issues.add((file_id, reason))

    root_identity = None
    root_name = None
    root_sha = None
    root_fid = None
    snap_resolved = None

    try:
        snap.mkdir(parents=True, exist_ok=False)
        snap_resolved = snap.resolve()
        root = Path(deck_path).absolute()
        root_identity = obs._sha_text(str(root))
        root_name = root.name
        root_fid = obs._sha_text(root_name)

        def read_and_copy(path: Path, rel: str, depth: int) -> None:
            nonlocal budget, root_sha
            fid = obs._sha_text(rel)
            if rel in active:
                issue(fid, "include_cycle")
                return
            if rel in seen:
                return
            if depth > limits["depth"] or len(files_public) >= limits["files"]:
                issue(fid, "include_scan_limit")
                return
            seen.add(rel)
            active.add(rel)
            pending = None
            requests = []
            ended = False
            fd = None
            try:
                if path.resolve(strict=True) != path:
                    issue(fid, "symlink_or_noncanonical_path")
                    return
                before = path.lstat()
                if not stat.S_ISREG(before.st_mode):
                    issue(fid, "source_not_regular_file")
                    return
                if before.st_size > budget:
                    issue(fid, "include_byte_limit")
                    return
                flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
                fd = os.open(path, flags)
                opened = os.fstat(fd)
                if obs._signature(opened) != obs._signature(before):
                    issue(fid, "source_changed_during_read")
                    return

                dest = snap_resolved / rel
                if dest.parent != snap_resolved:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                # Confirm destination remains strictly inside snapshot_dir
                if snap_resolved not in dest.resolve().parents:
                    issue(fid, "external_include_name")
                    return

                digest = hashlib.sha256()
                count = 0
                with os.fdopen(fd, "rb", closefd=False) as stream, open(dest, "wb") as out_fh:
                    number = 0
                    while raw := stream.readline(limits["line_bytes"] + 1):
                        number += 1
                        count += len(raw)
                        budget -= len(raw)
                        if len(raw) > limits["line_bytes"] or budget < 0:
                            issue(fid, "include_byte_or_line_limit")
                            return
                        digest.update(raw)
                        out_fh.write(raw)
                        if b"\0" in raw:
                            issue(fid, "nontext_source")
                        if pending is None and not obs._WATCH.search(raw) and b"'" not in raw and b'"' not in raw:
                            if ended and raw.strip() and not raw.lstrip().startswith(b"--"):
                                issue(fid, "text_after_end")
                            continue
                        tokens = obs._tokens(raw.decode("latin-1"))
                        if tokens is None:
                            issue(fid, "unsupported_quote_syntax")
                            pending = None
                            continue
                        if not tokens:
                            continue
                        if ended:
                            issue(fid, "text_after_end")
                        if pending is None:
                            first, quoted = tokens[0]
                            word = first.upper()
                            if quoted or word != "INCLUDE":
                                if not quoted and word in obs._UNSUPPORTED:
                                    issue(fid, "unsupported_directive_" + word.lower())
                                if not quoted and word == "END":
                                    ended = True
                                if any(
                                    not q and t.upper() in obs._UNSUPPORTED | {"INCLUDE"}
                                    for t, q in tokens[1:]
                                ):
                                    issue(fid, "ambiguous_directive_position")
                                continue
                            pending = (number, [])
                            tokens = tokens[1:]
                        start, record = pending
                        slash = next((i for i, tok in enumerate(tokens) if tok == ("/", False)), None)
                        record.extend(tokens if slash is None else tokens[:slash])
                        if len(record) > 1 or (slash is not None and (len(record) != 1 or tokens[slash + 1 :])):
                            issue(fid, "unsupported_include_record")
                            pending = None
                        elif slash is not None:
                            name, _quoted = record[0]
                            if not name.isascii():
                                target, error = None, "unsupported_include_name"
                            else:
                                target, error = obs._relative(name)
                            target_id = obs._sha_text(target if target is not None else "unsupported:" + name)
                            if len(edges) + len(requests) >= limits["edges"]:
                                issue(fid, "include_edge_limit")
                            else:
                                requests.append(
                                    ({"parent_file_id": fid, "line": start, "target_file_id": target_id}, target)
                                )
                            if error:
                                issue(fid, error)
                            pending = None
                if pending is not None:
                    issue(fid, "unterminated_include_record")

                after = os.fstat(fd)
                if (
                    obs._signature(after) != obs._signature(opened)
                    or count != after.st_size
                    or path.resolve(strict=True) != path
                    or obs._signature(path.lstat()) != obs._signature(after)
                ):
                    issue(fid, "source_changed_during_read")
                    return

                sha_hex = digest.hexdigest()
                written_files.append(dest)
                files_public.append({"file_id": fid, "sha256": sha_hex, "size_bytes": count})
                manifest_entries.append({"file_id": fid, "rel_path": rel, "sha256": sha_hex, "size_bytes": count})
                if rel == root_name:
                    root_sha = sha_hex

                for edge, target in requests:
                    if len(edges) >= limits["edges"]:
                        issue(fid, "include_edge_limit")
                        break
                    edges.append(edge)
                    if target is not None:
                        read_and_copy(root.parent / target, target, depth + 1)
            except FileNotFoundError:
                issue(fid, "source_missing")
            except (OSError, ValueError, RuntimeError):
                issue(fid, "source_unreadable")
            finally:
                if fd is not None:
                    os.close(fd)
                active.discard(rel)

        read_and_copy(root, root.name, 0)
    except Exception:
        issue("", "capture_error")

    issue_list = [{"file_id": fid, "reason": reason} for fid, reason in sorted(issues)]
    if issue_list or not files_public or root_sha is None or snap_resolved is None or root_name is None:
        cleanup_snapshot_dir(snap)
        reason = issue_list[0]["reason"] if issue_list else "empty_source_closure"
        return (
            _seal(
                result="not_captured",
                reason=reason,
                root_file_id=root_fid,
                root_sha256=None,
                root_locator_sha256=root_identity,
                snapshot_dir_sha256=None,
                files=[],
                includes=[],
                issues=issue_list,
            ),
            None,
        )

    files_sorted = sorted(files_public, key=lambda item: item["file_id"])
    entries_sorted = sorted(manifest_entries, key=lambda item: item["file_id"])
    snap_dir_sha = obs._sha_text(str(snap_resolved))
    record = _seal(
        result="captured",
        reason="immutable_closure_captured",
        root_file_id=root_fid,
        root_sha256=root_sha,
        root_locator_sha256=root_identity,
        snapshot_dir_sha256=snap_dir_sha,
        files=files_sorted,
        includes=edges,
        issues=[],
    )

    manifest_payload = {
        "schema": SCHEMA,
        "closure_sha256": record["sha256"],
        "root_rel": root_name,
        "entries": entries_sorted,
    }
    manifest_path = snap_resolved / MANIFEST_NAME
    manifest_path.write_text(
        json.dumps(manifest_payload, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    for wf in written_files:
        os.chmod(wf, 0o444)
    os.chmod(manifest_path, 0o444)
    return record, snap_resolved / root_name


def is_valid_closure_record(record) -> bool:
    """Validate structural integrity and self-digest of a captured closure record."""
    if not isinstance(record, dict) or record.get("schema") != SCHEMA or record.get("scope") != SCOPE:
        return False
    expected_sha = record.get("sha256")
    if not isinstance(expected_sha, str) or not obs._SHA.fullmatch(expected_sha):
        return False
    body = {k: v for k, v in record.items() if k != "sha256"}
    if _digest(body) != expected_sha:
        return False
    if record.get("result") != "captured" or record.get("issues") != []:
        return False
    files = record.get("files")
    if not isinstance(files, list) or not files:
        return False
    for entry in files:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"file_id", "sha256", "size_bytes"}
            or not isinstance(entry["file_id"], str)
            or not obs._SHA.fullmatch(entry["file_id"])
            or not isinstance(entry["sha256"], str)
            or not obs._SHA.fullmatch(entry["sha256"])
            or type(entry["size_bytes"]) is not int
            or entry["size_bytes"] < 0
        ):
            return False
    return True


def verify_immutable_closure(snapshot_dir: str | Path, expected_record: dict) -> dict:
    """Verify every file in a Core-managed immutable snapshot matches expected_record."""
    if not is_valid_closure_record(expected_record):
        return {
            "schema": SCHEMA,
            "result": "failed",
            "reason": "invalid_closure_record",
            "engineering_acceptance": "not_evaluated",
        }
    snap = Path(snapshot_dir)
    if not snap.is_dir() or snap.is_symlink():
        return {
            "schema": SCHEMA,
            "result": "failed",
            "reason": "snapshot_missing",
            "engineering_acceptance": "not_evaluated",
        }
    snap_resolved = snap.resolve()
    manifest_path = snap_resolved / MANIFEST_NAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return {
            "schema": SCHEMA,
            "result": "failed",
            "reason": "snapshot_manifest_missing",
            "engineering_acceptance": "not_evaluated",
        }
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "schema": SCHEMA,
            "result": "failed",
            "reason": "snapshot_manifest_corrupt",
            "engineering_acceptance": "not_evaluated",
        }
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != SCHEMA
        or manifest.get("closure_sha256") != expected_record["sha256"]
        or not isinstance(manifest.get("entries"), list)
    ):
        return {
            "schema": SCHEMA,
            "result": "failed",
            "reason": "snapshot_manifest_mismatch",
            "engineering_acceptance": "not_evaluated",
        }

    expected_by_id = {item["file_id"]: item for item in expected_record["files"]}
    entries = manifest["entries"]
    if len(entries) != len(expected_by_id):
        return {
            "schema": SCHEMA,
            "result": "failed",
            "reason": "snapshot_entry_count_mismatch",
            "engineering_acceptance": "not_evaluated",
        }

    expected_rel_paths: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"file_id", "rel_path", "sha256", "size_bytes"}:
            return {
                "schema": SCHEMA,
                "result": "failed",
                "reason": "snapshot_manifest_corrupt",
                "engineering_acceptance": "not_evaluated",
            }
        fid = entry["file_id"]
        rel = entry["rel_path"]
        exp = expected_by_id.get(fid)
        if exp is None or obs._sha_text(rel) != fid:
            return {
                "schema": SCHEMA,
                "result": "failed",
                "reason": "snapshot_manifest_mismatch",
                "engineering_acceptance": "not_evaluated",
            }
        target = snap_resolved / rel
        if target.is_symlink() or not target.is_file() or snap_resolved not in target.resolve().parents:
            return {
                "schema": SCHEMA,
                "result": "failed",
                "reason": "snapshot_file_missing",
                "engineering_acceptance": "not_evaluated",
            }
        raw = target.read_bytes()
        if len(raw) != exp["size_bytes"] or hashlib.sha256(raw).hexdigest() != exp["sha256"]:
            return {
                "schema": SCHEMA,
                "result": "failed",
                "reason": "snapshot_file_modified",
                "engineering_acceptance": "not_evaluated",
            }
        expected_rel_paths.add(rel)

    # Refuse unexpected extra files or symlinks inside snapshot_dir
    actual_rel_paths: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(snap_resolved):
        dp = Path(dirpath)
        for d in dirnames:
            if (dp / d).is_symlink():
                return {
                    "schema": SCHEMA,
                    "result": "failed",
                    "reason": "snapshot_unexpected_symlink",
                    "engineering_acceptance": "not_evaluated",
                }
        for name in filenames:
            fp = dp / name
            if fp.is_symlink():
                return {
                    "schema": SCHEMA,
                    "result": "failed",
                    "reason": "snapshot_unexpected_symlink",
                    "engineering_acceptance": "not_evaluated",
                }
            rel = fp.relative_to(snap_resolved).as_posix()
            if rel == MANIFEST_NAME:
                continue
            actual_rel_paths.add(rel)
    if actual_rel_paths != expected_rel_paths:
        return {
            "schema": SCHEMA,
            "result": "failed",
            "reason": "snapshot_extra_file",
            "engineering_acceptance": "not_evaluated",
        }

    return {
        "schema": SCHEMA,
        "result": "verified",
        "reason": "immutable_snapshot_intact",
        "closure_sha256": expected_record["sha256"],
        "file_count": len(expected_by_id),
        "engineering_acceptance": "not_evaluated",
    }


def compare_external_drift(external_deck_path: str | Path | None, expected_record: dict) -> dict:
    """Compare current external deck + INCLUDE files against the captured immutable closure."""
    if not is_valid_closure_record(expected_record):
        return {
            "schema": SCHEMA,
            "result": "not_evaluated",
            "reason": "immutable_closure_not_captured",
            "engineering_acceptance": "not_evaluated",
        }
    if not external_deck_path:
        return {
            "schema": SCHEMA,
            "result": "not_evaluated",
            "reason": "external_root_path_unavailable",
            "engineering_acceptance": "not_evaluated",
        }
    current = obs.observe(external_deck_path)
    if current["result"] != "observed":
        return {
            "schema": SCHEMA,
            "result": "external_drift_detected",
            "reason": "external_source_missing_or_unreadable",
            "closure_sha256": expected_record["sha256"],
            "engineering_acceptance": "not_evaluated",
        }
    current_files = sorted(current["files"], key=lambda item: item["file_id"])
    if current_files != expected_record["files"] or current["includes"] != expected_record["includes"]:
        return {
            "schema": SCHEMA,
            "result": "external_drift_detected",
            "reason": "external_source_modified",
            "closure_sha256": expected_record["sha256"],
            "engineering_acceptance": "not_evaluated",
        }
    return {
        "schema": SCHEMA,
        "result": "matches_immutable_closure",
        "reason": "external_source_unchanged",
        "closure_sha256": expected_record["sha256"],
        "engineering_acceptance": "not_evaluated",
    }


def project_for_dependency_manifest(origin: str | None, spec: dict | None, root_path: str | None) -> dict:
    """Path-free immutable closure status for fluid_component_dependencies."""
    if origin != "imported":
        return {"result": "not_applicable", "reason": "non_imported_origin"}
    if not isinstance(spec, dict) or SPEC_KEY not in spec:
        return {"result": "not_evaluated", "reason": "historical_immutable_closure_missing"}
    record = spec[SPEC_KEY]
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        return {"result": "not_evaluated", "reason": "invalid_immutable_closure_record"}
    if record.get("result") != "captured":
        return {
            "result": "not_captured",
            "reason": str(record.get("reason") or "immutable_closure_not_captured"),
            "closure_sha256": record.get("sha256"),
        }
    if not is_valid_closure_record(record):
        return {"result": "not_evaluated", "reason": "corrupt_immutable_closure_record"}
    drift = compare_external_drift(root_path, record)
    return {
        "result": "captured",
        "reason": "immutable_closure_captured",
        "closure_sha256": record["sha256"],
        "file_count": len(record["files"]),
        "include_edge_count": len(record["includes"]),
        "external_drift": drift["result"],
        "external_drift_reason": drift["reason"],
    }
