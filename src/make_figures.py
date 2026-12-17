"""Figures for the report from the results folder (run after train.py).
  python make_figures.py --results ../results/local --out ../figures
"""
import argparse
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import pandas as pd

LABELS = {"all_standard": "All Standard", "rule_last_access": "Rule (last access)\nbaseline",
          "s3_intelligent_tiering": "S3 Intelligent-\nTiering (sim.)", "ml_classifier": "ML classifier",
          "ml_classifier_cost_sensitive": "Cost-sensitive\nclassifier",
          "ml_forecast_cost": "Forecast + cost\n(proposed)", "oracle": "Oracle"}
ORDER = list(LABELS)
GREY, BLUE, ORANGE, DARK = "#9aa0a6", "#2f6db5", "#e07b28", "#3c4043"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})


def savings_bar(results, out):
    s = pd.read_csv(os.path.join(results, "summary.csv"))
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.2), sharey=True)
    for ax, pop in zip(axes, ["Pop1", "Pop2"]):
        d = s[s["pop"] == pop].set_index("policy").loc[ORDER]
        colors = [ORANGE if p == "ml_forecast_cost" else BLUE if p.startswith("ml") else GREY for p in ORDER]
        y = range(len(ORDER))
        ax.barh(y, d["saving_vs_standard_pct"], color=colors)
        for i, v in enumerate(d["saving_vs_standard_pct"]):
            ax.text(v + 1, i, f"{v:.1f}%", va="center", fontsize=8)
        ax.set_yticks(list(y)); ax.set_yticklabels([LABELS[p] for p in ORDER], fontsize=8)
        ax.invert_yaxis(); ax.set_xlim(0, 70)
        ax.set_title(f"{pop}  (test cost, All Standard = ${d.loc['all_standard','cost_usd']:.0f})", fontsize=9)
        ax.set_xlabel("Cost saving vs. All Standard (%)")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "fig2_savings.png"), dpi=200)


def sensitivity_plot(results, out):
    s = pd.read_csv(os.path.join(results, "sensitivity.csv"))
    pols = ["rule_last_access", "s3_intelligent_tiering", "ml_classifier_cost_sensitive", "ml_forecast_cost", "oracle"]
    style = {"rule_last_access": (GREY, "--"), "s3_intelligent_tiering": (DARK, ":"),
             "ml_classifier_cost_sensitive": (BLUE, "-"), "ml_forecast_cost": (ORANGE, "-"), "oracle": ("#34a853", "-.")}
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=True)
    for ax, pop in zip(axes, ["Pop1", "Pop2"]):
        d = s[s["pop"] == pop]
        for p in pols:
            x = d[d.policy == p]
            ax.plot(x["read_mb"], x["saving_vs_standard_pct"], marker="o", ms=3, color=style[p][0],
                    ls=style[p][1], label=LABELS[p].replace("-\n", "-").replace("\n", " "))
        ax.axhline(0, color="black", lw=0.6)
        ax.set_xscale("log", base=2); ax.set_title(pop, fontsize=9)
        ax.set_xticks([1, 4, 16, 64, 256]); ax.set_xticklabels(["1", "4", "16", "64", "256"])
        ax.set_xlabel("MB read per access (log scale)")
    axes[0].set_ylabel("Saving vs. All Standard (%)")
    axes[1].legend(fontsize=7, frameon=False, loc="lower left")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "fig3_sensitivity.png"), dpi=200)


def tier_mix(results, out):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.6), sharey=True)
    pols = ["rule_last_access", "ml_classifier", "ml_classifier_cost_sensitive", "ml_forecast_cost", "oracle"]
    for ax, pop in zip(axes, ["Pop1", "Pop2"]):
        m = json.load(open(os.path.join(results, f"metrics_{pop}.json")))["policies"]
        bottom = [0] * len(pols)
        for j, (name, c) in enumerate(zip(["Standard", "Standard-IA", "Glacier IR"], ["#d93025", "#f9ab00", "#1a73e8"])):
            vals = [100 * m[p]["tier_share"][j] for p in pols]
            ax.bar(range(len(pols)), vals, bottom=bottom, color=c, label=name, width=0.65)
            bottom = [b + v for b, v in zip(bottom, vals)]
        ax.set_xticks(range(len(pols))); ax.set_xticklabels([LABELS[p] for p in pols], fontsize=6.5)
        ax.set_title(pop, fontsize=9)
    axes[0].set_ylabel("Share of decisions (%)")
    axes[1].legend(fontsize=7, frameon=False, bbox_to_anchor=(1, 1), loc="upper left")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "fig4_tier_mix.png"), dpi=200)


def architecture(out):
    fig, ax = plt.subplots(figsize=(7.2, 3.6)); ax.set_xlim(0, 100); ax.set_ylim(0, 52); ax.axis("off")

    def box(x, y, w, h, title, sub, color):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6", fc=color, ec=DARK, lw=0.8))
        ax.text(x + w / 2, y + h - 2.2, title, ha="center", va="top", fontsize=8, weight="bold")
        ax.text(x + w / 2, y + h - 6.2, sub, ha="center", va="top", fontsize=6.4, linespacing=1.3)

    def arrow(x1, y1, x2, y2, label="", dy=1.2):
        ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="-|>", color=DARK, lw=0.9))
        if label:
            ax.text((x1 + x2) / 2, (y1 + y2) / 2 + dy, label, ha="center", fontsize=6.2, color=DARK)

    ax.add_patch(FancyBboxPatch((17, 1), 82, 50, boxstyle="round,pad=0.4", fc="none", ec="#0078d4", lw=1.2, ls="--"))
    ax.text(19, 48.5, "Microsoft Azure - resource group hotcold-tiering-rg (Azure for Students)", fontsize=7.5,
            color="#005a9e", weight="bold")
    box(1, 30, 13, 13, "Operator", "Azure Cloud Shell\n(Azure CLI)\ndeploy.sh", "#f1f3f4")
    box(1, 6, 13, 13, "Dataset", "Dropbox access\ntraces Pop1/Pop2\n(GitHub, 6 MB)", "#f1f3f4")
    box(24, 26, 26, 19, "Azure Blob Storage", "container tiering:\nraw/  code/  processed/\nmodels/  results/  runs/  logs/\n"
        "encrypted, HTTPS only,\nno public access", "#e6f4ea")
    box(60, 26, 36, 19, "Azure VM (B-series, Ubuntu 24.04)", "cloud-init pipeline (Python 3.12):\n1 preprocess.py  feature windows\n"
        "2 train.py  baseline + ML + cost sim\n3 apply_tiering.py  tier plan\nshuts down, then deleted", "#e8f0fe")
    box(24, 4, 26, 15, "Access control", "container SAS token,\nread/write, expires 6 h\n(no account key on VM)", "#fef7e0")
    box(60, 4, 36, 15, "Outputs", "metrics JSON, summary.csv,\nsensitivity.csv, tiering plan\nper namespace, run log", "#fce8e6")
    arrow(14, 36.5, 24, 36.5, "deploy.sh", 1.0)
    arrow(14, 12.5, 24, 30, "upload raw", -3)
    arrow(50, 39, 60, 39, "code, data", 1.0)
    arrow(60, 31, 50, 31, "outputs", 1.0)
    arrow(37, 19, 37, 26, "")
    arrow(50, 13, 60, 30, "")
    ax.text(52.5, 14.5, "SAS", fontsize=6.2, color=DARK)
    arrow(78, 26, 78, 19, "")
    fig.savefig(os.path.join(out, "fig1_architecture.png"), dpi=220, bbox_inches="tight")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--results", default="../results/local")
    p.add_argument("--out", default="../figures")
    a = p.parse_args()
    os.makedirs(a.out, exist_ok=True)
    architecture(a.out); savings_bar(a.results, a.out); sensitivity_plot(a.results, a.out); tier_mix(a.results, a.out)
    print("figures written to", a.out)


if __name__ == "__main__":
    main()
