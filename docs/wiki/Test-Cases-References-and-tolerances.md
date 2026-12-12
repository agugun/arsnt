![Test Cases illustration 5](images/test-cases-005-3f07f0f05d77.png)

*Figure T-5. Reference comparison and tolerances.*

The default suite is selected by [<u>CASES</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/verify/__init__.py), not the module's introductory comment: TC-02, TC-06, NORNE-ECL and SPE3-ECL. Report-only comparisons use \|measured−reference\| ≤ tolerance; NOTE/MOVED does not fail a case. Static and initialization round-trip array comparisons use maximum absolute error normalized by max(\|reference array\|, 10⁻³⁰), default 10⁻⁶; dynamic default 10⁻⁴. These thresholds refer to test reproducibility, not calibrated field accuracy. See [<u>references.json</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/verify/references.json) and [<u>roundtrip.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/deck/roundtrip.py#L1-L32).

Every number `arsnt verify` checks has a reference, a tolerance and the reason for that tolerance. They are written in `arsnt/verify/references.json`, versioned with the code: a change that moves a reference says so in its pull request and in the CHANGELOG. The other checks are PASS or FAIL: a value read back as stored, a gate that stops, a file in its place.

| Case | Value | Reference | Tolerance | Why |
|----|----|----|----|----|
| TC-08 | initial FOIP, FGIP, FWIP | 89.33 million, 11.39 billion, 442.1 million Sm3 | ±0.1 % | Flow's initialisation is deterministic for one deck; the room is for Flow versions; the initial state is accepted on this match in verify's own workspace |
| TC-08 | initial FPR | 327.03 bar | ±0.1 bar | as the volumes in place; the datum is the deck's EQLNUM 5, 3060 m at 337 bar |

**Tolerance interpretation and traceability**

A numerical reference may be an analytical or synthetic known answer, an earlier deterministic result, or another simulator's output. A reference comparison is not necessarily an independent physical measurement. Use the recorded absolute or relative tolerance, units, variables and time range; document any keyword changes or solver options that affect comparability. Keep reference changes traceable to the release and its rationale, and distinguish observed field history from deck-derived or engineered inputs.
