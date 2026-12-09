# The demo video: shot list

About 2½ minutes, for the top of the README (#148). It shows one thing: **a real field's study goes to a Flow run and
a history match, and the engineer decides each step.** Recorded on the Norne sample study, so anyone can repeat it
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
| 2 | 0:10–0:30 | **You ask; the agent reads it back; you start it** | Type *"start the Norne sample study"*. The agent reads the study back (NORNE: from its deck, 1997–2006, matched against its history) and, on your yes, gives you the command. In the second terminal: `arsnt study init NORNE --sample norne` (no agent starts a study, #256). Show the inbox: the deck and its INCLUDE files. Back to the agent: *"started"*. |
| 3 | 0:30–0:50 | **The deck is read and checked, with what it holds said plainly** | The data step: 46 × 112 × 22 cells, 36 wells, the period; the warnings (keywords carried verbatim), then "all four modelers ready". |
| 4 | 0:50–1:15 | **Each model is rebuilt and waits for you** | The fluid model built from the deck's tables; open its QC report. The agent stops: the approval is yours. |
| 5 | 1:15–1:40 | **You review each model in the workbench** | The geo model's review workbench: the QC strip, the Section tab through a well with the contacts, pin a comment on a cell. |
| 6 | 1:40–1:55 | **Only you can approve: in your terminal, not the agent's** | In the second terminal: `arsnt review approve geo 1`, its prompt, your yes. Back to the agent: *"approved"*. Cut through res and well the same way. |
| 7 | 1:55–2:15 | **The deck is built and initialised; you accept its initial state** | The deck's summary (oil in place, the average pressure), *"show the initial state in ResInsight"*: the oil saturation in 3D. Accept it in your terminal. |
| 8 | 2:15–2:35 | **OPM Flow runs 1997–2006, against Norne's history** | The run finishing (about 5 minutes, cut); the history matcher's misfit well by well, then the results in ResInsight. |
| 9 | 2:35–2:45 | **Free and open source. Install with one command.** | The README's install commands and the link: github.com/agugun/arsnt. |

## After recording

1. Edit the README on GitHub (the pencil on `README.md`, on a branch for a pull request), and drag the MP4 onto the
   line of the comment *"The demo video"* near the top: GitHub uploads it and writes its link. Remove the comment.
2. Add the ResInsight screenshot from scene 7 or 8 as `docs/assets/resinsight.png`, the README table's third column
   (the comment under the table says where).
