# Scoped source and tune-evidence currentness (#647)

The stored presence/numeric receipt now binds component dependency manifest v2.
The underlying catalog/profile, table fingerprint, raw QC data and legacy
approval paths are unchanged. Previous receipts remain historical and must
be refreshed for current preflight, never rewritten.

The direct-import comparison uses the detached stored specification and
registered root identity from the same SQLite snapshot as the PVT rows.
It compares the bounded import observation with current nested literal INCLUDE
bytes and edges. A digest of that comparison binds currentness; missing,
changed, invalid or out-of-scope inputs remain explicit. A direct imported
revision whose observation cannot match receives an internal draft blocker.
Other origins receive an explicit non-direct-import reason, not a production
applicability verdict. Root file bytes may be read both by the existing
registry integrity check and by the lexical scanner; neither is an atomic
filesystem snapshot. Old imports are not backfilled. A matching observation
does not establish the actual parser-consumed bytes or full external closure.

Stored v1/v2 tuning records are semantically replayed using the existing
D4 reader, without rerunning EOS or disclosing raw lab inputs. The manifest
records the digest, per-check comparison result, and v2 positive-target
coverage and legacy aggregate states. A reconciled comparison is not an
engineering pass: even a tolerance miss may reconcile. Historic v1 has no
pair capture; missing or invalid records remain not evaluated. No new
severity, tolerance, acceptance eligibility or source authentication is
introduced. Artifact provenance and case/initialization gates remain separate.

Tests cover exact nested dependency drift with root bytes and PVT rows
unchanged, historical readback and stale preflight, incomplete observations,
tuning v1/v2 replay, malformed specs and no raw paths. Developer Guide,
Engineering Methods, Test Cases, Troubleshooting and future User Guide
readiness sections are planned; master review remains blocked pending
verified access and approval. No master or Command Reference edit.
