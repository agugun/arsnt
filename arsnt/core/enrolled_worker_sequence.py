"""Uninstalled trusted-supervisor sequence for a fixed enrolled fluid job.

The owner supplies the protected Core channel and the fresh held worker
context. No request-selected executable, workspace, privileges or route is
provided. This is composition of existing candidates, not authorization.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import subprocess
import time
from typing import Callable, ContextManager, Protocol

from .cgroup_resources import WorkerResourceLimits
from .launcher_job import decode_launcher_job
from .native_worker_start import start_resource_limited_held_worker
from .worker_io import MAX_WORKER_SECONDS
from .worker_scope import collect_scoped_worker_output
from .supervisor_retention import SupervisorRetention


class EnrolledWorkerError(ValueError):
    """The sequence did not reach eligible submission."""


class EnrolledSubmitUnconfirmed(ValueError):
    """Submission attempted; reconcile before retry, never regenerate blindly."""

    def __init__(self, trusted_job: bytes, output: bytes):
        super().__init__("enrolled draft submission unconfirmed")
        # In-memory reconciliation material, not durable retention or a log.
        self.trusted_job = trusted_job
        self.output = output


class EnrolledFluidChannel(Protocol):
    """Owner-controlled channel to the fixed enrolled Core operations.

    Must invoke prepare_enrolled_job and submit_enrolled_job with independently
    provisioned settings under the trusted Core identity; not modeler callbacks.
    The channel owns finite transport deadlines and authenticates the Core
    response; the sequence checks the expected locked receipt shape.
    """

    def prepare(self, trusted_job: bytes) -> bytes: ...

    def submit(self, trusted_job: bytes, output: bytes) -> dict: ...


@dataclass(frozen=True, slots=True)
class HeldWorker:
    """Fresh owner-selected child and scope, held before untrusted execution."""
    proc: subprocess.Popen
    barrier_fd: int
    scope_fd: int
    expected_identity: tuple[int, int]


def run_enrolled_fluid_job(
    trusted_job: bytes, *, core: EnrolledFluidChannel,
    held_worker: Callable[[], ContextManager[HeldWorker]],
    limits: WorkerResourceLimits, timeout_seconds: float,
) -> dict:
    """Prepare, compute under verified limits/scope, then submit exact bytes.

    All inputs are trusted control-plane objects. The factory is called only
    after Core preparation and independent input identity verification. Its
    context must own the fresh scope, blocked child and barrier, close/reap
    them on every exit, and raise on unconfirmed recovery (never suppress an
    exception). It receives neither the job nor the input. The fixed worker
    receives only verified input through stdin after the start barrier.

    No output can be submitted before the scope gate and owner context both
    complete. No automatic retry, replacement scope, or alternate operation.
    A submission failure can be ambiguous: retain the exact job/output for
    reconciliation. This function does not provide durable supervisor storage.
    """
    output = _compute_enrolled_output(trusted_job, core=core, held_worker=held_worker,
                                      limits=limits, timeout_seconds=timeout_seconds)
    return _submit_enrolled_output(core, trusted_job, output)


def _validate_compute(trusted_job, timeout_seconds):
    job = decode_launcher_job(trusted_job)
    if (type(timeout_seconds) not in (int, float)
            or not 0 < timeout_seconds <= MAX_WORKER_SECONDS
            or not math.isfinite(timeout_seconds)):
        raise EnrolledWorkerError("invalid worker deadline")
    return job


def _compute_enrolled_output(trusted_job, *, core, held_worker, limits, timeout_seconds):
    job = _validate_compute(trusted_job, timeout_seconds)
    raw_input = core.prepare(trusted_job)
    if (type(raw_input) is not bytes or len(raw_input) != job.input_size_bytes
            or hashlib.sha256(raw_input).hexdigest() != job.input_sha256):
        raise EnrolledWorkerError("prepared input differs from retained job")

    eligible = False
    with held_worker() as worker:
        if type(worker) is not HeldWorker:
            raise EnrolledWorkerError("expected trusted held worker")
        with start_resource_limited_held_worker(
            worker.scope_fd, expected_identity=worker.expected_identity,
            limits=limits, proc=worker.proc, barrier_fd=worker.barrier_fd,
            deadline=time.monotonic() + 2,
        ) as scope:
            output = collect_scoped_worker_output(
                worker.proc, raw_input, scope=scope, timeout_seconds=timeout_seconds)
        eligible = True
    if not eligible:
        raise EnrolledWorkerError("worker completion unconfirmed")

    return output


def _submit_enrolled_output(core, trusted_job, output):
    try:
        receipt = core.submit(trusted_job, output)
        if (type(receipt) is not dict
                or set(receipt) != {"result", "version_id", "replayed", "acceptance_enabled"}
                or receipt["result"] != "recorded_draft"
                or type(receipt["version_id"]) is not int or receipt["version_id"] <= 0
                or type(receipt["replayed"]) is not bool
                or receipt["acceptance_enabled"] is not False):
            raise EnrolledWorkerError("invalid or unlocked Core receipt")
        return receipt
    except Exception as exc:
        raise EnrolledSubmitUnconfirmed(trusted_job, output) from exc



def run_retained_enrolled_fluid_job(
    trusted_job: bytes, *, journal: SupervisorRetention, core: EnrolledFluidChannel,
    held_worker: Callable[[], ContextManager[HeldWorker]],
    limits: WorkerResourceLimits, timeout_seconds: float,
) -> dict:
    """New uninstalled retained sequence; no compute or submit without journal.

    A durable reservation prevents automatic new computation on the same
    generation. Only confirmed collection AND owner cleanup can mark ready.
    Retention refusal does not attempt submission. Explicit recovery is the
    only next action after an uncertain result.
    """
    job = _validate_compute(trusted_job, timeout_seconds)
    if type(journal) is not SupervisorRetention:
        raise EnrolledWorkerError("expected owner-selected retention journal")
    journal.reserve(trusted_job)
    output = _compute_enrolled_output(trusted_job, core=core, held_worker=held_worker,
                                      limits=limits, timeout_seconds=timeout_seconds)
    journal.retain_completed(trusted_job, output)
    retained_job, retained_output = journal.load_ready(job.generation_id)
    if retained_job != trusted_job or retained_output != output:
        raise EnrolledWorkerError("retention differs from completed generation")
    return _submit_enrolled_output(core, retained_job, retained_output)


def reconcile_retained_fluid_job(
    generation_id: str, *, journal: SupervisorRetention, core: EnrolledFluidChannel,
) -> dict:
    """Explicit owner-selected recovery only; no worker, prepare or refresh.

    Core is the authoritative outcome ledger. Whether the previous response
    was lost before or after commit, only the exact retained bytes are retried.
    """
    if type(journal) is not SupervisorRetention:
        raise EnrolledWorkerError("expected owner-selected retention journal")
    job, output = journal.load_ready(generation_id)
    return _submit_enrolled_output(core, job, output)
