# Live demo script (about 8 minutes)

The full run takes about 10 minutes, so start it before the presentation and show a
finished run, or start it at the beginning of the talk and come back to it.

**Before the talk:** sign in to the AWS console (region us-east-1) with three tabs:
CloudShell, EC2 > Instances, S3. Clone the repository in CloudShell (`git clone https://github.com/omarrMohamed536/cloud-storage-tiering.git`).

| Step | Who | Show | Say |
|---|---|---|---|
| 1 | Omar | CloudShell: `bash cloud/deploy.sh` | "This creates a private, encrypted bucket, uploads the Dropbox traces and our code, and launches a t3.micro." |
| 2 | Omar | EC2 > Instances: `hotcold-tiering-run`, IAM role, shutdown behaviour terminate | "No keys on the machine: it gets temporary credentials from an IAM role that can only read and write our bucket. It deletes itself when done." |
| 3 | Ahmed | S3 > bucket > `raw/`, then `processed/` | "Preprocessing turns 17,713 namespaces into 66,151 decision samples with 19 features from past weeks only." |
| 4 | Sandra | `results/summary.csv` | "The rule baseline saves 6.7% and 8.0%; simulated Intelligent-Tiering about 13%." |
| 5 | Janna | same file, `ml_forecast_cost` rows; Fig. 2 slide | "Our forecaster plus the S3 cost model saves 46.7% and 34.9% of the S3 bill." |
| 6 | Janna | `results/tiering_plan_Pop1.csv` | "This is the actual output: for each namespace, forecast accesses, expected cost per class and the chosen class." |
| 7 | Omar | `logs/run-<id>.log`, `results/cloud_timing.json` | "Here is the execution log on EC2 with timings for every step." |
| 8 | Omar | EC2: instance state *terminated* | "Nothing keeps running, so the run cost nothing." |

**If something fails live:** open `runs/<run-id>/` from the earlier run in S3 and present those files.
After grading: `bash cloud/teardown.sh`.

Questions to be ready for:
- *Why not only accuracy?* Errors on large namespaces cost much more; Table V shows higher F1 does not mean lower cost.
- *Why EC2 and not SageMaker?* Free Tier; the job takes minutes on a t3.micro. The same scripts would run as a SageMaker Processing job.
- *Are the dollar results real bills?* They are simulated with the official S3 price list on real traces; the team's real cloud spend was $0.
- *When does it lose?* When each access reads a lot of data (Fig. 3): use Intelligent-Tiering there.
