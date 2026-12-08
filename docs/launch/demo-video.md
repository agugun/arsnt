# The demo video: shot list

About 2½ minutes, for the top of the README (#148). It shows one thing: **a study goes from raw field data to a Flow
run, and the engineer decides each step.** Recorded on the Troll West sample study, so anyone can repeat it
(User Guide › Learn with the sample data).

## Before recording

- The version being released, not the last one: before the release, the clone (`arsnt mode dev`, after
  `git pull` and `arsnt mode sync`); `arsnt --version` says which.
- A fresh workspace (`arsnt workspace create ~/demo-ws`) with the sample data already fetched ("get the sample
  data"), so no download is on screen.
- The AI tool set up in it and trusted (Antigravity: `agy` in the workspace, trust it). In the rehearsal, allow
  each tool for the project the first time it asks, so no permission prompt is on screen while recording.
- The AI tool in a terminal on the left, about 100 columns, a large font (18 pt or more); a second terminal for your
  decisions; the browser and ResInsight open behind.
- Do the whole study once before recording: the runs then take the time you expect. Record each scene on its own
  and cut the waits (model builds, the Flow run): the video shows what happens, not how long it takes.
- No sound needed; a caption per scene (the bold line below) is enough. 1920 × 1080, MP4, under 10 MB if you can
  (GitHub plays an uploaded MP4 in the README up to 10 MB on a free account, 100 MB on a paid one).

## Scenes

| # | Time | Caption | On screen |
| --- | --- | --- | --- |
| 1 | 0:00–0:10 | **ARSNT: a reservoir study, from raw data to a simulation run, with an AI agent** | The README's top, then the AI tool starting in the workspace. |
| 2 | 0:10–0:30 | **You ask; the agent reads it back; you start it** | Type *"start the Troll West sample study"*. The agent reads the study back (TW1: thin oil leg, two horizontal producers, 10 years) and, on your yes, gives you the command. In the second terminal: `arsnt study init TW1 --sample troll-west` (no agent starts a study, #256). Show the inbox filling: PVT report, SCAL, tops, logs, surveys, the plan. Back to the agent: *"started"*. |
| 3 | 0:30–0:50 | **The data is loaded and checked, with what's missing said plainly** | The data step: the warnings (wells with tops but no logs, tops outside the grid), then "fluid, geo and well ready". |
| 4 | 0:50–1:15 | **The fluid model misses tolerance: the agent stops and asks you** | The fluid step stops on Bo and Rs. Open its QC report (the summary table, the two lines *OUTSIDE tolerance*). Say *"accept the tolerance miss"*. |
| 5 | 1:15–1:40 | **You review each model in the workbench** | The geo model's review workbench: the QC strip (0 fail, 3 warn), the Section tab through 31/2-1 with the contacts, pin a comment on a cell. |
| 6 | 1:40–1:55 | **Only you can approve: in your terminal, not the agent's** | In the second terminal: `arsnt review approve geo 1`, its prompt, your yes. Back to the agent: *"approved"*. Cut through res and well the same way. |
| 7 | 1:55–2:15 | **The deck is built and initialised; you accept its initial state** | The deck's summary (about 201 million Sm3 in place, 158 bar), *"show the initial state in ResInsight"*: the oil saturation in 3D. Accept it in your terminal. |
| 8 | 2:15–2:35 | **OPM Flow runs the 10 years** | The run finishing; the agent's summary (about 40 Sm3/day of oil, 147 bar, water cut 0.88), then the results in ResInsight. |
| 9 | 2:35–2:45 | **Free and open source. Install with one command.** | The README's install commands and the link: github.com/agugun/arsnt. |

## After recording

1. Edit the README on GitHub (the pencil on `README.md`, on a branch for a pull request), and drag the MP4 onto the
   line of the comment *"The demo video"* near the top: GitHub uploads it and writes its link. Remove the comment.
2. Add the ResInsight screenshot from scene 7 or 8 as `docs/assets/resinsight.png`, the README table's third column
   (the comment under the table says where).
