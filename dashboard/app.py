"""Results dashboard for the hot/cold storage tiering prototype.

  streamlit run dashboard/app.py

Data source (sidebar):
  Local      reads results/local (after `python run_local.py`)
  Azure Blob reads results/ live from the Blob Storage container written by
             the Azure VM run, through the read-only link that cloud/collect.sh
             prints (https://<account>.blob.core.windows.net/tiering?<SAS>)
"""
import io
import json
import sys
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import pricing as P  # noqa: E402

st.set_page_config(page_title="Hot/Cold Storage Tiering", page_icon="🗄️", layout="wide")

NAMES = {"all_standard": "All Standard", "rule_last_access": "Rule (baseline)",
         "s3_intelligent_tiering": "S3 Intelligent-Tiering", "ml_classifier": "ML classifier",
         "ml_classifier_cost_sensitive": "Cost-sensitive classifier",
         "ml_forecast_cost_alpha1": "Forecast + cost (α=1)", "ml_forecast_cost_no_switch": "Forecast + cost (no switch)",
         "ml_forecast_cost": "Forecast + cost (proposed)", "oracle": "Oracle"}
MAIN = ["all_standard", "rule_last_access", "s3_intelligent_tiering", "ml_classifier",
        "ml_classifier_cost_sensitive", "ml_forecast_cost", "oracle"]
COLOR = {"Forecast + cost (proposed)": "#e07b28", "ML classifier": "#2f6db5", "Cost-sensitive classifier": "#2f6db5"}
TIER_COLORS = alt.Scale(domain=P.TIER_NAMES, range=["#d93025", "#f9ab00", "#1a73e8"])


# ---------------------------------------------------------------- data access
class LocalSource:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.label = str(self.folder)

    def read(self, name, prefix=""):
        path = self.folder / prefix / name
        return path.read_bytes() if path.exists() else None

    def list_logs(self):  # results/cloud/logs/ after cloud/collect.sh
        return sorted((f"logs/{p.name}" for p in (self.folder / "logs").glob("*.log")), reverse=True)


class BlobSource:
    """Azure Blob Storage container read through a read-only SAS link (no SDK needed)."""

    def __init__(self, sas_url):
        base, _, self.sas = sas_url.strip().partition("?")
        self.base = base.rstrip("/")
        self.label = self.base + "/results/"

    def _get(self, url):
        import urllib.error
        import urllib.request
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"x-ms-version": "2023-11-03"}),
                                        timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def read(self, name, prefix="results/"):
        return self._get(f"{self.base}/{prefix}{name}?{self.sas}")

    def list_logs(self):
        import xml.etree.ElementTree as ET
        b = self._get(f"{self.base}?restype=container&comp=list&prefix=logs/&{self.sas}")
        names = [e.text for e in ET.fromstring(b).iter("Name")] if b else []
        return sorted(names, reverse=True)


@st.cache_data(ttl=60, show_spinner=False)
def load(kind, where):
    src = LocalSource(where) if kind == "Local" else BlobSource(where)
    out = {"label": src.label, "metrics": {}, "plan": {}, "plan_summary": {}}
    for f, key in (("summary.csv", "summary"), ("sensitivity.csv", "sensitivity")):
        b = src.read(f)
        out[key] = pd.read_csv(io.BytesIO(b)) if b else None
    for pop in ("Pop1", "Pop2"):
        b = src.read(f"metrics_{pop}.json")
        if b:
            out["metrics"][pop] = json.loads(b)
        b = src.read(f"tiering_plan_{pop}.csv")
        if b:
            out["plan"][pop] = pd.read_csv(io.BytesIO(b))
        b = src.read(f"tiering_summary_{pop}.json")
        if b:
            out["plan_summary"][pop] = json.loads(b)
    b = src.read("cloud_timing.json")
    out["timing"] = json.loads(b) if b else None
    logs = src.list_logs()
    out["log_name"] = logs[0] if logs else None
    out["log"] = src.read(logs[0].split("/", 1)[1], prefix="logs/").decode(errors="replace") if logs else None
    return out


# ---------------------------------------------------------------- sidebar
st.sidebar.title("🗄️ Storage tiering")
kind = st.sidebar.radio("Data source", ["Local", "Azure Blob"], help="Local: a results folder on this machine "
                        "(results/local, or results/cloud downloaded from the Azure run). "
                        "Azure Blob: results written by the Azure VM run, read live from Blob Storage.")
if kind == "Local":
    where = st.sidebar.text_input("Results folder", str(ROOT / "results" / "local"))
else:
    where = st.sidebar.text_input("Container link (read-only SAS)", type="password",
                                  placeholder="https://<account>.blob.core.windows.net/tiering?sv=...")
    if st.sidebar.button("Refresh from Azure"):
        load.clear()
    if not where:
        st.info("Paste the read-only link that `bash cloud/collect.sh` printed at the end of the Azure run.")
        st.stop()

try:
    data = load(kind, where)
except Exception as e:  # noqa: BLE001
    st.error(f"Could not read results: {e}")
    if kind == "Azure Blob":
        st.caption("Check the link: it is valid for 7 days after the run. Run `bash cloud/collect.sh` again in "
                   "Azure Cloud Shell for a new one.")
    st.stop()

if data["summary"] is None or not data["metrics"]:
    st.warning(f"No results found in {data['label']}. Run `python run_local.py` (local) or `bash cloud/deploy.sh` (Azure).")
    st.stop()

pops = list(data["metrics"])
pop = st.sidebar.selectbox("Trace", pops, help="Pop1: 12,759 namespaces × 32 weeks. Pop2: 4,954 × 48 weeks.")
st.sidebar.caption(f"Source: `{data['label']}`")
if data["timing"]:
    st.sidebar.success(f"Azure run {data['timing']['run_id']} · {data['timing']['total_s']} s")

m = data["metrics"][pop]
pol = m["policies"]
summ = data["summary"]
s = summ[summ["pop"] == pop].copy()
s["name"] = s["policy"].map(NAMES)

# ---------------------------------------------------------------- header + KPIs
st.title("Learning-based hot/cold data tiering on Amazon S3")
st.caption("Cost of storing the Dropbox namespaces in S3 Standard, Standard-IA and Glacier Instant Retrieval "
           "under each placement policy, on the chronological test period. Costs are simulated with the "
           "official S3 price list (us-east-1).")
k = st.columns(5)
k[0].metric("All Standard cost", f"${pol['all_standard']['total']:.2f}")
k[1].metric("Proposed cost", f"${pol['ml_forecast_cost']['total']:.2f}",
            f"-{pol['ml_forecast_cost']['saving_vs_standard_pct']:.1f}%", delta_color="inverse")
k[2].metric("Rule baseline saving", f"{pol['rule_last_access']['saving_vs_standard_pct']:.1f}%")
k[3].metric("Proposed saving", f"{pol['ml_forecast_cost']['saving_vs_standard_pct']:.1f}%",
            f"+{pol['ml_forecast_cost']['saving_vs_standard_pct'] - pol['rule_last_access']['saving_vs_standard_pct']:.1f} pts vs rule")
k[4].metric("Oracle saving (upper ref.)", f"{pol['oracle']['saving_vs_standard_pct']:.1f}%")

tabs = st.tabs(["📊 Policy comparison", "🤖 Model", "📈 Sensitivity", "🗂️ Tier plan", "☁️ Cloud run"])

# ---------------------------------------------------------------- tab 1
with tabs[0]:
    d = s[s["policy"].isin(MAIN)]
    d = d.assign(color=d["name"].map(COLOR).fillna("#9aa0a6"))
    order = [NAMES[p] for p in MAIN]
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("Cost saving vs. All Standard")
        bars = alt.Chart(d).mark_bar().encode(
            x=alt.X("saving_vs_standard_pct:Q", title="Saving (%)"),
            y=alt.Y("name:N", sort=order, title=None),
            color=alt.Color("color:N", scale=None),
            tooltip=["name", "cost_usd", "saving_vs_standard_pct", "macro_f1", "tier_moves"])
        st.altair_chart(bars + bars.mark_text(align="left", dx=4).encode(text=alt.Text("saving_vs_standard_pct:Q", format=".1f"), color=alt.value("#333")),
                        width="stretch")
    with c2:
        st.subheader("Tier mix of decisions")
        rows = [{"policy": NAMES[p], "tier": P.TIER_NAMES[j], "share": 100 * pol[p]["tier_share"][j]}
                for p in MAIN if "tier_share" in pol[p] for j in range(3)]
        st.altair_chart(alt.Chart(pd.DataFrame(rows)).mark_bar().encode(
            y=alt.Y("policy:N", sort=order, title=None), x=alt.X("share:Q", title="Share (%)", stack="normalize"),
            color=alt.Color("tier:N", scale=TIER_COLORS), tooltip=["policy", "tier", alt.Tooltip("share:Q", format=".1f")]),
            width="stretch")
    st.subheader("All policies")
    tbl = s[["name", "cost_usd", "switch_cost_usd", "saving_vs_standard_pct", "accuracy", "macro_f1", "tier_moves"]]
    st.dataframe(tbl.rename(columns={"name": "Policy", "cost_usd": "Test cost ($)", "switch_cost_usd": "Of which moves ($)",
                                     "saving_vs_standard_pct": "Saving (%)", "accuracy": "Accuracy",
                                     "macro_f1": "Macro-F1", "tier_moves": "Tier moves"}),
                 hide_index=True, width="stretch")
    st.caption("Accuracy and macro-F1 are measured against the cheapest tier in hindsight. Higher F1 does not mean "
               "lower cost: errors on large namespaces cost more.")

# ---------------------------------------------------------------- tab 2
with tabs[1]:
    sp = m["split"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Train samples", f"{sp['n_train']:,}", f"weeks {sp['train_points']}", delta_color="off")
    c2.metric("Validation samples", f"{sp['n_val']:,}", f"week {sp['val_points']}", delta_color="off")
    c3.metric("Test samples", f"{sp['n_test']:,}", f"weeks {sp['test_points']}", delta_color="off")
    fc = m["forecaster"]
    st.subheader("Access forecaster (HistGradientBoosting, Poisson loss)")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Test MAE (accesses / 4 weeks)", f"{fc['test_mae_accesses']:.1f}")
    c2.metric("Naive MAE (repeat last 4 weeks)", f"{fc['naive_last4_mae']:.1f}")
    c3.metric("Training time", f"{fc['train_seconds']:.2f} s")
    c4.metric("Inference", f"{fc['inference_ms_per_1k']:.1f} ms / 1k")
    st.subheader("Selected hyperparameters (on validation cost)")
    st.json(m["selected_hyperparameters"], expanded=True)
    st.subheader("F1 per tier")
    f1 = pd.DataFrame({NAMES[p]: pol[p]["f1_per_tier"] for p in MAIN if "f1_per_tier" in pol[p] and p != "oracle"}).T
    st.dataframe(f1.style.format("{:.3f}").background_gradient(cmap="Blues", vmin=0, vmax=1), width="stretch")
    st.subheader("Ablation of the proposed approach")
    ab = s[s["policy"].str.startswith("ml_forecast")][["name", "cost_usd", "switch_cost_usd", "saving_vs_standard_pct", "tier_moves"]]
    st.dataframe(ab, hide_index=True, width="stretch")

# ---------------------------------------------------------------- tab 3
with tabs[2]:
    sens = data["sensitivity"]
    if sens is None:
        st.info("sensitivity.csv not found.")
    else:
        d = sens[sens["pop"] == pop].copy()
        d["name"] = d["policy"].map(NAMES)
        st.subheader("Saving vs. MB read per access")
        st.altair_chart(alt.Chart(d[d.policy != "all_standard"]).mark_line(point=True).encode(
            x=alt.X("read_mb:Q", scale=alt.Scale(type="log", base=2), title="MB read per access (log)"),
            y=alt.Y("saving_vs_standard_pct:Q", title="Saving vs. All Standard (%)"),
            color=alt.Color("name:N", title=None), tooltip=["name", "read_mb", alt.Tooltip("saving_vs_standard_pct:Q", format=".1f")]),
            width="stretch")
        st.caption("The traces give access counts, not bytes read, so the read size per access is an assumption. "
                   "Learned placement wins while reads are small; with large reads, bursts on cold data get expensive "
                   "and S3 Intelligent-Tiering (no retrieval fee) becomes the safer choice.")

# ---------------------------------------------------------------- tab 4
with tabs[3]:
    plan = data["plan"].get(pop)
    ps = data["plan_summary"].get(pop, {})
    if plan is None:
        st.info("tiering_plan CSV not found.")
    else:
        st.subheader("Recommended tier for the 4 weeks after the trace")
        alpha = ps.get("alpha", 1.0)
        read_mb = st.slider("What-if: MB read per access", 1, 256, int(ps.get("read_mb", 16)),
                            help="Recomputes expected costs and the chosen tier with the same forecasts.")
        cm = P.CostModel(read_mb=read_mb)
        vols = np.repeat(plan["vol_gb"].to_numpy()[:, None], 4, axis=1)
        cost = cm.horizon_costs(alpha * plan["forecast_accesses_4w"].to_numpy(), vols)
        plan = plan.assign(recommended_tier=[P.TIER_NAMES[j] for j in cost.argmin(1)],
                           expected_cost=cost.min(1), standard_cost=cost[:, 0])
        c = st.columns(4)
        c[0].metric("Namespaces", f"{len(plan):,}")
        c[1].metric("Data", f"{plan['vol_gb'].sum() / 1024:.2f} TB")
        c[2].metric("Expected cost, all Standard", f"${plan['standard_cost'].sum():.2f}")
        c[3].metric("Expected cost, plan", f"${plan['expected_cost'].sum():.2f}",
                    f"-{100 * (1 - plan['expected_cost'].sum() / plan['standard_cost'].sum()):.1f}%", delta_color="inverse")
        agg = plan.groupby("recommended_tier").agg(namespaces=("namespace", "size"), tb=("vol_gb", lambda v: v.sum() / 1024)).reset_index()
        c1, c2 = st.columns(2)
        for col, field, title in ((c1, "namespaces", "Namespaces per tier"), (c2, "tb", "TB per tier")):
            col.altair_chart(alt.Chart(agg).mark_arc(innerRadius=50).encode(
                theta=f"{field}:Q", color=alt.Color("recommended_tier:N", scale=TIER_COLORS, title=None),
                tooltip=["recommended_tier", alt.Tooltip(f"{field}:Q", format=",.2f")]).properties(title=title, height=260),
                width="stretch")
        f1, f2 = st.columns([1, 2])
        tiers = f1.multiselect("Tier", P.TIER_NAMES, P.TIER_NAMES)
        q = f2.text_input("Namespace id contains")
        view = plan[plan["recommended_tier"].isin(tiers)]
        if q:
            view = view[view["namespace"].astype(str).str.contains(q)]
        st.dataframe(view.sort_values("vol_gb", ascending=False)[
            ["namespace", "vol_gb", "weeks_since_access", "acc_sum4", "forecast_accesses_4w", "expected_cost", "standard_cost", "recommended_tier"]],
            hide_index=True, width="stretch", height=380)
        st.download_button("Download plan (CSV)", view.to_csv(index=False), f"tiering_plan_{pop}.csv", "text/csv")

# ---------------------------------------------------------------- tab 5
with tabs[4]:
    t = data["timing"]
    if not t:
        st.info("No cloud run found in this source. Run `bash cloud/deploy.sh` in Azure Cloud Shell, then choose "
                "**Azure Blob** (or the downloaded results/cloud folder).")
    else:
        c = st.columns(4)
        c[0].metric("Preprocess", f"{t['preprocess_s']} s")
        c[1].metric("Train + evaluate", f"{t['train_eval_s']} s")
        c[2].metric("Inference", f"{t['inference_s']} s")
        c[3].metric(f"Total on {t.get('vm_size') or 'Azure VM'}", f"{t['total_s']} s",
                    t.get("location", ""), delta_color="off")
    if data["log"]:
        st.subheader(f"Execution log: {data['log_name']}")
        st.code(data["log"][-6000:], language="bash")
    st.subheader("Architecture")
    st.image(str(ROOT / "figures" / "fig1_architecture.png"), width="stretch")
