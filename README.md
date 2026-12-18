# Learning-Based Hot and Cold Data Classification for Cost-Efficient Cloud Storage Tiering

CS489 Phase 2 prototype. The system learns from weekly access traces which data is
hot or cold and places every namespace in the cheapest Amazon S3 storage class
(S3 Standard, S3 Standard-IA or S3 Glacier Instant Retrieval) for the next four
weeks. It runs end to end on AWS: Amazon S3 holds the data, code, models and
results, and an Amazon EC2 t3.micro instance runs preprocessing, training,
evaluation and inference, then terminates itself.

## Results (test period, default cost model: 16 MB read per access)

| Policy | Pop1 saving vs. all-Standard | Pop2 saving |
|---|---|---|
| Rule on last access (baseline) | 6.7 % | 8.0 % |
| S3 Intelligent-Tiering (simulated) | 13.5 % | 12.9 % |
| HistGradientBoosting classifier | 40.2 % | 27.4 % |
| Cost-sensitive classifier | 46.9 % | 32.5 % |
| **Access forecast + cost model (proposed)** | **46.7 %** | **34.9 %** |
| Oracle (perfect knowledge) | 55.7 % | 50.3 % |

Full numbers: `results/local/summary.csv`, `metrics_Pop*.json`, `sensitivity.csv`; figures in `figures/`.

## Layout

```
data/raw/            Dropbox access traces (access_PopN.txt, vol_bytes_PopN.txt)
src/pricing.py       S3 price list (us-east-1, AWS Price List API, 2026-12-14) and cost model
src/preprocess.py    feature windows per (namespace, decision week)
src/train.py         baselines, ML models, hyperparameter selection, cost simulation, sensitivity
src/apply_tiering.py inference: tier plan for the weeks after the trace
src/make_figures.py  report figures, architecture diagram
dashboard/app.py     Streamlit results dashboard (local or live from S3)
cloud/deploy.sh      create the S3 bucket, upload, launch EC2, wait, download results
cloud/run_on_ec2.sh  EC2 user-data that runs the pipeline and writes everything to S3
cloud/teardown.sh    delete the instance (if any) and the bucket
run_local.sh         same pipeline on a laptop (development only)
report/              report builder and the generated Phase 2 report
```

## Run on AWS (about 15 minutes, inside the Free Tier)

Works in a normal AWS account (it creates its own least-privilege IAM role) and in AWS
Academy Learner Lab (it uses the existing `LabInstanceProfile`).

1. Sign in to the AWS console, set the region (top right) to **US East (N. Virginia) us-east-1**,
   and open **CloudShell** (the `>_` icon in the top bar).
2. Get the code and run:
   ```bash
   git clone https://github.com/omarrMohamed536/cloud-storage-tiering.git
   cd cloud-storage-tiering
   bash cloud/deploy.sh
   ```
3. The script creates the bucket, uploads data and code, creates the IAM role, launches the
   instance, waits until the run finishes and the instance has terminated, then shows
   `results/cloud/cloud_timing.json` and `summary.csv`.
4. Take the console screenshots listed in the report appendix (S3 bucket folders, EC2
   instance while running and terminated, run log in `logs/`, Billing / Free Tier page).
5. Download the results: `zip -r cloud_results.zip results/cloud`, then CloudShell
   *Actions > Download file* with path `cloud-storage-tiering/cloud_results.zip`. Unzip it into
   the repository and rebuild the report and slides with the cloud timings
   (`pip install -r requirements-dev.txt`):
   `python report/build_report.py --cloud results/cloud` and
   `python report/build_slides.py --cloud results/cloud`.
6. When the report is final: `bash cloud/teardown.sh` (deletes the instance, bucket and IAM role).

**What could bill:** only the EC2 instance (t3.micro, about $0.0104/h, Free Tier eligible)
while it runs, its public IPv4 address while it runs, and about 15 MB in S3. The instance
terminates itself, and `teardown.sh` removes the bucket and role.

## Run locally

Python 3.11 to 3.13. Windows (PowerShell):

```powershell
git clone https://github.com/omarrMohamed536/cloud-storage-tiering.git
cd cloud-storage-tiering
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python run_local.py --report
```

macOS / Linux: same, with `python3 -m venv .venv` and `source .venv/bin/activate`.

Results are deterministic (fixed seeds, no early stopping, pinned library versions).

## Dashboard

```powershell
streamlit run dashboard/app.py
```

Opens http://localhost:8501 with five tabs: policy comparison, model metrics, sensitivity,
the tier plan per namespace (with a what-if slider for the read size), and the cloud run
(timings and execution log). In the sidebar choose the data source:

- **Local**: `results/local` from `python run_local.py`.
- **Local** with the folder `results/cloud` shows the EC2 run without any AWS keys.
- **AWS S3**: reads `s3://hotcold-tiering-<account-id>/results/` live after `cloud/deploy.sh`;
  needs AWS credentials on the laptop (`aws configure`).

## Dataset

Dropbox namespace access traces released with Motta et al., *Computer Communications* 249
(2026) 108437, at https://github.com/FlavioAAMotta/multi-class (folder `data/`). Pop1:
12,759 namespaces x 32 weeks; Pop2: 4,954 namespaces x 48 weeks. The traces were captured
passively (Tstat) at two points of presence of a European ISP serving residential households
(Gonçalves et al., *Computer Networks*, 2016, doi:10.1016/j.comnet.2016.03.024). The repository has no
licence file; the data is used here for academic, non-commercial purposes with citation.
