# Live demo script (about 8 minutes)

The full run takes about 15 minutes, so start it before the presentation and show a
finished run, or start it at the beginning of the talk and come back to it.

**Before the talk:** open https://portal.azure.com with three tabs: Cloud Shell (Bash),
Virtual machines, and Storage accounts. In Cloud Shell:
`git clone https://github.com/omarrMohamed536/cloud-storage-tiering.git && cd cloud-storage-tiering`.

| Step | Who | Show | Say |
|---|---|---|---|
| 1 | Omar | Cloud Shell: `bash cloud/deploy.sh` | "This finds the regions our student subscription may use, creates a private storage account, uploads the Dropbox traces and our code, and starts a small Linux VM." |
| 2 | Omar | Virtual machines > `hotcold-run`: size, region, Networking (no inbound rules) | "Nobody can log in to it. It only gets a SAS token for our one container that expires in 6 hours, never the account key." |
| 3 | Ahmed | Storage account > Containers > `tiering` > `raw/`, then `processed/` | "Preprocessing turns 17,713 namespaces into 66,151 decision samples with 19 features from past weeks only." |
| 4 | Sandra | `results/summary.csv` | "The rule baseline saves 6.7% and 8.0%; simulated Intelligent-Tiering about 13%." |
| 5 | Janna | same file, `ml_forecast_cost` rows; Fig. 2 slide | "Our forecaster plus the cost model saves 46.7% and 34.9% of the storage bill." |
| 6 | Janna | `results/tiering_plan_Pop1.csv` | "This is the actual output: for each namespace, forecast accesses, expected cost per class and the chosen class." |
| 7 | Omar | `logs/run-<id>.log`, `results/cloud_timing.json` | "Here is the execution log on the Azure VM with timings for every step." |
| 8 | Omar | Cloud Shell output of `collect.sh`; Virtual machines list is empty | "The script deleted the VM when the run ended, so nothing keeps running. It was paid from the student credit." |

**If something fails live:** open `runs/<run-id>/` from the earlier run in the container and present those files.
After grading: `bash cloud/teardown.sh`.

Questions to be ready for:
- *Why not only accuracy?* Errors on large namespaces cost much more; Table V shows higher F1 does not mean lower cost.
- *Why a VM and not Azure Machine Learning?* The job takes minutes on the smallest VM and must stay inside the student credit. The same scripts would run as an Azure ML command job.
- *Why S3 prices on Azure?* The course credit we could use without a credit card was Azure. S3 has three instant-access classes that match the hot/warm/cold labels of the Phase 1 paper; Azure's Hot/Cool/Cold tiers only need a new price table in `pricing.py`.
- *Are the dollar results real bills?* They are simulated with the official price list on real traces; the team's real cloud spend was $0.
- *When does it lose?* When each access reads a lot of data (Fig. 3): use Intelligent-Tiering there.
