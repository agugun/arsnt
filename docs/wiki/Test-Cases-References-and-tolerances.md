Every number `arsnt verify` checks has a reference, a tolerance and the reason for that tolerance. They are written in `arsnt/verify/references.json`, versioned with the code: a change that moves a reference says so in its pull request and in the CHANGELOG. The other checks are PASS or FAIL: a value read back as stored, a gate that stops, a file in its place.

| Case | Value | Reference | Tolerance | Why |
| --- | --- | --- | --- | --- |
| TC-08 | initial FOIP, FGIP, FWIP | 89.33 million, 11.39 billion, 442.1 million Sm3 | ±0.1 % | Flow's initialisation is deterministic for one deck; the room is for Flow versions; the initial state is accepted on this match in verify's own workspace |
| TC-08 | initial FPR | 327.03 bar | ±0.1 bar | as the volumes in place; the datum is the deck's EQLNUM 5, 3060 m at 337 bar |
