"""Build the Phase 2 presentation (16:9 .pptx) from the results and figures.
  python report/build_slides.py [--cloud results/cloud]
"""
import argparse
import json
import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INK, MUTED, ACCENT, ORANGE, LIGHT = RGBColor(0x20, 0x24, 0x2b), RGBColor(0x5f, 0x63, 0x68), \
    RGBColor(0x2f, 0x6d, 0xb5), RGBColor(0xe0, 0x7b, 0x28), RGBColor(0xf1, 0xf3, 0xf4)


def text(slide, x, y, w, h, lines, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True
    for i, line in enumerate(lines if isinstance(lines, list) else [lines]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line; p.alignment = align; p.space_after = Pt(8)
        for r in p.runs:
            r.font.size = Pt(size); r.font.color.rgb = color; r.font.bold = bold; r.font.name = "Calibri"
    return tb


def slide(prs, title, notes, kicker=None):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bar = s.shapes.add_shape(1, 0, 0, prs.slide_width, Inches(0.12)); bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT; bar.line.fill.background()
    if kicker:
        text(s, 0.6, 0.35, 12, 0.4, kicker.upper(), 12, ACCENT, True)
    text(s, 0.6, 0.65, 12.2, 0.9, title, 30, INK, True)
    s.notes_slide.notes_text_frame.text = notes
    return s


def stat(s, x, y, value, label, color=ACCENT):
    text(s, x, y, 3.6, 0.9, value, 40, color, True)
    text(s, x, y + 0.9, 3.6, 0.8, label, 14, MUTED)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=os.path.join(ROOT, "results", "local"))
    ap.add_argument("--cloud", default=None)
    ap.add_argument("--out", default=os.path.join(ROOT, "report", "CS489_Phase2_Presentation.pptx"))
    a = ap.parse_args()
    rd = a.cloud or a.results
    m = {p: json.load(open(os.path.join(rd, f"metrics_{p}.json")))["policies"] for p in ("Pop1", "Pop2")}
    timing = json.load(open(os.path.join(a.cloud, "cloud_timing.json"))) if a.cloud else None
    sv = lambda p, k: m[p][k]["saving_vs_standard_pct"]
    fig = lambda n: os.path.join(ROOT, "figures", n)

    prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    s = slide(prs, "Learning-Based Hot and Cold Data Classification for Cost-Efficient Cloud Storage Tiering",
              "Introduce the team and the one-line idea: we let a model decide which S3 storage class each piece of "
              "data should live in, and we run that decision pipeline on Microsoft Azure.", "CS489 Cloud Computing - Phase 2")
    text(s, 0.6, 2.6, 12, 0.6, "Ahmed Mohamed Tarek  ·  Omar Mohamed Ahmed  ·  Sandra Philip  ·  Janna Emad", 18, MUTED)
    text(s, 0.6, 3.2, 12, 0.6, "Supervised by Dr. Rabab Nabawy  ·  MSA University", 16, MUTED)
    stat(s, 0.6, 4.5, f"{sv('Pop1','ml_forecast_cost'):.0f}% / {sv('Pop2','ml_forecast_cost'):.0f}%",
         "simulated S3 cost saving vs. S3 Standard (Pop1 / Pop2)", ORANGE)
    stat(s, 5.0, 4.5, f"{sv('Pop1','rule_last_access'):.0f}% / {sv('Pop2','rule_last_access'):.0f}%", "rule baseline saving")
    stat(s, 9.2, 4.5, "$0", "cloud spend (Azure for Students credit)")

    s = slide(prs, "Problem: the right storage class depends on future access",
              "Explain the price asymmetry: cold tiers are 6x cheaper to store but charge for every read and have "
              "minimum durations. A wrong move in either direction costs money. Tier choice is a prediction problem.",
              "Problem")
    text(s, 0.6, 1.8, 6.2, 5, [
        "S3 Standard: $0.023 per GB-month, free reads",
        "Standard-IA: $0.0125 per GB-month, $0.01 per GB read, 30-day minimum",
        "Glacier Instant Retrieval: $0.004 per GB-month, $0.03 per GB read, 90-day minimum",
        "All three return data in milliseconds, so the choice is pure cost",
        "Rules wait 30 to 90 days of silence; they move data late and sometimes wrong"], 18)
    text(s, 7.2, 1.9, 5.6, 4, ["Goal", "Predict hot / warm / cold for every namespace each 4 weeks and place it in "
                               "the cheapest class, counting transition and early-deletion fees."], 20, ACCENT)

    s = slide(prs, "Dataset: real Dropbox access traces", "These are the traces published with paper [1] from our "
              "Phase 1 review. We use the full data; it is small enough for the Free Tier.", "Data")
    text(s, 0.6, 1.8, 12, 5, [
        "Source: Motta et al., Computer Communications 2026 (Phase 1 paper [1]), public GitHub repository",
        "Pop1: 12,759 namespaces × 32 weeks  ·  Pop2: 4,954 namespaces × 48 weeks  ·  weekly accesses and bytes stored",
        "66,151 decision samples, 19 features from the past only (recency, frequency, trend, volume, age)",
        "Chronological split: earliest weeks train, next week validates, latest half tests",
        "Stored in Azure Blob Storage: raw/ and processed/ prefixes, encrypted, no public access"], 20)

    s = slide(prs, "Cloud architecture on Microsoft Azure", "Walk through Fig. 1: deploy.sh, run from Azure Cloud "
              "Shell, creates the storage account, uploads data and code, and launches a small Linux VM with a "
              "short-lived SAS token. The VM runs the three steps, writes results and its log to Blob Storage and "
              "shuts down; the script then deletes it.", "Architecture")
    s.shapes.add_picture(fig("fig1_architecture.png"), Inches(0.9), Inches(1.6), height=Inches(5.6))

    s = slide(prs, "Methods: baseline vs. proposed", "The baseline is the rule operators configure by hand. The "
              "proposed approach forecasts how many accesses will happen and lets the price list decide; because "
              "cost is linear in accesses, plugging in the forecast gives the expected cost of each tier.", "Methods")
    text(s, 0.6, 1.8, 5.8, 5, ["Baseline: last-access rule",
                               "≥ 5 weeks without access → Standard-IA",
                               "≥ 13 weeks → Glacier IR, else Standard",
                               "References: All Standard, simulated S3 Intelligent-Tiering, oracle"], 18)
    text(s, 6.9, 1.8, 6, 5, ["Proposed: forecast + cost model",
                             "Poisson gradient-boosted trees forecast accesses in the next 4 weeks",
                             "S3 cost model (official price list) turns the forecast into expected cost per tier",
                             "Choose argmin of expected cost + switching cost, with safety factor α",
                             "Compared with tier classifiers as in [1], plain and cost-sensitive"], 18)

    s = slide(prs, "Results: cost saving on the test period", "Point at the orange bars. Both learned approaches "
              "save several times what the rule does. Accuracy is not cost: the plain classifier has the best F1 "
              "but saves least among the learned models.", "Results")
    s.shapes.add_picture(fig("fig2_savings.png"), Inches(0.8), Inches(1.6), width=Inches(11.7))

    s = slide(prs, "Sensitivity: how much each read returns matters",
              "Honest limit: when each access reads a lot of data, bursts on cold data are expensive and "
              "Intelligent-Tiering, which has no retrieval fee, becomes the safer choice.", "Discussion")
    s.shapes.add_picture(fig("fig3_sensitivity.png"), Inches(0.8), Inches(1.6), width=Inches(11.7))

    s = slide(prs, "Cloud execution on Azure", "Show the storage container, the run log and the deleted VM in the "
              "activity log. Numbers come from results/cloud/cloud_timing.json.", "Cloud")
    vm = (timing.get("vm_size") or "Azure VM") if timing else "B-series VM"
    loc = (timing.get("location") or "") if timing else "allowed region"
    if timing:
        stat(s, 0.6, 2.0, f"{timing['total_s']} s", f"end-to-end on {vm}")
        stat(s, 4.8, 2.0, f"{timing['train_eval_s']} s", "training + evaluation (both traces)")
        stat(s, 9.0, 2.0, f"{timing['inference_s']} s", "inference, tier plans")
    else:
        text(s, 0.6, 2.0, 12, 1, "[Fill after the Azure run: rebuild with --cloud results/cloud]", 20, ORANGE, True)
    text(s, 0.6, 4.2, 12, 3, [f"Azure {loc} · {vm} · Ubuntu 24.04 · Python {(timing or {}).get('python', '3.12')} · scikit-learn 1.6.1",
                              "Deterministic: same costs locally and on Azure (random_state 42, pinned versions)",
                              "Cost to the team: $0 (Azure for Students credit, no card); VM deleted after the run"], 18)

    s = slide(prs, "Limitations and next steps", "Be direct about the assumptions; examiners value honesty about "
              "simulated costs.", "Outlook")
    text(s, 0.6, 1.8, 6, 5, ["Limitations", "Bytes read per access is assumed (traces lack it)",
                             "Costs simulated from the price list, not billed on 6 TB",
                             "Two traces, one validation week"], 18)
    text(s, 6.9, 1.8, 6, 5, ["Final phase", "Rolling validation, quantile forecasts",
                             "Hybrid with Intelligent-Tiering when uncertain",
                             "Price Azure Hot/Cool/Cold tiers too; schedule with Azure Functions"], 18)

    s = slide(prs, "Live demo", "Follow DEMO.md. Keep Azure Cloud Shell and the storage account open in two tabs "
              "before you start.", "Demo")
    text(s, 0.6, 1.8, 12, 5, ["1  Cloud Shell: bash cloud/deploy.sh  (storage, upload, launch VM)",
                              "2  Portal > Virtual machines: hotcold-run running, no inbound ports",
                              "3  Storage account > Containers > tiering: processed/, models/, results/, logs/",
                              "4  Open results/summary.csv and tiering_plan_Pop1.csv",
                              "5  VM deleted by collect.sh; bash cloud/teardown.sh after grading"], 22)
    prs.save(a.out)
    print("slides written to", a.out)


if __name__ == "__main__":
    main()
