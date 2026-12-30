# Bounded supervisor worker exchange

M0A #446 / #709 — internal Linux candidate only. The earlier synthetic
prepared supervisor lab used a small input that fit in an ordinary pipe.
The fixed job contract (#708) allows verified input up to 4 MiB, so the
supervisor must deliver input and collect output concurrently rather than
block writing all input before reading output.

## Contract

The trusted supervisor owns a newly launched fixed child and its unused
binary stdin/stdout pipes exclusively. Launch selection, identity, working
directory, sanitized environment, discarded stderr and closed unrelated
descriptors belong to that supervisor, not the collector. There is no
request-controlled executable, operation, path, or identity selection.
The collector does not start processes, change permissions, or open the
database. It cannot attest the process launch configuration.

The collector uses nonblocking reads/writes and a selector under one
monotonic deadline (default 30 seconds, trusted bound at most 120 seconds).
The deadline starts at collection, not launch. Input and output each have
a 4 MiB limit. Return bounded bytes only after complete input writes to
the pipe, stdin closure, nonempty stdout EOF, and successful direct-child
exit within deadline. Delivery to a pipe does not establish consumption,
engineering validity, or source provenance. Submission still uses the
independently retained job, Core validation, seal and draft transaction.

## Refusal and recovery

Early input closure, malformed pipe setup, invalid limits, excess output,
empty output, failed exit, I/O error or deadline expiration never yields
eligible output. On refusal the collector attempts direct-child kill/reap
with a separate two-second cleanup bound and closes its pipe handles. If
cleanup cannot be confirmed, fail closed and do not proceed to submission
or retry until supervisor recovery. No success receipt is manufactured.
Core's prepared generation and existing exact-retry rules remain unchanged.
The supervisor must separately solve descendant containment and termination,
launch timeout, resource limits, and trusted configuration before deployment;
a direct-child exit/reap does not establish that descendants have stopped.

## Evidence and documentation

Synthetic regression tests include maximum-size input and output with
output-before-input backpressure, binary round-trip, excess/empty output,
early input pipe closure, nonzero exit, stalled read/write, stdout EOF with
a still-running worker, invalid bounds, and cleanup. The existing disposable
separate-UID prepared-generation lab now invokes this collector, without
changing its deployment/authority scope. Actual CI results are recorded
separately. No native desktop installation, privileges, production approval,
or field-model validation is established.

Developer Guide (supervisor I/O), Test Cases (regression evidence), and
Troubleshooting (refusal/recovery) changes planned for qualified launcher.
User Guide and Engineering Methods are not affected by this internal slice.
