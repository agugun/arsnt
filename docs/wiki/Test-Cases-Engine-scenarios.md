Five scenarios check the deck path, the views, the reviews and history matching on the open decks SPE9 and Norne; each has its own page in `testing/`.

| Scenario | What it proves | Data | Script | Time |
| --- | --- | --- | --- | --- |
| SPE9 reverse loop (`spe9-reverse-loop.md`) | A deck read into study input gives the same models and the same deck; running it gives the same results | SPE9 | `spe9_loop.sh` | under a minute |
| Geo static view (`geo-static-view.md`) | The geo model opens in ResInsight before any run, and equals the deck's own INIT | SPE9, Norne | `geo_static_view.sh`, `geo_static_check.py` | about 25 s; largest difference 2.4e-7 |
| Initialisation view (`init-view.md`) | The rebuilt deck initialises as its models say, exactly as the source deck does; the initial-state gate | hello, SPE9, Norne | `init_view.sh`, `init_view_check.py` | about 45 s |
| Review loops (`geo-review.md`) | Engineer and agents go back and forth in the review workbench: comments, replies, proposals built, what-if previews | hello models | `geo_review_loop.sh`, `geo_review_check.py` | about 50 s |
| History matching on Norne (`history-match-norne.md`) | The history matcher on a real field: misfit against Norne's 1997–2006 history, a sensitivity on PERMX and faults | Norne | `hm_norne.py` | about 45 min; reported, not a pass mark |

Under all of them, the `pytest` suite (323 tests, 6 skipped) checks the same logic on small decks; it runs on every pull request in GitHub Actions, with OPM Flow from Docker.
