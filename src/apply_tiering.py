"""Inference: recommend a storage tier for every namespace for the next 4 weeks.

  python apply_tiering.py --raw data/raw --model-dir models --pop Pop1 --output results
Uses the latest weeks of the trace as "now", the trained forecaster and the
S3 cost model, and writes a tiering plan (CSV) plus a short summary (JSON).
"""
import argparse
import json
import os
import time

import joblib
import numpy as np

import pricing as P
from preprocess import HORIZON, features_at, load_pop, to_arrays


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raw", default="data/raw")
    p.add_argument("--model-dir", default="models")
    p.add_argument("--pop", default="Pop1")
    p.add_argument("--output", default="results")
    args = p.parse_args()
    os.makedirs(args.output, exist_ok=True)
    bundle = joblib.load(os.path.join(args.model_dir, f"model_{args.pop}.joblib"))
    cm = P.CostModel(read_mb=bundle["read_mb"])
    acc, vol, ns, first_vol = to_arrays(*load_pop(args.raw, args.pop))
    t = acc.shape[1]  # decide for the weeks after the end of the trace
    t0 = time.time()
    f, _ = features_at(acc, vol, ns, first_vol, t)
    pred = np.clip(bundle["forecaster"].predict(f[bundle["features"]]), 0, None)
    vols = np.repeat(f["vol_gb"].to_numpy()[:, None], HORIZON, axis=1)
    cost = cm.horizon_costs(bundle["alpha"] * pred, vols)
    tier = cost.argmin(1)
    infer_s = time.time() - t0
    f = f[["namespace", "vol_gb", "weeks_since_access", "acc_sum4"]].copy()
    f["forecast_accesses_4w"] = pred.round(2)
    for j, name in enumerate(P.TIER_NAMES):
        f[f"exp_cost_{name}"] = cost[:, j].round(6)
    f["recommended_tier"] = [P.TIER_NAMES[j] for j in tier]
    f.to_csv(os.path.join(args.output, f"tiering_plan_{args.pop}.csv"), index=False)
    summary = {"pop": args.pop, "namespaces": int(len(f)), "inference_seconds": infer_s,
               "alpha": float(bundle["alpha"]), "read_mb": float(bundle["read_mb"]),
               "tier_counts": {n: int((tier == j).sum()) for j, n in enumerate(P.TIER_NAMES)},
               "tier_gb": {n: float(f["vol_gb"][tier == j].sum()) for j, n in enumerate(P.TIER_NAMES)},
               "expected_cost_all_standard_usd": float(cost[:, 0].sum()),
               "expected_cost_plan_usd": float(cost.min(1).sum())}
    with open(os.path.join(args.output, f"tiering_summary_{args.pop}.json"), "w") as fh:
        json.dump(summary, fh, indent=2)
    print("[apply_tiering]", json.dumps(summary))


if __name__ == "__main__":
    main()
