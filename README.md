# Learning-Based Hot and Cold Data Classification for Cost-Efficient Cloud Storage Tiering

CS489 Phase 2 prototype. The system learns from weekly access traces which data is
hot or cold and places every namespace in the cheapest storage class (priced with the
Amazon S3 price list: S3 Standard, S3 Standard-IA or S3 Glacier Instant Retrieval) for
the next four weeks. It runs end to end on **Microsoft Azure**: Azure Blob Storage holds
the data, code, models and results, and a small Azure Linux VM runs preprocessing,
training, evaluation and inference, then shuts down and is deleted.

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
data/raw/             Dropbox access traces (access_PopN.txt, vol_bytes_PopN.txt)
src/pricing.py        S3 price list (us-east-1, AWS Price List API, 2026-12-14) and cost model
src/preprocess.py     feature windows per (namespace, decision week)
src/train.py          baselines, ML models, hyperparameter selection, cost simulation, sensitivity
src/apply_tiering.py  inference: tier plan for the weeks after the trace
src/make_figures.py   report figures, architecture diagram
dashboard/app.py      Streamlit results dashboard (local or live from Azure Blob Storage)
cloud/deploy.sh       Azure: storage account, upload, launch the VM, then collect.sh
cloud/run_on_vm.sh    VM custom data (cloud-init) that runs the pipeline and writes everything to Blob Storage
cloud/collect.sh      wait for the run, download results/cloud, delete the VM
cloud/teardown.sh     delete the whole resource group
cloud/aws/            earlier AWS version of the same scripts (not used)
run_local.py          same pipeline on a laptop (development only)
report/               report builder and the generated Phase 2 report and slides
```

## Run on Azure (about 15 minutes, no money: Azure for Students credit)

Azure for Students needs no credit card: sign up at https://azure.microsoft.com/free/students
with the university email. It gives USD 100 of credit; one run uses a few cents of it.

1. Open https://portal.azure.com and start **Cloud Shell** (the `>_` icon in the top bar), choose
   **Bash**, and if asked choose *No storage account required*.
2. Get the code and run:
   ```bash
   git clone https://github.com/omarrMohamed536/cloud-storage-tiering.git
   cd cloud-storage-tiering
   bash cloud/deploy.sh
   ```
   The script finds the regions your subscription may use, picks the cheapest small VM size
   offered there, creates resource group `hotcold-tiering-rg`, uploads the dataset and code to
   Blob Storage and starts the VM. It then waits (dots every 30 s), downloads `results/cloud`,
   deletes the VM and prints a read-only link for the dashboard.
   If Cloud Shell disconnects while waiting, open it again and run `cd cloud-storage-tiering && bash cloud/collect.sh`.
3. While it runs, take the portal screenshots listed in the report appendix (resource group,
   VM overview, storage container folders, log file, Cost Management / credit page).
4. Download `cloud_results.zip` (Cloud Shell: *Manage files > Download*,
   path `cloud-storage-tiering/cloud_results.zip`), unzip it into the repository so that
   `results/cloud/` exists, and rebuild the report and slides with the cloud numbers:
   `python report/build_report.py --cloud results/cloud` and
   `python report/build_slides.py --cloud results/cloud`.
5. After grading: `bash cloud/teardown.sh` (deletes the resource group and all data in it).

If no region works, set one yourself, for example `LOCATION=swedencentral bash cloud/deploy.sh`
(allowed regions: Portal > Policy > Assignments > *Allowed resource deployment regions*).

**What it uses:** a B-series VM for about 15 minutes, a public IP while the VM exists (outbound
internet for package installation; no inbound ports are open) and about 15 MB in Blob Storage, all
paid from the student credit. The VM is deleted by `collect.sh` and has auto-shutdown after one hour
as a safety net.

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

- **Local**: `results/local` from `python run_local.py`, or `results/cloud` downloaded from the Azure run.
- **Azure Blob**: paste the read-only link that `cloud/collect.sh` prints at the end of the run
  (`https://<account>.blob.core.windows.net/tiering?<SAS>`, valid 7 days). Keep the link private.

## Dataset

Dropbox namespace access traces released with Motta et al., *Computer Communications* 249
(2026) 108437, at https://github.com/FlavioAAMotta/multi-class (folder `data/`). Pop1:
12,759 namespaces x 32 weeks; Pop2: 4,954 namespaces x 48 weeks. The traces were captured
passively (Tstat) at two points of presence of a European ISP serving residential households
(Gonçalves et al., *Computer Networks*, 2016, doi:10.1016/j.comnet.2016.03.024). The repository has no
licence file; the data is used here for academic, non-commercial purposes with citation.
