Volve's deck and raw data come from Equinor's share on Databricks, read with your own Databricks login. ARSNT hosts none of it, and no warehouse or cluster runs, so the fetch uses no compute. Set it up once, checking each step:

1.  **A Databricks workspace with access to Equinor's listing. Free Edition was used in the documented workflow; availability and account terms may change.** Note its address, such as `https://dbc-….cloud.databricks.com`.

2.  **The Databricks CLI, logged in.** Install it ([<u>Install the Databricks CLI</u>](https://docs.databricks.com/dev-tools/cli/install.html)), then `databricks auth login --host <your workspace address> --profile volve`: a browser opens for you to sign in. Check: `databricks auth profiles` lists `volve`, and `databricks current-user me --profile volve` prints your user.

3.  **Equinor's share.** In the workspace, open Marketplace, find Equinor's "Volve Data Village" listing and choose **Get instant access**. Check: `databricks fs ls dbfs:/Volumes/equinor_asa_volve_data_village/public/volve --profile volve` lists its folders (Production_data, Reservoir_Model-Eclipse_model, Well_logs and others). An error, or nothing listed, means the share isn't there: choose Get instant access again, even if the listing says installed, since access can lapse with no sign.

4.  **The fetch.** `arsnt samples fetch volve volve-raw --databricks volve`: The documented data catalog contains 33 deck files and 102 raw-data files. Download time depends on the connection and existing verified files. Run arsnt samples verify volve volve-raw to confirm completeness against the installed catalog.

If the fetch stops, run it again: the files already fetched and checked stay, and only the rest are fetched. A download that Databricks ends early is tried again by itself, up to 3 times. Messages, above, says what each message means.
