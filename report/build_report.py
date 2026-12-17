"""Fill the CS489 Phase 2 template with this project's content and results.

  python report/build_report.py                       # local results only
  python report/build_report.py --cloud results/cloud # after the Azure run

Numbers are read from the results files, so the report always matches the code.
Anything that only the Azure run can provide is shown as a highlighted
[FROM AZURE RUN] marker until --cloud points to the downloaded cloud results.
"""
import argparse
import copy
import json
import os

import pandas as pd
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Inches, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ------------------------------------------------------------------ helpers
def put(p, text, prefix=None, italic=False):
    p.clear()
    if prefix:
        r = p.add_run(prefix); r.bold = True; r.italic = True
    for i, part in enumerate(text.split("[FROM AZURE RUN]")):
        if i:
            r = p.add_run("[FROM AZURE RUN]"); r.font.highlight_color = WD_COLOR_INDEX.YELLOW; r.bold = True
        if part:
            r = p.add_run(part); r.italic = italic; r.font.color.rgb = RGBColor(0, 0, 0)
    return p


def after(p, text="", **kw):
    new = copy.deepcopy(p._p)
    p._p.addnext(new)
    from docx.text.paragraph import Paragraph
    q = Paragraph(new, p._parent)
    return put(q, text, **kw)


def write(p, paragraphs):
    put(p, paragraphs[0])
    for t in paragraphs[1:]:
        p = after(p, t)
    return p


def cell(c, text, bold=False):
    p = c.paragraphs[0]
    for extra in c.paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    put(p, text)
    for r in p.runs:
        r.bold = bold or r.bold
        r.italic = False


def fill_table(t, rows, header=None):
    """rows: list of lists. Adds or removes body rows to fit."""
    if header:
        for c, h in zip(t.rows[0].cells, header):
            cell(c, h, bold=True)
    while len(t.rows) - 1 < len(rows):
        t._tbl.append(copy.deepcopy(t.rows[-1]._tr))
    while len(t.rows) - 1 > len(rows):
        t._tbl.remove(t.rows[-1]._tr)
    for r, vals in zip(t.rows[1:], rows):
        for c, v in zip(r.cells, vals):
            cell(c, str(v))


def picture(t, path, width=3.3):
    c = t.rows[0].cells[0]
    p = c.paragraphs[0]
    for extra in c.paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    p.clear()
    p.add_run().add_picture(path, width=Inches(width))


def copy_block(elements, anchor):
    """Deep-copy a list of body elements and insert them after anchor element."""
    out = []
    for el in elements:
        new = copy.deepcopy(el)
        anchor.addnext(new)
        anchor = new
        out.append(new)
    return out


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default=os.path.join(ROOT, "report", "CS489_Phase2_Report_Template.docx"))
    ap.add_argument("--results", default=os.path.join(ROOT, "results", "local"))
    ap.add_argument("--cloud", default=None)
    ap.add_argument("--out", default=os.path.join(ROOT, "report", "CS489_Phase2_Report.docx"))
    a = ap.parse_args()

    res_dir = a.cloud if a.cloud else a.results
    m = {p: json.load(open(os.path.join(res_dir, f"metrics_{p}.json"))) for p in ("Pop1", "Pop2")}
    summ = pd.read_csv(os.path.join(res_dir, "summary.csv"))
    sens = pd.read_csv(os.path.join(res_dir, "sensitivity.csv"))
    plan = {p: json.load(open(os.path.join(res_dir, f"tiering_summary_{p}.json"))) for p in ("Pop1", "Pop2")}
    timing = None
    if a.cloud and os.path.exists(os.path.join(a.cloud, "cloud_timing.json")):
        timing = json.load(open(os.path.join(a.cloud, "cloud_timing.json")))
        local = pd.read_csv(os.path.join(a.results, "summary.csv"))
        same = (local[["pop", "policy"]].equals(summ[["pop", "policy"]])
                and bool(((local["cost_usd"] - summ["cost_usd"]).abs() < 0.005).all()))
    else:
        same = None

    def P(pop, pol, key="total"):
        return m[pop]["policies"][pol][key]

    def sv(pop, pol):
        return P(pop, pol, "saving_vs_standard_pct")

    E = "[FROM AZURE RUN]"
    t_pre = f"{timing['preprocess_s']} s" if timing else E
    t_train = f"{timing['train_eval_s']} s" if timing else E
    t_inf = f"{timing['inference_s']} s" if timing else E
    t_total = timing["total_s"] if timing else None
    price = timing.get("price_usd_per_hour") if timing else None
    run_cost = (f"${t_total / 3600 * price:.4f}" if price else "under one cent") if timing else E
    vm_size = (timing.get("vm_size") or "B-series") if timing else E
    vm_loc = (timing.get("location") or "an allowed region") if timing else E
    py_ver = timing.get("python", "3.12") if timing else "3.12"
    run_id = timing["run_id"] if timing else E
    split1, split2 = m["Pop1"]["split"], m["Pop2"]["split"]
    hp = m["Pop1"]["selected_hyperparameters"]["ml_forecast_cost"], m["Pop2"]["selected_hyperparameters"]["ml_forecast_cost"]

    d = Document(a.template)
    par = d.paragraphs
    T = d.tables

    # ---------------- title block
    put(par[1], "Learning-Based Hot and Cold Data Classification for Cost-Efficient Cloud Storage Tiering on Microsoft Azure")
    par[1].runs[0].italic = False
    for r in par[1].runs:
        r.bold = True
    names = [("Ahmed Mohamed Tarek", "225119"), ("Omar Mohamed Ahmed", "249153"),
             ("Sandra Philip", "243369"), ("Janna Emad", "247855")]
    for c, (n, i) in zip(T[0].rows[0].cells, names):
        ps = c.paragraphs
        put(ps[0], n)
        for p in ps:
            if "ID:" in p.text:
                put(p, f"ID: {i}")
            for r in p.runs:
                r.font.color.rgb = RGBColor(0, 0, 0)
    par[3]._p.getparent().remove(par[3]._p)

    s1, s2 = sv("Pop1", "ml_forecast_cost"), sv("Pop2", "ml_forecast_cost")
    r1, r2 = sv("Pop1", "rule_last_access"), sv("Pop2", "rule_last_access")
    put(par[5], (
        "Cloud object storage offers several storage classes whose prices differ by up to six times for storage and in "
        "the opposite direction for reads, so placing each data item in the right class is a recurring, data-driven "
        "decision. This work implements and deploys on Microsoft Azure a learning-based tiering prototype that "
        "classifies data as hot, warm or cold and maps it to the Amazon Simple Storage Service (S3) classes Standard, "
        "Standard-Infrequent Access (Standard-IA) and Glacier Instant Retrieval, priced from the official AWS price "
        "list. The data, code, models and results live in Azure Blob Storage, and an Azure virtual machine (VM) runs "
        "the full pipeline. Using real Dropbox "
        "access traces from two points of presence (12,759 and 4,954 namespaces, 32 and 48 weeks), we compare a "
        "last-access rule baseline, a simulated S3 Intelligent-Tiering policy, a gradient-boosted tier classifier, "
        "and the proposed approach: a Poisson gradient-boosted access forecaster whose prediction is turned into the "
        "cheapest tier by an S3 cost model built from the official price list, including transition and early-"
        f"deletion charges. On the chronological test period the proposed approach cut storage cost by {s1:.1f}% "
        f"and {s2:.1f}% relative to keeping all data in S3 Standard, against {r1:.1f}% and {r2:.1f}% for the rule "
        f"baseline, reaching {100 * s1 / sv('Pop1', 'oracle'):.0f}% and {100 * s2 / sv('Pop2', 'oracle'):.0f}% of the "
        "savings of a perfect-knowledge oracle. A sensitivity analysis shows the gains hold while reads are small and "
        "shrink when each access reads large amounts of data."), prefix="Abstract—")
    for r in par[5].runs:
        r.bold = True
    put(par[6], "Amazon S3, cloud storage tiering, cost optimization, gradient boosting, machine learning, workload forecasting.",
        prefix="Index Terms—")

    # ---------------- I. Introduction
    write(par[8], [
        "Storage is one of the largest recurring cloud costs, and most stored data is rarely read after its first weeks. "
        "Amazon S3 offers storage classes that trade a lower monthly price per gigabyte for higher request and "
        "retrieval fees and minimum storage durations [6]. Keeping everything in S3 Standard wastes money on cold data, "
        "while moving data that is still read to a cold class can cost more in retrieval fees than it saves. The "
        "decision depends on future access, which is uncertain, so it is a natural target for machine learning (ML).",
        "A cloud deployment suits this problem: the data being tiered already lives in cloud object storage, the "
        "storage classes and their prices exist only there, and the decision pipeline is a small batch job that can "
        "run on demand on elastic compute and stop when done. In Phase 1 the team reviewed recent work on ML-based "
        "tiering and caching [1]–[4] and identified the gap this project addresses: learned tiering evaluated with "
        "real provider prices, including the cost of moving data between tiers, and run as an actual cloud pipeline "
        "rather than an offline experiment. Phase 2 implements that prototype and runs it on Microsoft Azure, using the "
        "Azure for Students offer; Amazon S3 remains the priced case study because its three instant-access classes "
        "and public price list match the hot/warm/cold labels of [1]."])
    write(par[10], ["A working cloud-based tiering prototype on Microsoft Azure: Azure Blob Storage for data, models "
                    "and results, and an Azure VM that runs preprocessing, training, evaluation and inference end to end."])
    put(par[11], "The Dropbox access traces from [1], preprocessed into 66,151 decision samples and stored in Azure Blob Storage.")
    put(par[12], "A last-access rule baseline (plus All-Standard and simulated S3 Intelligent-Tiering references) and a "
                 "proposed forecast-plus-cost-model approach, with two classifier variants, compared on the same S3 cost simulator.")
    put(par[13], f"Preliminary results showing {s1:.1f}% and {s2:.1f}% storage cost savings over S3 Standard on the two "
                 "traces, about five times the savings of the rule baseline.")
    for p in (par[10], par[11], par[12], par[13]):
        for r in p.runs:
            r.italic = False
    put(par[14], "Section II reviews related work, Section III the dataset, Section IV the cloud architecture, Section V "
                 "the methods, Section VI the experimental setup, Section VII the results, Section VIII the limitations, "
                 "and Section IX concludes.")

    # ---------------- II. Related work
    write(par[16], [
        "Motta et al. [1] classify Dropbox objects into hot, warm and cold tiers with 13 supervised learners, using a "
        "cost-weight to trade cost against latency, and report savings of up to 40% over static tiering. Their cost "
        "and latency figures come from a model with stylised prices, labels ignore object size, and transition costs "
        "are not modelled. We reuse their public traces but price every decision with the real S3 price list, weight "
        "by stored volume, charge transitions and minimum-duration penalties, and run the pipeline on Azure.",
        "Lucas Filho et al. [2] model changing workload patterns in multi-tier storage with streaming ML so the model "
        "follows drift. Their focus is model adaptation, not the monetary outcome of placement; our system retrains "
        "each cycle on a sliding history and judges every model only by the cost it produces.",
        "Karanam et al. [3] forecast cache usage with an LSTM and per-file hourly accesses with CatBoost for "
        "prefetching and placement in high-energy-physics storage, and note that sudden spikes are hard to predict. "
        "We also forecast access counts with gradient-boosted trees, but turn the forecast directly into a priced "
        "tier decision, and we measure how spikes affect cost.",
        "Savva et al. [4] survey ML for caching and tiering and point out that results are hard to compare because "
        "baselines, workloads and metrics differ. We therefore report cost against several references on the same "
        "simulator, including the provider's own managed policy, S3 Intelligent-Tiering [7]."])

    # ---------------- III. Dataset
    n1, n2 = 12759, 4954
    write(par[19], [
        "We use the Dropbox namespace access traces released with [1] (repository in [5]). The traces were "
        "originally captured passively, with the Tstat flow monitor, at two points of presence (PoPs) of a European "
        "ISP that serve residential households [9]: PoP-1 aggregates more than 25,000 households (about 80% ADSL, "
        "the rest fiber) and PoP-2 more than 5,000 households, all on fiber. Each record is a namespace (a user or "
        "shared Dropbox folder) with one value per week: the number of accesses and the stored volume in bytes. "
        "The released files contain Pop1 (12,759 namespaces, 32 weeks from week 39 of 2013 to week 17 of 2014) and "
        "Pop2 (4,954 namespaces, 48 weeks from week 27 of 2013 to week 21 of 2014), about 6 MB of text in total. The repository has no licence file, so the "
        "data is used for academic, non-commercial purposes with citation. Table I summarises the processed dataset."])
    fill_table(T[1], [
        ["Name and source", "Dropbox namespace access traces, Pop1 and Pop2, two ISP PoPs [1], [5], [9]"],
        ["Size", f"Pop1: {n1:,} namespaces × 32 weeks; Pop2: {n2:,} × 48 weeks; 6 MB raw; "
                 f"{split1['n_train'] + split1['n_val'] + split1['n_test']:,} + "
                 f"{split2['n_train'] + split2['n_val'] + split2['n_test']:,} samples"],
        ["Features / attributes", "19 numeric features from past weeks only: recent weekly accesses, 4- and 8-week sums, "
                                  "variability, active weeks, trend, weeks since last access, history totals, volume, "
                                  "volume growth, age, accesses per GB"],
        ["Classes / labels", "3 tiers: hot = S3 Standard, warm = Standard-IA, cold = Glacier Instant Retrieval "
                             "(cheapest tier for the next 4 weeks); regression target: accesses in the next 4 weeks"],
        ["Train / validation / test split", f"Chronological by decision week. Pop1: {split1['train_points']} / "
                                            f"{split1['val_points']} / {split1['test_points']}; Pop2: "
                                            f"{split2['train_points']} / {split2['val_points']} / {split2['test_points']} "
                                            f"(about 26 / 15 / 59% and 26 / 10 / 64% of samples)"],
        ["Cloud storage location", "Azure Blob Storage, https://hotcold<id>.blob.core.windows.net/tiering/raw/ (raw) "
                                   "and /processed/ (samples)"],
    ])
    write(par[24], [
        "Preprocessing runs on the Azure VM (preprocess.py). (1) The access and volume tables are loaded, aligned "
        "by namespace and checked for duplicates and missing values (none were found; negative or missing values "
        "would be set to zero). (2) Decisions are taken every 4 weeks starting at week 8, so each sample has at "
        "least 8 weeks of history. (3) A namespace is eligible at decision week t only if it stores data at week "
        "t−1. (4) The 19 features use weeks before t only; the access count and weekly volumes of weeks t to t+3 are "
        "kept as targets and for cost accounting and are never used as inputs. (5) Labels are not stored: they are "
        "computed at training time from the cost model, so a change in prices does not require preprocessing again. "
        "No scaling is needed for tree models, and imbalance is handled by class or sample weights in training. "
        "Output: samples_Pop1.csv.gz and samples_Pop2.csv.gz."])
    write(par[26], [
        "One private Azure Storage account (StorageV2, locally redundant, Hot access tier) holds all project data in "
        "the container tiering, under prefixes: raw/ (original trace files), code/ (Python sources and requirements), "
        "processed/ (feature samples, gzip CSV), models/ (trained models, joblib), results/ (metrics JSON, summary and "
        "sensitivity CSV, tiering plans), runs/<run-id>/ (immutable copy of each run) and logs/ (full execution log). "
        "Anonymous public access is disabled, only HTTPS with TLS 1.2 or later is accepted, and data is encrypted at "
        "rest by Azure Storage service-side encryption. deploy.sh uploads raw data and code with the Azure CLI; the "
        "VM reads and writes the container through a short-lived shared access signature (SAS)."])

    # ---------------- IV. Architecture
    write(par[29], [
        "Fig. 1 shows the deployed system. The operator runs deploy.sh from Azure Cloud Shell, which is already "
        "signed in to the subscription. The script reads the regions the Azure for Students policy allows, picks the "
        "cheapest small VM size offered there, creates the resource group hotcold-tiering-rg, the storage account "
        "and the container, uploads the dataset and code, and creates one B-series Linux VM (Ubuntu 24.04 LTS) whose "
        "custom data is the pipeline script. On first boot, cloud-init runs that script: the VM downloads code and "
        "data from Blob Storage, installs the pinned Python libraries, runs preprocessing, training and evaluation "
        "of all policies, and inference that produces a tier plan for every namespace for the next 4 weeks. It "
        "writes processed data, models, results, its log and a status file back to Blob Storage and shuts down. "
        "collect.sh (called by deploy.sh) waits for the status file, downloads the results and deletes the VM with "
        "its disk, network interface and public IP, so no compute keeps running; teardown.sh deletes the whole "
        "resource group."])
    picture(T[2], os.path.join(ROOT, "figures", "fig1_architecture.png"), 3.35)
    put(par[31], "Fig. 1. Cloud architecture of the prototype on Microsoft Azure: services used and data flow.")
    fill_table(T[3], [
        ["Azure Blob Storage", "Raw and processed data, code, models, results, logs, run status",
         f"StorageV2, LRS, Hot tier, region {vm_loc}; HTTPS/TLS 1.2 only, no anonymous access, encrypted at rest"],
        ["Azure Virtual Machines", "Preprocessing, training, evaluation, inference",
         f"{vm_size}, Ubuntu 24.04 LTS, Python {py_ver}, cloud-init custom data; deleted after the run, "
         "auto-shutdown after 1 h as a safety net"],
        ["Shared access signature (SAS)", "VM access to the container without the account key",
         "Container-scoped, read/add/create/write/list, HTTPS only, expires after 6 h"],
        ["Azure Virtual Network, NSG, public IP", "Outbound internet for package install",
         "Network security group with no inbound rules (nobody logs in); deleted with the VM"],
        ["Azure Cloud Shell, Azure Resource Manager", "Operator shell with Azure CLI; resource group hotcold-tiering-rg",
         "No local credentials needed; Azure for Students subscription"],
    ])
    write(par[37], [
        "The VM never holds the storage account key or any user credential. deploy.sh, running in Cloud Shell under "
        "the student's own Azure identity, generates a SAS token that is limited to the project container, allows "
        "only read, add, create, write and list, accepts only HTTPS and expires after 6 hours, and passes it to the "
        "VM in its custom data. The VM's network security group has no inbound rules, so nobody can log in to it; "
        "the SSH key is generated in Cloud Shell and never used. The storage account disables anonymous access, "
        "requires TLS 1.2 or later and encrypts data at rest. The dashboard reads results through a separate "
        "read-only SAS link that expires after 7 days. No keys or passwords appear in the code or this report."])
    write(par[39], [
        "The pipeline runs on one " + vm_size + " VM for about " + (f"{t_total / 60:.1f} minutes" if timing else E) +
        ", which at the pay-as-you-go Linux price from the Azure Retail Prices API is " + run_cost + "; with boot, "
        "package installation, the public IP and about 15 MB in Blob Storage the whole run stays below a few cents. "
        "Everything is paid from the Azure for Students credit (USD 100, no credit card), so the team paid nothing "
        "and cannot be billed. The Cost Management / credit screenshot is in the appendix. The dollar amounts in "
        "Section VII are different: they are simulated S3 bills for storing the Dropbox namespaces (about 6 TB) "
        "under each policy, not money spent by the team."])

    # ---------------- V. Methodology
    write(par[42], [
        "The baseline is a last-access rule in the spirit of S3 Lifecycle and Intelligent-Tiering thresholds: at each "
        "decision, a namespace not accessed for 5 or more weeks (at least 30 days) goes to Standard-IA, one not "
        "accessed for 13 or more weeks (at least 90 days) goes to Glacier Instant Retrieval, and any other namespace "
        "stays in S3 Standard. It needs no training, is what many operators configure by hand, and uses the same "
        "information as the learned models. Two further references are reported: All Standard (no tiering, the cost "
        "reference for savings) and a weekly simulation of S3 Intelligent-Tiering [7] (30 and 90 days without access "
        "move data to the infrequent and archive-instant tiers, any access moves it back, no retrieval fees, a "
        "monitoring fee of $0.0025 per 1,000 objects per month)."])
    write(par[44], [
        "All policies are scored by one cost model built from the AWS Price List API for S3 in us-east-1 "
        "(publication date 14 December 2026). For namespace i, tier j and the 4-week horizon with weekly volumes "
        "V_iw (GB) and A_i accesses, the cost is given by (1), where s_j is the storage price per GB-month, g_j the "
        "price per GET request, r_j the retrieval fee per GB, b the data read by one access (16 MB by default), and "
        "the minimum billable size of 128 KB applies to Standard-IA and Glacier IR. Moving between tiers adds a "
        "lifecycle transition fee when moving colder, a copy request plus retrieval of the whole volume when moving "
        "warmer, and the unused part of the 30- or 90-day minimum storage duration when leaving Standard-IA or "
        "Glacier IR early. Prices used: s = 0.023, 0.0125, 0.004 $/GB-month; g = 0.0004, 0.001, 0.01 $ per 1,000 "
        "GETs; r = 0, 0.01, 0.03 $/GB.",
        "The proposed approach separates what is uncertain from what is known. A gradient-boosted regression tree "
        "model with Poisson loss (HistGradientBoostingRegressor) forecasts Â_i, the accesses in the next 4 weeks, "
        "from the 19 features. Because (1) is linear in A, the expected cost of each tier is obtained by putting the "
        "forecast into (1), and the chosen tier is given by (2), where c_switch is the cost of moving from the "
        "current tier and α ≥ 1 is a safety factor against the asymmetric penalty of placing busy data in a cold "
        "tier. Hyperparameters (learning rate, tree size, weighting samples by stored volume, α) are chosen by the "
        "simulated cost on the validation decision week. Unlike a classifier, the forecaster never sees prices, so "
        "the same model serves any price list or read-size assumption.",
        "For comparison, two classifiers predict the tier label directly, as in [1]: a HistGradientBoostingClassifier "
        "with balanced class weights, and a cost-sensitive version whose samples are weighted by the money at stake "
        "(cost of the worst tier minus cost of the best tier). Both are selected on validation cost too."])
    put(par[45], "C_ij = s_j · Σ_w max(V_iw, m_j) · 7 / 30.44 + A_i · (g_j + r_j · min(V̄_i, b))\t(1)")
    after(par[45], "tier_i = argmin_j [ C_ij(α·Â_i) + c_switch(current_i → j) ]\t(2)")
    write(par[47], [
        "Python 3.11 with NumPy 2.2.6, pandas 2.2.3, scikit-learn 1.6.1 and joblib 1.4.2 (pinned in requirements.txt); "
        "Matplotlib and python-docx for figures and this report. Modules: pricing.py (price list and cost model), "
        "preprocess.py (features), train.py (policies, model selection, sequential cost simulation, sensitivity), "
        "apply_tiering.py (inference and tier plan), make_figures.py; cloud/deploy.sh, run_on_vm.sh, collect.sh and "
        "teardown.sh deploy, run, collect and remove the Azure resources. The simulator replays decisions in time order, so every namespace "
        "carries its current tier and time in tier from one decision to the next. Code repository: "
        "https://github.com/omarrMohamed536/cloud-storage-tiering."])

    # ---------------- VI. Setup
    write(par[49], [
        f"Execution environment: Microsoft Azure, region {vm_loc}, one {vm_size} VM running Ubuntu 24.04 LTS with "
        f"Python {py_ver}, launched by deploy.sh (run id {run_id}). The same code also runs on a laptop for development, and both produce "
        "identical results because every model is deterministic (random_state = 42, no early stopping, pinned "
        "versions). " + ("The cost of every policy in the summary downloaded from Azure matched the local run to the cent."
                          if same else "The Azure summary differed from the local run; see Section VIII." if same is False
                          else E + ": confirm the Azure summary matches the local run."),
        "Protocol: decisions every 4 weeks; the earliest decision weeks train the models, the next one validates "
        "(hyperparameter and α selection), and the latest half are the test set, after refitting on train + "
        "validation. Grid: learning rate {0.05, 0.1}, max leaf nodes {15, 31}, 300 boosting iterations; for the "
        "forecaster also volume weighting {no, yes} and α ∈ {1, 1.5, 2, 3, 5}. Selected forecaster: "
        f"Pop1 {hp[0]}, Pop2 {hp[1]}.",
        "Metrics: (i) total simulated S3 cost on the test period, including transitions and early-deletion charges, "
        "and its saving relative to All Standard, the quantity the system is built to reduce; (ii) accuracy and "
        "macro-F1 against the oracle tier label, reported because they are standard for tier classification [1], but "
        "they weight a 1 MB namespace like a 1 TB one and so do not track cost; (iii) number of tier moves; (iv) "
        "training, inference and end-to-end time on the Azure VM. Each policy is run once per trace because the results are "
        "deterministic. A sensitivity analysis varies b over 1, 4, 16, 64 and 256 MB."])

    # ---------------- VII. Results
    pols = ["all_standard", "rule_last_access", "s3_intelligent_tiering", "ml_classifier",
            "ml_classifier_cost_sensitive", "ml_forecast_cost", "oracle"]
    names = {"all_standard": "All Standard", "rule_last_access": "Rule on last access (baseline)",
             "s3_intelligent_tiering": "S3 Intelligent-Tiering (sim.)", "ml_classifier": "GB classifier",
             "ml_classifier_cost_sensitive": "Cost-sensitive GB classifier",
             "ml_forecast_cost": "Forecast + cost model (proposed)", "oracle": "Oracle (perfect knowledge)"}
    write(par[52], [
        "Table III compares the baseline with the proposed approach on the test period of each trace; Table V lists "
        f"every policy. The proposed approach lowered the simulated S3 cost of Pop1 from ${P('Pop1','rule_last_access'):.2f} "
        f"(rule) to ${P('Pop1','ml_forecast_cost'):.2f} and of Pop2 from ${P('Pop2','rule_last_access'):.2f} to "
        f"${P('Pop2','ml_forecast_cost'):.2f}. Fig. 2 shows the savings of all policies relative to All Standard."])
    fc_t = [m[p]["forecaster"]["train_seconds"] for p in ("Pop1", "Pop2")]
    tt = lambda p: f"{m[p]['policies']['ml_forecast_cost']['train_seconds']:.1f}"
    fill_table(T[4], [
        ["Baseline (rule)", f"{P('Pop1','rule_last_access'):.2f} ({r1:.1f}%)", f"{P('Pop2','rule_last_access'):.2f} ({r2:.1f}%)", "0 (no training)", "0.00"],
        ["Proposed", f"{P('Pop1','ml_forecast_cost'):.2f} ({s1:.1f}%)", f"{P('Pop2','ml_forecast_cost'):.2f} ({s2:.1f}%)",
         f"{tt('Pop1')} / {tt('Pop2')}", "0.00 (student credit)"],
        ["Improvement", f"−{100 * (1 - P('Pop1','ml_forecast_cost') / P('Pop1','rule_last_access')):.1f}%",
         f"−{100 * (1 - P('Pop2','ml_forecast_cost') / P('Pop2','rule_last_access')):.1f}%", "+ model fit", "±0"],
    ], header=["Approach", "Pop1 test S3 cost, $ (saving)", "Pop2 test S3 cost, $ (saving)", "Train time (s)", "Run cost ($)"])
    picture(T[5], os.path.join(ROOT, "figures", "fig2_savings.png"), 3.35)
    put(par[57], "Fig. 2. Simulated S3 cost saving of each policy relative to All Standard on the test period (x axis, %); "
                 "orange is the proposed approach, blue the classifiers, grey the references.")

    # Table V (all policies), Fig. 3 and Fig. 4: copies of existing blocks
    body = d.element.body
    cap_title = [par[53]._p, par[54]._p, T[4]._tbl]
    new = copy_block(cap_title, par[57]._p)
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    put(Paragraph(new[0], par[57]._parent), "TABLE V")
    p_title = Paragraph(new[1], par[57]._parent)
    put(p_title, "All Policies on the Test Period")
    t5 = Table(new[2], par[57]._parent)
    rows = []
    for pol in pols:
        c = [m[p]["policies"][pol] for p in ("Pop1", "Pop2")]
        f1 = [f"{x['macro_f1']:.3f}" if "macro_f1" in x else "–" for x in c]
        rows.append([names[pol], f"{c[0]['saving_vs_standard_pct']:.1f}", f"{c[1]['saving_vs_standard_pct']:.1f}", f1[0], f1[1]])
    fill_table(t5, rows, header=["Policy", "Pop1 saving %", "Pop2 saving %", "Pop1 macro-F1", "Pop2 macro-F1"])
    figblock = copy_block([T[5]._tbl, par[57]._p], new[2])
    picture(Table(figblock[0], par[57]._parent), os.path.join(ROOT, "figures", "fig3_sensitivity.png"), 3.35)
    put(Paragraph(figblock[1], par[57]._parent), "Fig. 3. Saving relative to All Standard (y axis, %) as the data read "
        "per access b varies from 1 to 256 MB (x axis, log scale). The forecaster is trained once; the classifier is "
        "retrained for each b.")
    fig4 = copy_block([T[5]._tbl, par[57]._p], figblock[1])
    picture(Table(fig4[0], par[57]._parent), os.path.join(ROOT, "figures", "fig4_tier_mix.png"), 3.35)
    put(Paragraph(fig4[1], par[57]._parent), "Fig. 4. Share of test decisions placed in each tier (y axis, %) by each policy.")

    fm = m["Pop1"]["forecaster"]
    write(par[59], [
        f"On the Azure {vm_size} VM the end-to-end run took {t_total if timing else E}{' s' if timing else ''}: preprocessing "
        f"{t_pre}, training and evaluating all policies on both traces including model selection and the sensitivity "
        f"analysis {t_train}, and inference for both traces {t_inf}. Fitting the final forecaster took "
        f"{fc_t[0]:.1f} s (Pop1) and {fc_t[1]:.1f} s (Pop2) on the development machine, and prediction "
        f"costs about {fm['inference_ms_per_1k']:.0f} ms per 1,000 namespaces, so a daily or weekly decision for "
        "millions of objects fits in minutes on the smallest instance. The run cost "
        f"{run_cost} of compute (Section IV-D). The final tier plan (apply_tiering.py) for the weeks after the trace "
        f"places {plan['Pop1']['tier_counts']['GLACIER_IR']:,} of {plan['Pop1']['namespaces']:,} Pop1 namespaces "
        f"({plan['Pop1']['tier_gb']['GLACIER_IR'] / 1024:.1f} of "
        f"{sum(plan['Pop1']['tier_gb'].values()) / 1024:.1f} TB) in Glacier IR, with an expected 4-week bill of "
        f"${plan['Pop1']['expected_cost_plan_usd']:.2f} instead of ${plan['Pop1']['expected_cost_all_standard_usd']:.2f}."])

    sP = sens.pivot_table(index=["pop", "read_mb"], columns="policy", values="saving_vs_standard_pct")
    write(par[61], [
        "Why the learned policies win: the rule only waits for silence, so it moves data late (13 weeks before Glacier "
        "IR) and still moves namespaces that are about to become active, paying retrieval to bring them back. The "
        "learned models use volume, history and trend to send large, quiet namespaces to Glacier IR at once and to "
        "keep busy ones in Standard. S3 Intelligent-Tiering avoids retrieval fees but also waits 30 and 90 days, so "
        "it saves about 13%.",
        "Accuracy is not cost. The plain classifier has the highest macro-F1 among learned models "
        f"({m['Pop1']['policies']['ml_classifier']['macro_f1']:.3f} on Pop1) yet the lowest saving of the three, "
        "because its errors fall on large namespaces where they are expensive. Weighting by money at stake, or "
        "forecasting accesses and pricing them, lowers macro-F1 but raises savings. Switch awareness matters too: "
        f"without the switching term the forecaster moved data more often and paid ${P('Pop1','ml_forecast_cost_no_switch','switch'):.2f} "
        f"in transitions on Pop1 against ${P('Pop1','ml_forecast_cost','switch'):.2f} with it.",
        "Trade-offs and unexpected findings: model selection on a single validation week is noisy. On Pop1 it chose "
        f"α = {hp[0]['alpha']}, while α = 1 would have saved {sv('Pop1','ml_forecast_cost_alpha1'):.1f}% on the test "
        "period; we report the selected model, not the better one seen afterwards. On Pop1 the cost-sensitive "
        f"classifier ({sv('Pop1','ml_classifier_cost_sensitive'):.1f}%) is level with the proposed approach, while "
        f"on Pop2 the proposed approach is ahead ({s2:.1f}% vs. {sv('Pop2','ml_classifier_cost_sensitive'):.1f}%). "
        "Fig. 3 shows the main limit: when each access reads a lot of data, unexpected bursts on cold data are "
        f"expensive. At 64 MB per access the proposed approach saves {sP.loc[('Pop1', 64.0), 'ml_forecast_cost']:.1f}% "
        f"on Pop1 but {sP.loc[('Pop2', 64.0), 'ml_forecast_cost']:.1f}% on Pop2, below S3 Intelligent-Tiering "
        f"({sP.loc[('Pop2', 64.0), 's3_intelligent_tiering']:.1f}%), which has no retrieval fees. A practical "
        "system should therefore choose between learned placement and Intelligent-Tiering per bucket, depending "
        "on how much data each read returns."])

    # ---------------- VIII–IX
    write(par[63], [
        "The traces record access counts and stored bytes but not bytes read, so the read size per access is an "
        "assumption (16 MB by default), studied in Fig. 3. Costs are simulated with the official price list rather "
        "than billed by actually moving 6 TB of data, and each namespace is treated as one object for request-priced "
        "operations. Only two traces from one provider, 2013–2014, with few decision weeks; model selection uses a "
        "single validation week. The pipeline runs on Azure but prices decisions with the Amazon S3 price list, because "
        "the course credit available to the team was on Azure; Azure Blob Storage offers analogous Hot, Cool and Cold "
        "online tiers that the same forecaster can target by changing pricing.py. Latency is not modelled because all three classes return the first byte in "
        "milliseconds; archive classes with hours of restore time are out of scope.",
        "Final phase: rolling-origin validation over several weeks; a hybrid policy that falls back to Intelligent-"
        "Tiering when forecast uncertainty is high; quantile forecasts instead of a single α; applying the tier plan "
        "to real objects (Azure Blob lifecycle management or S3 Batch Operations); an Azure Blob Hot/Cool/Cold price "
        "list next to the S3 one; a scheduled run with an Azure Functions timer trigger; and more traces, such as "
        "the SNIA IBM Cloud Object Storage traces."])
    put(par[65], "We built and deployed on Microsoft Azure a learning-based storage tiering prototype in which Azure Blob "
                 "Storage holds the data, models and results and a short-lived Azure VM runs preprocessing, training, "
                 "evaluation and inference. On real Dropbox traces and an S3 cost model from the official price list, forecasting "
                 "accesses with gradient-boosted trees and choosing the cheapest tier with switching costs reduced "
                 f"simulated storage cost by {s1:.1f}% and {s2:.1f}% compared with S3 Standard, against {r1:.1f}% and "
                 f"{r2:.1f}% for a last-access rule and about 13% for S3 Intelligent-Tiering, at no cost to the team.")

    fill_table(T[6], [
        ["Ahmed Mohamed Tarek", "225119", "Dataset preparation, preprocessing and features; Blob Storage layout"],
        ["Omar Mohamed Ahmed", "249153", "Cloud architecture and deployment on Azure (Blob Storage, VM, SAS), deploy, collect and teardown scripts"],
        ["Sandra Philip", "243369", "Baseline policies (rule, Intelligent-Tiering) and storage cost model"],
        ["Janna Emad", "247855", "Proposed forecaster and classifiers, experiments, figures and report"],
    ])

    refs = [
        "F. A. A. Motta, S. M. Villela, H. S. Bernardino, G. D. Gonçalves, and A. B. Vieira, “A multiclass cost–latency aware framework for multi-tiered cloud storage optimization via access pattern forecasting,” Computer Communications, vol. 249, Art. no. 108437, 2026, doi: 10.1016/j.comcom.2026.108437.",
        "E. R. Lucas Filho, G. Savva, L. Yang, K. Fu, J. Shen, and H. Herodotou, “Employing streaming machine learning for modeling workload patterns in multi-tiered data storage systems,” Future Internet, vol. 17, no. 4, Art. no. 170, 2025, doi: 10.3390/fi17040170.",
        "V. S. S. L. Karanam, S. S. Barla, B. Ramamurthy, and D. Weitzel, “ML-based adaptive prefetching and data placement for US HEP systems,” arXiv:2503.06015v2, 2025.",
        "G. Savva, E. Kakoulli, and H. Herodotou, “Machine learning-based caching and tiering in modern data storage systems: A survey,” ACM Computing Surveys, vol. 58, no. 11, Art. no. 295, 2026, doi: 10.1145/3803857.",
        "F. A. A. Motta, “multi-class: Dropbox access traces (Pop1–Pop4),” GitHub, 2026. [Online]. Available: https://github.com/FlavioAAMotta/multi-class",
        "Amazon Web Services, “Amazon S3 pricing” and AWS Price List API offer file AmazonS3/us-east-1 (published Dec. 14, 2026). [Online]. Available: https://aws.amazon.com/s3/pricing/. Accessed: Dec. 15, 2026.",
        "Amazon Web Services, “How S3 Intelligent-Tiering works,” Amazon S3 User Guide, 2026. [Online]. Available: https://docs.aws.amazon.com/AmazonS3/latest/userguide/intelligent-tiering-overview.html. Accessed: Dec. 15, 2026.",
        "F. Pedregosa et al., “Scikit-learn: Machine learning in Python,” Journal of Machine Learning Research, vol. 12, pp. 2825–2830, 2011.",
        "G. D. Gonçalves, I. Drago, A. B. Vieira, A. P. Couto da Silva, J. M. Almeida, and M. Mellia, “Workload models and performance evaluation of cloud storage services,” Computer Networks, 2016, doi: 10.1016/j.comnet.2016.03.024.",
    ]
    p = par[71]
    for extra in (par[72], par[73], par[74]):
        extra._p.getparent().remove(extra._p)
    put(p, f"[1]\t{refs[0]}")
    for i, r in enumerate(refs[1:], 2):
        p = after(p, f"[{i}]\t{r}")

    checks = [
        "Link to code repository with a README explaining how to run the project: https://github.com/omarrMohamed536/cloud-storage-tiering.",
        "Cloud storage path of the raw and preprocessed dataset: https://hotcold<id>.blob.core.windows.net/tiering/raw/ and /processed/.",
        "Screenshots of the Azure portal showing the services in Table II: resource group, storage container prefixes, VM running (Overview, size and region).",
        f"Execution logs or job history showing the experiments ran on the cloud: tiering/logs/run-{run_id}.log and runs/{run_id}/; Activity log of the VM.",
        f"Configuration details: {vm_loc}, {vm_size}, Ubuntu 24.04 LTS, Python {py_ver}, random_state 42, versions in requirements.txt.",
        "Billing or usage screenshot supporting the cost reported in Section IV-D: Azure for Students credit / Cost Management page.",
    ]
    for p, text in zip(par[77:83], checks):
        put(p, "☐\t" + text)
    put(par[76], "Attach the evidence below (screenshots must show the account or resource names and dates).")

    d.save(a.out)
    print("report written to", a.out, "(cloud numbers included)" if timing else "(Azure markers still open)")


if __name__ == "__main__":
    main()
