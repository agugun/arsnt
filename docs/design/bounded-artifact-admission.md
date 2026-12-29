# Bounded artifact admission (M0A, #691)

## Scope

This internal Linux primitive admits one nonempty immutable Python bytes value
of at most 4 MiB into a content-addressed store. The launcher must choose,
protect and pre-open the store directory and pass its directory descriptor.
The directory must belong to the effective Core UID and have mode 0700.
No request-supplied filesystem path, filename or directory is accepted.
The caller supplies an expected lowercase SHA-256 digest; matching that digest
checks integrity, not authorization or engineering validity. The transport must
enforce its own bounds before allocating the bytes.

## Publication and readback

- Derive the destination name from the verified bytes' SHA-256 digest.
- Write an exclusive staging file in the trusted directory, set mode 0400,
  and synchronize the file before publication.
- Publish by a directory-relative hard link without replacing an existing
  destination; remove the staging name.
- Verify the destination using a no-follow, nonblocking open and descriptor
  metadata checks (regular file, Core owner, mode 0400, one link, exact size);
  ensure the descriptor and directory entry still refer to the observed
  stable object. Read back the exact bounded bytes and check their digest.
- Synchronize the directory before returning a frozen digest/size receipt.
  Repeating an identical admission verifies the existing object rather than
  replacing it. A corrupt existing object, alias, symlink or nonregular
  object is refused, not repaired or overwritten.

## Trust boundary and failures

Mode checks are necessary but not sufficient. The launcher must protect the
directory, its ancestors, descriptor provisioning, configuration and Core
identity. A process running as Core's UID (or privileged OS administrator)
can still change files; this primitive does not establish OS isolation.
The receipt does not authorize an operation, approve artifacts, prove source
provenance, or establish engineering quality. A downstream consumer must use
verified bytes, not reopen an untrusted path or infer trust from a receipt.

A staging failure is cleaned up on the normal exception path where possible.
A cleanup failure or crash can leave a staging entry; directory sync failure
after publication can leave an unreferenced complete object without a
successful receipt. Identical retries verify rather than replace. Concurrent
publication may transiently refuse a destination with an outstanding staging
hard link. Refusal is safe; retry and recovery orchestration are not provided.
There is no atomicity guarantee with any database transaction, and no crash
recovery or garbage collector in this slice.

The parser-consumed root/INCLUDE closure capture from #657 is unchanged.
Archive, multi-file closure, result/render admission, binding to a draft
generation and protected approval/decision persistence remain separate work.
There is no new public dispatch, provider, Studio interface, or live invocation.

## Verification and documentation

Local Linux: 12 focused unittest cases covering accepted bytes and exact retry,
bounds/types/digest, private store checks, existing corrupt or unsafe
destinations, staging failure and directory-sync failure. The tests exercise
the primitive, not OS identity isolation or a complete production workflow.
Record the final integrated admission contract in the Developer Guide, test
cases and troubleshooting guidance when that workflow is enabled; no User
Guide or Engineering Methods changes are required for this internal slice.
