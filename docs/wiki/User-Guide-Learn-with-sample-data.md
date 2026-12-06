Before you use your own data, take one study through on ARSNT's sample data: open data whose answers are known, so you can see what each step does and what it should give. ARSNT downloads each data set from its original public source and checks it against a sha256. It never redistributes the files.

## Get the sample data

```bash
arsnt samples list -v            # each data set: source, licence, credit, what it holds, what ARSNT uses it for
arsnt samples fetch all --derive # download (about 1 GB) and rebuild what ARSNT made from it
arsnt samples verify             # every file against its sha256
```

The files go to `~/.local/share/arsnt/samples`, or to `$ARSNT_SAMPLES` when it is set. `arsnt samples where` prints the folder. `--from <folder>` installs from a copy you already have, for example on a USB disk.

**What you should see.** `fetch` prints one line per data set (`downloaded`, `copied` or `present`); `derive` prints the files it wrote; `list` then shows every data set as `complete`, except `volve`.

**Volve** can't be downloaded by a program: Equinor asks you to sign in and accept its licence. `arsnt samples list -v` says where. Then: `arsnt samples fetch volve --from <the zip or its folder>`.

**Derived files.** Some samples are files ARSNT made from the reports: PVT and SCAL tables typed into the templates, interpreted logs, well tables, a development plan for Troll West, Norne's monthly history and kriged surfaces. `arsnt samples derive` rebuilds them on your machine from the downloaded sources and checks each against the reference that came with your release. The code is in `arsnt/samples/derived.py`, with the page each typed value comes from.

## A guided study: Troll West

**In the terminal**

```bash
arsnt study init TW1 --sample troll-west
```

It starts the study and fills its inbox with a whole set of raw data: the fluid (well 31/2-14's PVT report), SCAL (Corey fits to well 31/2-5), Sodir's formation tops, six wells' logs and surveys, a plan with two horizontal producers, and the grid's spec. It then prints each next command. In short:

1. `arsnt data load TW1`. **You should see** warnings only (wells with tops but no logs, tops outside the grid), and fluid, geo and well ready (res once geo is approved).
2. `arsnt study build fluid TW1 --complete`. **You should see** it stop: Bo and Rs miss tolerance after regression, because the C10+ density was derived by hand. That is your decision; accept it with `--accept-tolerance-miss`.
3. `arsnt study build geo TW1 --complete`. **You should see** a 64 × 200 × 20 grid with no failed QC findings. Then res and well.
4. Review each model's QC report (`arsnt review list`), approve it at your terminal, and complete its task.
5. `arsnt study build deck TW1 --complete`, it should initialise at about 201 million Sm3 of oil in place and 158 bar; look at the initial state, accept it (`arsnt review accept-init`), then `arsnt study run TW1`: OPM Flow runs the 10 years. You should see it finish in a minute or two, ending at about 40 Sm3/day of oil, 147 bar and a water cut of 0.88.

**In Claude**

```
> start the sample study troll-west as TW1, then load its data
```

The data manager runs the same commands and reports what it found. Ask for each model in turn; the modelers stop where the terminal stops (the fluid's tolerance miss is yours to decide), and every approval is still yours, at your terminal.

Once Troll West reaches a run, start a study on your own data the same way, without `--sample`.
