"""Bounded lexical INCLUDE observations around import, not parser-consumed bytes.

Unlike init_view's supplemental scanner (designed for a Flow dry run), this
scanner observes the root and nested literal INCLUDEs even when missing or
unreadable. Its deliberately bounded grammar and external-file restrictions
are diagnostic only; the importer retains authority over deck parsing.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat

SCHEMA = "arsnt.import_source_observation.v1"
SNAPSHOT_SCHEMA = "arsnt.import_include_observation.v1"
SPEC_KEY = "import_source_observation"
SCOPE = "root_and_case_root_relative_literal_include_observation"
LIMITS = {"files": 512, "edges": 4096, "depth": 64, "bytes": 512 << 20, "line_bytes": 1 << 20}
_NOT_EVALUATED = ["actual_parser_reads", "atomic_filesystem_snapshot", "binary_external_dependencies",
                  "pvt_derivation", "case_dependencies", "solver_validation", "engineering_acceptance"]
_UNSUPPORTED = {"PATHS", "IMPORT", "GDFILE", "RESTART", "SKIP", "SKIP100", "SKIP300", "SKIPREST", "ENDSKIP"}
_WATCH = re.compile(rb"\b(?:INCLUDE|PATHS|IMPORT|GDFILE|RESTART|SKIP\w*|ENDSKIP|END)\b", re.I)
_SHA = re.compile(r"[0-9a-f]{64}")


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                                     allow_nan=False).encode("ascii")).hexdigest()


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _tokens(line):
    """One line's tokens, quotes kept distinct from slashes and comments.

    Multiline/escaped names are outside this grammar, not silently truncated.
    """
    out, i = [], 0
    while i < len(line):
        c = line[i]
        if c.isspace():
            i += 1
        elif line.startswith("--", i):
            break
        elif c in "'\"":
            end = line.find(c, i + 1)
            if end == -1 or line[end + 1:end + 2] == c:
                return None
            out.append((line[i + 1:end], True))
            i = end + 1
        elif c == "/":
            out.append(("/", False))
            i += 1
        else:
            end = i + 1
            while end < len(line) and not line[end].isspace() and line[end] not in "/'\"" \
                    and not line.startswith("--", end):
                end += 1
            out.append((line[i:end], False))
            i = end
    return out


def _relative(raw):
    name = raw.strip().replace("\\", "/")
    # Do not interpret aliases, absolute/external paths or lexical traversal.
    if not name or any(ord(c) < 32 for c in name) or any(c in name for c in "$*?%"):
        return None, "unsupported_include_name"
    if name.startswith("/") or PureWindowsPath(name).drive or ".." in name.split("/"):
        return None, "external_include_name"
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if not parts:
        return None, "unsupported_include_name"
    return "/".join(parts), None


def _failed_snapshot():
    return {"schema": SNAPSHOT_SCHEMA, "scope": SCOPE, "root_locator_sha256": None,
            "limits": dict(LIMITS), "files": [], "includes": [],
            "issues": [{"file_id": "", "reason": "diagnostic_capture_error"}], "result": "not_evaluated"}


def observe(deck_path):
    """Diagnostic failure must not change an existing import or review gate."""
    try:
        return _observe(deck_path)
    except Exception:
        # No exception text (it can contain source paths); still retain the
        # fact that this optional diagnostic failed. Interrupts propagate.
        return _failed_snapshot()


def _observe(deck_path):
    """Hash bounded ordinary-file bytes and lexical INCLUDE occurrences, read-only.

    Path identities are hashes (no path strings or filesystem error text in
    evidence). Lexical paths are relative to the original deck's directory,
    including directives in nested files. Unsupported syntax makes the
    observation incomplete without altering the legacy import outcome.
    """
    files, edges, issues = [], [], set()
    seen, active = set(), set()
    limits = dict(LIMITS)
    budget = limits["bytes"]

    def issue(file_id, reason):
        issues.add((file_id, reason))

    def read_file(path, rel, depth):
        nonlocal budget
        fid = _sha_text(rel)
        if rel in active:
            issue(fid, "include_cycle")
            return
        if rel in seen:
            return
        if depth > limits["depth"] or len(files) >= limits["files"]:
            issue(fid, "include_scan_limit")
            return
        seen.add(rel)
        active.add(rel)
        row = {"file_id": fid, "sha256": None, "size_bytes": None}
        files.append(row)
        pending = None
        requests = []
        ended = False
        fd = None
        try:
            # Refuse to scan symlinked directories or files (including the root).
            # The parser's existing behavior is untouched; do not read unknown targets.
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
            if _signature(opened) != _signature(before):
                issue(fid, "source_changed_during_read")
                return
            digest, count = hashlib.sha256(), 0
            with os.fdopen(fd, "rb", closefd=False) as stream:
                number = 0
                while raw := stream.readline(limits["line_bytes"] + 1):
                    number += 1
                    count += len(raw)
                    budget -= len(raw)
                    if len(raw) > limits["line_bytes"] or budget < 0:
                        issue(fid, "include_byte_or_line_limit")
                        return
                    digest.update(raw)
                    # Avoid tokenizing large numeric grids; still hash every byte.
                    if b"\0" in raw:
                        issue(fid, "nontext_source")
                    if pending is None and not _WATCH.search(raw) and b"'" not in raw and b'"' not in raw:
                        if ended and raw.strip() and not raw.lstrip().startswith(b"--"):
                            issue(fid, "text_after_end")
                        continue
                    tokens = _tokens(raw.decode("latin-1"))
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
                            if not quoted and word in _UNSUPPORTED:
                                issue(fid, "unsupported_directive_" + word.lower())
                            if not quoted and word == "END":
                                ended = True
                            # An INCLUDE-like unquoted token elsewhere may be a syntax the scanner cannot parse.
                            if any(not q and t.upper() in _UNSUPPORTED | {"INCLUDE"} for t, q in tokens[1:]):
                                issue(fid, "ambiguous_directive_position")
                            continue
                        pending = (number, [])
                        tokens = tokens[1:]
                    start, record = pending
                    slash = next((i for i, tok in enumerate(tokens) if tok == ("/", False)), None)
                    record.extend(tokens if slash is None else tokens[:slash])
                    if len(record) > 1 or (slash is not None and (len(record) != 1 or tokens[slash + 1:])):
                        issue(fid, "unsupported_include_record")
                        pending = None
                    elif slash is not None:
                        name, _quoted = record[0]
                        # A non-ASCII path's byte encoding is parser/platform-dependent.
                        if not name.isascii():
                            target, error = None, "unsupported_include_name"
                        else:
                            target, error = _relative(name)
                        target_id = _sha_text(target if target is not None else "unsupported:" + name)
                        if len(edges) + len(requests) >= limits["edges"]:
                            issue(fid, "include_edge_limit")
                        else:
                            requests.append(({"parent_file_id": fid, "line": start, "target_file_id": target_id}, target))
                        if error:
                            issue(fid, error)
                        pending = None
            if pending is not None:
                issue(fid, "unterminated_include_record")
            after = os.fstat(fd)
            if (_signature(after) != _signature(opened) or count != after.st_size or
                    path.resolve(strict=True) != path or _signature(path.lstat()) != _signature(after)):
                issue(fid, "source_changed_during_read")
                return
            row.update(sha256=digest.hexdigest(), size_bytes=count)
            # Follow dependencies only after a stable read of the parent's bytes.
            for edge, target in requests:
                if len(edges) >= limits["edges"]:
                    issue(fid, "include_edge_limit")
                    break
                edges.append(edge)
                if target is not None:
                    read_file(root.parent / target, target, depth + 1)
        except FileNotFoundError:
            issue(fid, "source_missing")
        except (OSError, ValueError, RuntimeError):
            issue(fid, "source_unreadable")
        finally:
            if fd is not None:
                os.close(fd)
            active.discard(rel)

    root_identity = None
    try:
        root = Path(deck_path).absolute()
        root_identity = _sha_text(str(root))
        read_file(root, root.name, 0)
    except (TypeError, ValueError, OSError, RuntimeError):
        issue("", "source_unreadable")
    return {"schema": SNAPSHOT_SCHEMA, "scope": SCOPE, "root_locator_sha256": root_identity,
            "limits": limits, "files": files, "includes": edges,
            "issues": [{"file_id": fid, "reason": reason} for fid, reason in sorted(issues)],
            "result": "observed" if files and not issues else "not_evaluated"}


def record_import(before, after):
    """Observed brackets; equality does not prove byte identity at parse time."""
    if before["result"] != "observed" or after["result"] != "observed":
        result, reason = "not_evaluated", "incomplete_include_observation"
    elif before != after:
        result, reason = "not_evaluated", "source_observation_changed_during_import"
    else:
        result, reason = "observed_consistent", "scoped_observations_match"
    return _record(before, after, result, reason)


def _record(before, after, result, reason):
    body = {"schema": SCHEMA, "scope": SCOPE, "result": result, "reason": reason,
            "before": before, "after": after, "not_evaluated": list(_NOT_EVALUATED),
            "engineering_acceptance": "not_evaluated"}
    return {**body, "sha256": _digest(body)}


def capture_import(before, after):
    """Best-effort recording for the existing import path."""
    try:
        return record_import(before, after)
    except Exception:
        failed = _failed_snapshot()
        return _record(failed, failed, "not_evaluated", "incomplete_include_observation")


def _unavailable(reason):
    return {"schema": SCHEMA, "result": "not_evaluated", "reason": reason,
            "engineering_acceptance": "not_evaluated"}


def _observed_shape(snapshot):
    """Minimal structural requirements for a completed scoped observation."""
    if not isinstance(snapshot, dict) or set(snapshot) != {
            "schema", "scope", "root_locator_sha256", "limits", "files", "includes", "issues", "result"}:
        return False
    if snapshot["schema"] != SNAPSHOT_SCHEMA or snapshot["scope"] != SCOPE or snapshot["result"] != "observed" or \
            snapshot["issues"] != [] or snapshot["limits"] != LIMITS or not isinstance(snapshot["files"], list) or \
            not snapshot["files"] or not isinstance(snapshot["includes"], list):
        return False
    valid_sha = lambda x: isinstance(x, str) and bool(_SHA.fullmatch(x))
    if not valid_sha(snapshot["root_locator_sha256"]):
        return False
    ids = set()
    for row in snapshot["files"]:
        if not isinstance(row, dict) or set(row) != {"file_id", "sha256", "size_bytes"} or \
                not valid_sha(row["file_id"]) or not valid_sha(row["sha256"]) or \
                type(row["size_bytes"]) is not int or row["size_bytes"] < 0 or row["file_id"] in ids:
            return False
        ids.add(row["file_id"])
    for edge in snapshot["includes"]:
        if not isinstance(edge, dict) or set(edge) != {"parent_file_id", "target_file_id", "line"} or \
                not valid_sha(edge["parent_file_id"]) or not valid_sha(edge["target_file_id"]) or \
                edge["parent_file_id"] not in ids or edge["target_file_id"] not in ids or \
                type(edge["line"]) is not int or edge["line"] <= 0:
            return False
    return True


def compare_current(deck_path, spec, registered_root_sha256=None):
    """Read-only comparison; never manufacture a historical import observation."""
    if not isinstance(spec, dict) or SPEC_KEY not in spec:
        return _unavailable("import_observation_missing")
    record = spec[SPEC_KEY]
    try:
        if not isinstance(record, dict):
            return _unavailable("invalid_import_observation")
        # Equality to the canonical record also validates the known top-level
        # fields, schema, status/reason and digest. It isn't authentication.
        if record != record_import(record["before"], record["after"]):
            return _unavailable("invalid_import_observation")
        if record["result"] != "observed_consistent":
            return _unavailable(record["reason"])
        before = record["before"]
        if not _observed_shape(before):
            return _unavailable("invalid_or_unsupported_import_observation")
        if registered_root_sha256 is not None and registered_root_sha256 != before["files"][0]["sha256"]:
            return _unavailable("registered_root_differs_from_import_observation")
    except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
        return _unavailable("invalid_import_observation")
    current = observe(deck_path)
    if current["result"] != "observed":
        result, reason = "not_evaluated", "current_include_observation_incomplete"
    elif current != before:
        result, reason = "differs_from_observation", "current_source_observation_differs"
    else:
        result, reason = "matches_observation", "current_scoped_observation_matches"
    return {"schema": SCHEMA, "result": result, "reason": reason, "current": current,
            "import_observation_sha256": record["sha256"], "engineering_acceptance": "not_evaluated"}


def read_fluid_import_observation(con, version_id):
    """Compare a direct imported fluid revision via its registered root; no DB writes."""
    row = con.execute("SELECT v.origin, v.spec_json, f.path, f.kind, f.sha256 FROM fluid_model_versions v "
                      "LEFT JOIN files f ON v.source_deck_file_id=f.id WHERE v.id=?", (version_id,)).fetchone()
    if row is None:
        raise LookupError(f"fluid version {version_id} not found")
    origin, spec, path, kind, sha = row
    try:
        spec = json.loads(spec) if spec else {}
    except (ValueError, TypeError, RecursionError):
        spec = None
    return compare_registered(origin, spec, path, kind, sha)


def compare_registered(origin, spec, path, kind, sha):
    """Project a detached registry/spec snapshot without another database read."""
    if origin != "imported":
        return _unavailable("not_direct_deck_import")
    if not isinstance(spec, dict):
        return _unavailable("invalid_import_observation")
    if SPEC_KEY not in spec:
        return _unavailable("import_observation_missing")
    if kind != "deck" or not isinstance(path, str) or not os.path.isabs(path) or \
            not isinstance(sha, str) or not _SHA.fullmatch(sha):
        return _unavailable("registered_root_unavailable")
    return compare_current(path, spec, registered_root_sha256=sha)
