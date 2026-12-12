![Test Cases illustration 2](images/test-cases-002-578e5d47789d.png)

*Figure T-2. Verification workflow.*

A case passes when its data is **stored**, **read back** and **consumed**, checked by a script on a fresh workspace.

1.  **Find open data** for the data type, check that its terms let it be shared, and add it to ARSNT's sample catalog (arsnt/samples/catalog.py: source URL, licence, credit, sha256). `arsnt samples fetch` downloads it from its source; it is never in the repository. arsnt samples cases build writes each case's input as a folder, to share with its credit.

2.  Prepare it as an engineer would, and say how. The case folder's MANIFEST.csv marks each file: original (as published), derived (made from an original by a stated rule, in the case's code or arsnt/samples/derived.py), reverse-engineered (made from a simulation deck, not measured) or engineer (a person's choice, such as a grid spec). Nothing made is presented as data.

3.  Copy the case's folder into a new study's inbox in a throwaway workspace (`arsnt setup`, auto-approve on), and run the check script.

4.  **Stored:** the data tables or the file catalog hold it, byte for byte for files, with its source.

5.  **Read back:** the modelers' data tools (`study_data`, `study_data_rows`, `log_stats`, `study_files` …) return it as the source gives it.

6.  **Consumed:** the modeler builds from it, and its QC report checks the result against the data.

7.  **A failure becomes an issue:** drafted, published on the owner's yes, fixed on its own branch with a test, and the case rerun until it passes. The case's section in `testing/data-management.md` records each run.

Test workspaces use auto-approve for qualifying checks. Where an initial-state warning or tolerance miss requires a human decision, the case stops for the engineer's acceptance before continuing; those steps are not unattended test passes. Normal agent tool permissions exclude approval commands; this is not proof against arbitrary local shell or database access.
