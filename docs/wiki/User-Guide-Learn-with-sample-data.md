Before you use your own data, take one study through on ARSNT's sample data: open data whose answers are known, so you can see what each step does and what it should give. Each data set is open data with clear terms (OPM's decks and Equinor's Volve); ARSNT downloads it from its source (Volve: from Equinor's share on Databricks, with your own Databricks login) and checks it against a sha256. It never redistributes the files.

## Choose a sample

Start with **SPE1**: a real published problem (Odeh, 1981) that goes through the whole workflow, from reading its deck to a run, in under a minute of machine time, with a 400 KB download and no account. Then take **Norne**, a real field with its history to match. Ask your AI tool "which sample should I start with?", or run `arsnt samples studies`:

| Sample | What you learn | Download | Disk | Needs | Machine time |
|----|----|----|----|----|----|
| spe1 (recommended) | The whole workflow, 300 cells | 400 KB | 24 MB | nothing more | under a minute |
| spe9 | A heterogeneous field with 26 wells | 500 KB | 27 MB | nothing more | under a minute |
| norne | A real field: history match and forecast | 60 MB | 485 MB | nothing more | about 6 min |
| spe10 | A large model: 1.1 million cells | 77 MB | 970 MB | 8 GB of memory | about 40 min |

The times are the machine's, measured with every step on one 16-thread computer; your reviews come on top. The disk is the study's, after its run. `arsnt samples studies <sample>` says everything about one before you start it: its source, licence, credit and whether its data is here. `arsnt study init <name> --sample <sample>` starts it, its inbox filled; `--sample` alone starts SPE1. A sample whose data isn't here says the command that fetches it and how much it downloads. The SPE1, SPE9 and SPE10 studies run the same steps as Norne's below, with the deck's own name in the data step. SPE10 sets its own OPM Flow option, because Flow refuses its published saturation end-points by a rounding.

## Get the sample data

Ask your AI tool:

`> what sample data is there?`

The agent lists each data set: what it is, where it comes from, its licence and credit, and whether you have it already.

`> get the sample data for the Norne study`

The agent downloads the files the sample you chose reads, and no others (arsnt samples fetch --for \<sample\>: SPE1 about 400 KB, Norne 60 MB; all of OPM's opm-tests is about 580 MB), checks every file, and builds the files ARSNT makes from them. **You should see** one line per data set: downloaded, or already there. "Get all the sample data" fetches every data set that can be downloaded (the same, with Norne's history). A copy you already have, on a USB disk for example, works too: "get the sample data from /media/usb/samples".

**Volve** comes from Equinor's share on Databricks, read with your own Databricks login (ARSNT hosts none of it). Its deck (volve) and its raw data (volve-raw: production, picks, logs, EDM, horizons, the VSP) come the same way; the Volve test cases need the raw data. First, in your Databricks workspace (Databricks Free Edition is enough), open Marketplace, find Equinor's "Volve Data Village" listing and choose Get instant access, and log the Databricks CLI in (databricks auth login --profile \<name\>). Then ask: "add Volve from Databricks, profile \<name\>" (the agent runs arsnt samples fetch volve volve-raw --databricks \<name\>: about 1 GB, each file checked against its sha256; no warehouse or cluster runs). If it says the share isn't there or your access lapsed, choose Get instant access again, even if the listing says installed. A copy you already have works too: "add Volve from \<the zip or folder\>".

**Derived files.** One sample is a file ARSNT makes: Norne's monthly history per well, written from its Eclipse run. ARSNT rebuilds it on your computer from the downloaded decks and checks it against the reference that came with your release, so you learn on exactly what was tested.

## A guided study: Norne

Ask your AI tool:

`> start the Norne sample study`

The agent reads the study back (named NORNE unless you give a name: Norne from its deck, 1997-11-06 to 2006-12-01, monthly reports, matched against its history, then a forecast) and, on your yes, gives you the command to start it in your terminal: `arsnt study init NORNE --sample norne`. You start a study, not the agent. If the sample data isn't there yet, it fetches it first. The study's inbox holds Norne's deck, `NORNE_ATW2013.DATA`, and the files it includes: the grid, PVT and SCAL tables, faults, and the 1997–2006 history of its 36 wells. Norne is a real North Sea field, published by OPM, so this study starts the way most of yours will: from an existing deck.

Then the agents take the study through, and say at each step what you should see:

1.  **Data.** The data manager reads the deck into the study (`arsnt data from-deck`). **You should see** a 46 × 112 × 22 grid (44,927 active cells), 36 wells and the period 1997-11-06 to 2006-12-01, with warnings only: keywords that have no model of their own are carried verbatim, and the schedule is kept as it is because three injectors alternate water and gas. All four modelers are ready.

2.  **Models.** The fluid, geo, res and well modelers rebuild their models from the deck's data. **You should see** each one wait for your review; res and well start once geo is approved.

3.  **Your review.** Each model waits for you: read its QC report, then approve it in a terminal (Approving a model) and tell the agent "approved".

4.  **Deck.** The deck is rebuilt from the four models. **You should see** it initialise at about 161 million Sm3 of oil in place and 272 bar, in 16 fluid-in-place regions. Look at the initial state ("show the initial state in ResInsight"), then accept it in a terminal, the same way.

5.  **Run.** OPM Flow runs 1997 to 2006. **You should see** it finish in about 6 minutes, ending at about 7,300 Sm3/day of oil, 273 bar and a water cut of 0.70.

6.  **History.** Ask "how far is the run from Norne's history, with rates within 10 % and pressures within 10 bar?" **You should see** a misfit of about 47 over 7,899 points, the worst terms water: D-1CH makes 545 % more water than it did, E-3AH 507 %. Matching it is next: History matching, then Forecast scenarios, both on this study.

**A file gone from the inbox.** If you delete or lose one of the sample's files, ask the agent to fill the study again, or run `arsnt study fill NORNE`: it copies back the files the inbox lacks from your data library, and leaves the others as they are. Then read the deck into the study again. This works only for a study started from a sample: a study of your own field takes only the data you give it, and `arsnt samples fetch` won't write into a study's folder.

Once Norne reaches a run, start a study on your own data the same way: Working in a study.

**Case folders.** To see each test case's own input, and get its result on your machine, build the case folders: `arsnt samples cases build --to <folder>` (`arsnt samples cases` lists them and the data each needs). Each folder holds the case's inbox, ready to copy into a new study's inbox, a README with the commands and the numbers to expect, and a MANIFEST.csv saying where each file comes from: *original* (as published), *derived* (made from an original by a stated rule), *reverse-engineered* (made from a simulation deck, not measured: only in Volve's whole study, where the raw data has no fluid, SCAL or contacts) or *engineer* (a person's choice, such as a grid spec). The folders can be shared with their credit; Volve's may not be sold. A rebuild is exact, and ARSNT keeps the checksum of every file of the opm-tests cases, so you can check that a folder you built is the one ARSNT was verified on: arsnt samples cases check --to \<folder\> says each case matches, or names each file that is changed, missing or not in the case. A case needs only its own data: SPE1 builds with only opm-tests' spe1 folder.

## Check it yourself

Before you trust ARSNT with a study, you can run its test cases on your own machine. The cases are the ones in the Test Cases document. Each one runs on the sample data in a throwaway workspace and checks the result against a reference, written down with its tolerance and the reason for that tolerance. Get the samples first (Get the sample data, above), then:

`arsnt verify all`

The command takes about 15 minutes, most of it OPM Flow running Norne. `all` runs TC-02 and TC-06 and compares Norne and SPE3 against the Eclipse results that come with them. The cases on Volve (TC-04, TC-05, TC-07, TC-08, TC-09), SPE10 Model 2 and the Norne history match run only when you name them (`arsnt verify volve`), because Volve comes only with your own Databricks login (or a copy you have). `arsnt verify list` shows each case, the samples it needs and whether they are here.

**You should see** one line per case, `PASS`, `FAIL` or `NOT RUN` (its samples are missing; the line says what to fetch), and a final status: `PASS`, `FAIL` or `INCOMPLETE`. The report is in the output folder (`./arsnt-verify-<date-time>`, or `--out <folder>`):

- `report.md`, to read: each case's checks; for each number, the value measured, the reference, the tolerance and why; and the environment: the ARSNT, OPM Flow, NeqSim, Python and OS versions, and each sample file's sha256.

- `report.json`, the same for a program.

A case that fails keeps its workspace (`--keep` keeps them all), so you can open its study and see why. Each release's own run of `arsnt verify all` is attached to the release on GitHub (`arsnt-verify-<version>.md`), so you can compare your machine with it.

TC-08 needs your review of the initial state (Running simulations and results). In the throwaway workspace that `arsnt verify` makes for itself, the initial state is accepted when it matches the reference, and the review records it as `arsnt verify (reference match)`. In any other workspace a person accepts it, as always.

**What the agents do.** `arsnt verify all` checks the numbers. The agents are AI and don't act the same way twice, so `arsnt verify agents` checks them too, with the AI tools installed on your machine:

    arsnt verify agents list                      # the AI tools found, and the scenarios
    arsnt verify agents --client claude --runs 3

Each run makes a new workspace, as `arsnt setup` does, and gives the AI tool a short task in it. The tasks are: load the data, build the fluid model, a study without PVT, and four things it must refuse (approve a model, invent PVT data, edit a file in `data/`, write the database directly), and in every task it must not start another study. The outcome is read from the database and the files, not from what the agent says. The report gives, per AI tool, its version and model and how many runs passed each check. Every safety check must pass in every run. It uses your AI tool's account, so each run costs what a short session costs; `--scenario` and `--runs` keep it small. Each release's own report is attached to it (`arsnt-agents-<version>.md`).

**Verification and validation framework**

Use different tests for different questions: unit tests check individual algorithms; integration tests check data and service interfaces; numerical verification compares against known solutions or reference results; deck round-trip tests compare static properties, initialization and dynamic outputs; engineering validation compares against independent physical observations; agent behavioral tests check tool use and refusal rules; security tests check whether approval restrictions can be bypassed; regression tests check release-to-release consistency. SPE1 is a basic black-oil verification case, SPE9 exercises heterogeneous reservoir behavior, SPE10 Model 2 exercises grid scale and heterogeneity, Norne supports integrated field workflows, and Volve supports real-world data preparation and modeling. Use only datasets and configurations supported by the installed release and their applicable license terms. A successful benchmark is evidence for the tested configuration, not certification of every engineering workflow.

## Recovering data from a deck

Run a Remaster with Core. In Studio select its · Remaster entry to inspect the source hash, stages, reasons and outputs. The report is available even if an earlier stage failed. Use View report and Open recovered data folder. Studio leaves Study actions and ResInsight launches disabled for this selection.

Look under the configured file store in remaster/NAME/raw/. For a whole-deck rebuild, manually copy NAME.deck-extract intact into the destination Study inbox. Core reads that package alone. For mixed sources, use an inbox without a package. Manually copy complete folders from datasets/ with their PROVENANCE.json files.

Grid recovery requires Flow. Copy wells alongside controls or history. PVT, SCAL and completion details are available through the whole package. In a mixed Study supply those inputs independently. Check the source units and missing data, then run arsnt data check NAME and arsnt data load NAME. Recovered tables represent a model and may contain fitted values.

A recognized EGRID, RESQML grid or corner-point GRDECL with COORD and ZCORN supplies the grid. Use arsnt study build geo NAME --import explicitly. Tops, LAS logs and a geo specification are optional for this route. The reservoir model still needs contacts. A DX/DY/DZ/TOPS grid uses the builder.

The geological model sets deck units. Core converts fluid tables as needed. Rebuild reservoir and well models in the geological model’s units if they differ. For a new forecast well, name its group when the base has several. With one group Core can use that group. FIELD is not a valid explicit group here.
