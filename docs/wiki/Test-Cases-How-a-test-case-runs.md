A case passes when its data is **stored**, **read back** and **consumed**, checked by a script on a fresh workspace.

1. **Find open data** for the data type, check its licence,, and add it to ARSNT's sample catalog (arsnt/samples/catalog.py: source URL, licence, credit, sha256). `arsnt samples fetch` downloads it from its source; it is never in the repository and never redistributed.
2. **Prepare it as an engineer would.** What a report gives as a scan is typed into the template from its pages (each value with its page); what the data lacks is completed by hand, labelled **derived** or **plan**, never presented as data. Each step is a function in `arsnt/samples/derived.py (arsnt samples derive runs it and checks each file against the reference)`.
3. **Load it** into a new study's inbox in a throwaway workspace (`arsnt setup`, auto-approve on), and run the check script.
4. **Stored:** the data tables or the file catalog hold it, byte for byte for files, with its source.
5. **Read back:** the modelers' data tools (`study_data`, `study_data_rows`, `log_stats`, `study_files` …) return it as the source gives it.
6. **Consumed:** the modeler builds from it, and its QC report checks the result against the data.
7. **A failure becomes an issue:** drafted, published on the owner's yes, fixed on its own branch with a test, and the case rerun until it passes. The case's section in `testing/data-management.md` records each run.

Decisions that are a person's stay a person's: a tolerance miss is accepted by the engineer, and a deck's initial state is accepted at a terminal (`arsnt review accept-init`), which no agent or script can do.
