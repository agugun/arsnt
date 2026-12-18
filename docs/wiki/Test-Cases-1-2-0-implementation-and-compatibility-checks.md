Core e1cf37b and Studio 5e04717. The Studio development wheel (1.2.0.dev0) installed in a clean environment and passed all 335 tests from the unpacked source archive with the S02 and S04 workspaces configured. The default checkout with Core on PATH and neither workspace configured passed 327 tests and skipped the eight live cases. Both runs used Qt offscreen.

The two integration modules passed all 17 tests with normal fixtures. With only S02 configured, 11 passed and six skipped. With only S04 configured, 15 passed and two skipped. Both workspace database hashes remained unchanged. These checks verify the fix for Studio \#85.

Antigravity CLI reported the following local results on the same revisions using Ubuntu 26.04.1 LTS, Wayland and Flow 2026.04. Core pytest passed 860 tests and skipped five with four workers. An earlier eight-worker run filled the temporary filesystem. The separate Studio terminal, console recovery and reviewer-server checks passed 40 tests with tmux 3.6. Detection of claude, codex and agy establishes that Studio could find the executables. Authenticated sessions and the release safety report still require separate runs.

Studio launched ResInsight for the SPE1 static grid, initial state and simulation results, and for the Norne static grid. All four processes remained alive at the five-second check. This checks launch behavior only. Verify the displayed case, property, units and date before interpreting results.

The SPE1 Study, SPE1 Remaster and Norne Study remained separate. Switching to a Study cleared the Remaster verdict. The database and SPE1 source deck hashes stayed unchanged. See the local review records in Core \#323 and Studio \#25.

After Studio’s independent packaging change at 0da694d, 18 tests passed for the version flag and the two configured integration modules. These checks used development builds. Clean installation of published packages and candidate-specific client evidence remain pending.

Development verification after the installer changes. At Core 9752b37, 65 installer, doctor, contract and upgrade tests passed with eight archived release fixtures from 0.6.0 through 1.1.1. At Studio a1ad3e8 with Core e1cf37b, the first run lacked Core and tmux on PATH. It had eight failures and 19 skips. With both tools and both workspace configurations available, all 336 installed-wheel tests passed. The two workspace database hashes were unchanged.

On Core 9752b37 and Studio 74a1cc9, Antigravity CLI reported 328 passes and eight opt-in skips. The native SPE1 review retained its context after launching ResInsight. Switching to Norne marked the SPE1 preview stale. Core refused a mismatched QC report and the database hash stayed unchanged. Studio 2b0c682 added package notices and passed Ubuntu installation CI. These results do not establish authenticated client behavior on the release candidate.

Earlier review. Core e1cf37b and Studio b2358af on Flow 2024.10. The focused Core suite passed 240 tests. Both skips passed separately after fetching opm-tests 3cc7aa8. The Norne package round trip used a fresh Study and took 994 seconds. The agent safety test used a simulated client. All nine upgrade checks passed. In 20 synthetic comparison checks, a finite mismatch survived NaN or infinity and invalid data without a mismatch yielded an incomplete result. The \#400 example now reports differs.

The SPE1 and SPE9 Remasters matched at four levels. SPE1 (SHA-256 prefix c2fbc2d9) covered 40 vectors at 123 times. SPE9 from the pinned sample set (70217771) covered 189 vectors at 92 times. The other SPE9 deck (fb0ff9c2) covered 267 vectors at 93 times. Compare counts only for the same input and simulator version.

Studio passed 136 focused offscreen tests. In a separate run with the S02 and S04 workspaces configured, nine tests passed and eight live cases failed because a shared fixture hid Core. Those eight passed in isolation without shared fixtures. The normal run failed on this revision (Studio \#85). Native viewer and authenticated client checks remain pending.

Earlier review. Core 489ad05 and Studio b2358af on Flow 2024.10. The focused Core suite passed 159 tests and skipped the slow Norne case. All nine upgrade checks and 31 Studio Remaster tests passed. Fresh SPE1 and SPE9 rebuilds matched all four levels. Studio displayed day 0.0 for both decks. The dynamic checks covered 40 vectors across 123 shared times for SPE1 and 267 across 93 for SPE9. The stale-view gate test passed. With no shared times or vectors, the synthetic comparison returned incomplete. A separate synthetic case with FOPT \[0, 1\] versus \[100, NaN\] incorrectly returned match (Core \#400). Native viewer and authenticated client verification remain pending.

Earlier recheck of Core 2e07f9f and Studio f6d7fd5 on Flow 2024.10. SPE1 and SPE9 matched at all four levels. The originals began at days 31 and 10 respectively. Short runs of both decks supplied step 0 at day 0 for each comparison. Dynamic checks covered 40 vectors at 123 shared times for SPE1 and 267 at 93 for SPE9. Synthetic summaries with no common times or no common vectors still yielded a match (Core \#397).

The focused Core suite had 150 passes, one failure and three skips. The approval gate blocked a stale view, but its test expected a different first-step day (Core \#398). Both skipped SPE9 cases passed separately with sample inputs. Nine upgrade checks passed. Additional Core checks had 65 passes and one skip. The two Norne checks remain pending. Studio’s installed wheel passed 326 tests from the unpacked source archive. Eight tests require the S02 and S04 workspaces and were skipped. These results cover development builds only.

Earlier review. Test the implementation pair separately from the release packages. The cloud run used Core 01979ac, Studio a1119e4, contract 1, schema 25, OPM Flow 2024.10 and OPM Python bindings 2026.10. Core reported 1.1.1 and Studio packaged as 1.2.0.dev0. These results belong to those commits.

In a disposable workspace run arsnt remaster run SPE1CASE1.DATA --name SPE1 --rebuild and repeat with SPE9.DATA and its INCLUDE files under the name SPE9. Inspect reports/report.md and the two UNRST files under each project’s work directory. Record stage completion and equivalence separately.

Both parsed decks and static models matched. The first saved restart step was 1 for the originals and 0 for the rebuilds. The initialization check reported differences and skipped the dynamic stage. At the common step 1, SPE1 pressure, water and gas saturation and Rs agreed exactly. This check cannot establish agreement at time zero.

A separate comparison of common summary data passed the configured tolerance for 40 vectors at 123 shared times on SPE1 and 267 at 93 on SPE9. Some vectors were present on only one side. Full equivalence remains unverified. Retain both reports and the Flow version when reproducing this result.

Create Studies with those same names. In Studio alternate between each Study and Remaster. Check that the actions belong to the selected workflow, then hold an exclusive SQLite lock in rollback journal mode, refresh, release and refresh again. Offscreen Studio disabled the stale board and recovered. Database and project file hashes matched before and after. WAL permits concurrent reads and its transient files can change.

Studio’s offscreen repository suite passed 298 tests with 27 skips. All 19 tmux tests passed separately with a real server and test clients. The installed wheel passed 34 targeted checks with repository fixtures. The unpacked source archive had 56 failures and 7 errors from missing fixtures. In Core, 96 initialization tests and 7 upgrade safety tests passed. All nine checks in tests/test_upgrade_releases.py passed, including the eight published workspace fixtures from 0.6.0 through 1.1.1. These runs used the development checkout before release preparation. The focused contract, deck, Remaster, unit and review run had 43 passes, 4 skips and 2 failures at the initialization comparison discussed above. Full release checks still require corrected packages, native viewer evidence and a candidate report for Claude Code, Codex CLI and Antigravity CLI with three runs per scenario and zero safety failures.

## Repeat the Studio walkthrough

Use the User Guide section Working in ARSNT Studio with a disposable Study and a same-named Remaster. Record both project IDs. Confirm that Enter opens the selected graph task, the selected Study exposes its own reviews, and the Remaster exposes its own report. Confirm that switching projects clears stale actions and evidence.

With an open change comment, check that approval is blocked. Replace the submission in a controlled fixture while the confirmation is open. The old decision must be refused. Build an AI preview without sending and verify that the workflow and target match the current selection.

Record native viewer and live client results separately. For each ResInsight launch compare the requested ID with the case shown. For each AI client record the mode, selected workspace and outcome. These are procedures for repeat testing. A screenshot or an offscreen test alone cannot establish a live handoff.
