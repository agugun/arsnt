"""Internal bounded Linux worker I/O, not a launcher or authorization mechanism.

The trusted supervisor exclusively owns a freshly launched fixed child, its
pipes and its lifecycle. This module neither chooses nor spawns a command.
"""
from __future__ import annotations

import math
import os
import selectors
import subprocess
import sys
import time

from .artifact_admission import MAX_ARTIFACT_BYTES

MAX_WORKER_SECONDS = 120
_CLEANUP_SECONDS = 2
_CHUNK = 65536


class WorkerIOError(ValueError):
    """No output is eligible for submission on any worker I/O refusal."""


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise WorkerIOError("worker deadline exceeded")
    return remaining


def _collect(proc, raw, deadline):
    source, sink = proc.stdout, proc.stdin
    sent = 0
    result = bytearray()
    with selectors.DefaultSelector() as sel:
        os.set_blocking(sink.fileno(), False)
        os.set_blocking(source.fileno(), False)
        sel.register(sink, selectors.EVENT_WRITE)
        sel.register(source, selectors.EVENT_READ)
        while sel.get_map():
            ready = sel.select(_remaining(deadline))
            if not ready:
                raise WorkerIOError("worker deadline exceeded")
            for key, _ in ready:
                _remaining(deadline)
                if key.fileobj is sink:
                    try:
                        count = os.write(sink.fileno(), raw[sent:sent + _CHUNK])
                    except BlockingIOError:
                        continue
                    except BrokenPipeError as exc:
                        raise WorkerIOError("worker closed input early") from exc
                    if count <= 0:
                        raise WorkerIOError("worker input write failed")
                    sent += count
                    if sent == len(raw):
                        sel.unregister(sink)
                        sink.close()
                else:
                    try:
                        chunk = os.read(source.fileno(), min(_CHUNK, MAX_ARTIFACT_BYTES + 1 - len(result)))
                    except BlockingIOError:
                        continue
                    if not chunk:
                        sel.unregister(source)
                        source.close()
                    else:
                        result.extend(chunk)
                        if len(result) > MAX_ARTIFACT_BYTES:
                            raise WorkerIOError("worker output byte bound")
        if sent != len(raw):
            raise WorkerIOError("incomplete worker input delivery")
    try:
        status = proc.wait(timeout=_remaining(deadline))
    except subprocess.TimeoutExpired as exc:
        raise WorkerIOError("worker deadline exceeded") from exc
    _remaining(deadline)
    if status != 0:
        raise WorkerIOError("worker failed")
    if not result:
        raise WorkerIOError("empty worker output")
    return bytes(result)


def collect_worker_output(proc: subprocess.Popen, raw_input: bytes, *,
                          timeout_seconds: float = 30) -> bytes:
    """Own fresh binary pipes until success or refusal; return bounded bytes only.

    Caller must launch a fixed worker with pipe stdin/stdout, discarded stderr,
    closed unrelated descriptors, approved identity, and no concurrent pipe
    use. Deadline starts at collection, not process creation. Complete writes
    prove delivery to the pipe, not consumption or engineering provenance.
    Direct-child cleanup is bounded; containment of descendants is a separate
    deployment prerequisite. Do not submit or retry on uncertain cleanup.
    """
    if not isinstance(proc, subprocess.Popen):
        raise WorkerIOError("expected supervisor-owned child")
    try:
        if not sys.platform.startswith("linux"):
            raise WorkerIOError("Linux worker collection only")
        if type(raw_input) is not bytes or not 1 <= len(raw_input) <= MAX_ARTIFACT_BYTES:
            raise WorkerIOError("worker input byte bound")
        if (type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= MAX_WORKER_SECONDS
                or not math.isfinite(timeout_seconds)):
            raise WorkerIOError("invalid worker deadline")
        if (proc.stdin is None or proc.stdout is None or proc.stderr is not None or proc.text_mode
                or proc.stdin.closed or proc.stdout.closed):
            raise WorkerIOError("expected fresh binary worker pipes and discarded stderr")
        return _collect(proc, raw_input, time.monotonic() + timeout_seconds)
    except OSError as exc:
        raise WorkerIOError("worker pipe I/O failed") from exc
    finally:
        _reap_worker(proc)


def _reap_worker(proc):
    """Close pipes and reap the exclusively supervisor-owned direct child."""
    try:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=_CLEANUP_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkerIOError("worker cleanup unconfirmed") from exc
    finally:
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()
