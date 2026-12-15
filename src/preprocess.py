"""Turn raw weekly traces into per-(namespace, decision week) samples.

Runs locally or as a SageMaker Processing job:
  python preprocess.py --input data/raw --output data/processed
Raw files: access_<Pop>.txt and vol_bytes_<Pop>.txt (whitespace separated,
one row per namespace, one column per week).
"""
import argparse
import os
import time

import numpy as np
import pandas as pd

HIST = 8      # weeks of history needed before the first decision
HORIZON = 4   # weeks each placement decision covers
STEP = 4      # weeks between decisions
GB = 1024 ** 3


def load_pop(raw_dir, pop):
    acc = pd.read_csv(os.path.join(raw_dir, f"access_{pop}.txt"), sep=r"\s+", index_col=0)
    vol = pd.read_csv(os.path.join(raw_dir, f"vol_bytes_{pop}.txt"), sep=r"\s+", index_col=0)
    assert acc.index.equals(vol.index) and list(acc.columns) == list(vol.columns)
    acc = acc[~acc.index.duplicated()].fillna(0).clip(lower=0)
    vol = vol.loc[acc.index].fillna(0).clip(lower=0)
    return acc, vol


def features_at(acc, vol, ns, first_vol, t):
    """Features for every namespace that exists at decision week t, using
    only weeks < t. acc and vol are (n, weeks) arrays (vol in GB)."""
    keep = vol[:, t - 1] > 0
    a, v = acc[keep, :t], vol[keep, :t]
    h8 = a[:, -8:]
    ever = a > 0
    weeks_since = np.where(ever.any(1), t - 1 - (ever.shape[1] - 1 - ever[:, ::-1].argmax(1)), t)
    prev_vol = np.maximum(v[:, -5], 1e-6)
    f = pd.DataFrame({
        "namespace": ns[keep], "t": t,
        "acc_w1": a[:, -1], "acc_w2": a[:, -2], "acc_w3": a[:, -3], "acc_w4": a[:, -4],
        "acc_sum4": a[:, -4:].sum(1), "acc_sum8": h8.sum(1),
        "acc_std8": h8.std(1), "acc_max8": h8.max(1),
        "active_weeks8": (h8 > 0).sum(1),
        "trend4": a[:, -4:].sum(1) - a[:, -8:-4].sum(1),
        "weeks_since_access": weeks_since,
        "never_accessed": (~ever.any(1)).astype(int),
        "acc_total_hist": a.sum(1),
        "active_frac_hist": ever.mean(1),
        "vol_gb": v[:, -1],
        "log_vol_gb": np.log10(v[:, -1]),
        "vol_growth4": np.clip(v[:, -1] / prev_vol - 1, -1, 100),
        "age_weeks": t - first_vol[keep],
        "acc_per_gb4": a[:, -4:].sum(1) / np.maximum(v[:, -1], 1e-3),
    })
    return f, keep


def to_arrays(acc_df, vol_df):
    acc = acc_df.to_numpy(dtype=float)
    vol = vol_df.to_numpy(dtype=float) / GB
    first_vol = np.where((vol > 0).any(1), (vol > 0).argmax(1), vol.shape[1])
    return acc, vol, acc_df.index.to_numpy(), first_vol


def build_samples(pop, acc_df, vol_df):
    acc, vol, ns, first_vol = to_arrays(acc_df, vol_df)
    rows = []
    for t in range(HIST, acc.shape[1] - HORIZON + 1, STEP):
        f, keep = features_at(acc, vol, ns, first_vol, t)
        # targets and cost-accounting columns (future weeks, never used as features)
        f["y_acc"] = acc[keep, t:t + HORIZON].sum(1)
        for w in range(HORIZON):
            f[f"fut_vol_gb_{w}"] = vol[keep, t + w]
            f[f"fut_acc_{w}"] = acc[keep, t + w]
        f.insert(0, "pop", pop)
        rows.append(f)
    return pd.concat(rows, ignore_index=True)


FEATURES = ["acc_w1", "acc_w2", "acc_w3", "acc_w4", "acc_sum4", "acc_sum8", "acc_std8",
            "acc_max8", "active_weeks8", "trend4", "weeks_since_access", "never_accessed",
            "acc_total_hist", "active_frac_hist", "vol_gb", "log_vol_gb", "vol_growth4",
            "age_weeks", "acc_per_gb4"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", default=os.environ.get("SM_INPUT", "/opt/ml/processing/input"))
    p.add_argument("--output", default="/opt/ml/processing/output")
    p.add_argument("--pops", default="Pop1,Pop2")
    args = p.parse_args()
    os.makedirs(args.output, exist_ok=True)
    t0 = time.time()
    for pop in args.pops.split(","):
        acc, vol = load_pop(args.input, pop)
        s = build_samples(pop, acc, vol)
        path = os.path.join(args.output, f"samples_{pop}.csv.gz")
        s.to_csv(path, index=False)
        print(f"[preprocess] {pop}: {acc.shape[0]} namespaces x {acc.shape[1]} weeks -> "
              f"{len(s)} samples, {s.t.nunique()} decision points -> {path}")
    print(f"[preprocess] done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
