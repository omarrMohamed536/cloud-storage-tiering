"""Train, evaluate and compare tiering policies.

Runs locally or as a SageMaker Training job (scikit-learn container):
  python train.py --train data/processed --model-dir models --output-dir results

Policies compared on a chronological test period:
  all_standard      keep everything in S3 Standard (no tiering)
  rule_last_access  baseline: last-access rule (30 d -> Standard-IA, 90 d -> Glacier IR)
  s3_intelligent    simulated S3 Intelligent-Tiering (AWS managed, per-object fee)
  ml_classifier     HistGradientBoosting classifier trained on oracle tier labels
  ml_forecast_cost  proposed: Poisson access forecaster + expected-cost tier choice
                    with switch-cost awareness
  oracle            perfect knowledge of future accesses (myopic, lower reference)
"""
import argparse
import json
import os
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, mean_poisson_deviance

import pricing as P
from preprocess import FEATURES, HORIZON

SEED = 42
GRID = [dict(learning_rate=lr, max_leaf_nodes=leaves) for lr in (0.05, 0.1) for leaves in (15, 31)]


def fut_vol(df):
    return df[[f"fut_vol_gb_{w}" for w in range(HORIZON)]].to_numpy()


def last_vol(df):
    return np.repeat(df["vol_gb"].to_numpy()[:, None], HORIZON, axis=1)


def oracle_labels(df, cm):
    return cm.horizon_costs(df["y_acc"].to_numpy(), fut_vol(df)).argmin(1)


def split_points(df):
    pts = sorted(df["t"].unique())
    n_test = len(pts) // 2
    return pts[: len(pts) - n_test - 1], [pts[len(pts) - n_test - 1]], pts[len(pts) - n_test:]


# ---------------------------------------------------------------- policies
def rule_policy(df, state, cm):
    w = df["weeks_since_access"].to_numpy()
    return np.where(w >= 13, P.GLACIER_IR, np.where(w >= 5, P.STANDARD_IA, P.STANDARD))


def forecast_policy(model, switch_aware=True, alpha=1.0):
    """alpha >= 1 inflates the forecast, a safety margin against the
    asymmetric penalty of putting a busy namespace in a cold tier."""
    def policy(df, state, cm):
        pred = alpha * np.clip(model.predict(df[FEATURES]), 0, None)
        exp_cost = cm.horizon_costs(pred, last_vol(df))
        if switch_aware:
            cur, days = state
            for j in range(3):
                exp_cost[:, j] += cm.switch_cost(cur, np.full(len(df), j), df["vol_gb"].to_numpy(), days)
        return exp_cost.argmin(1)
    return policy


def classifier_policy(model):
    return lambda df, state, cm: model.predict(df[FEATURES]).astype(int)


def oracle_policy(df, state, cm):
    return oracle_labels(df, cm)


# ---------------------------------------------------------------- simulation
def simulate(df, policy, points, cost_points, cm):
    """Run a placement policy over decision points in order; namespaces carry
    their tier and days-in-tier between decisions. Returns cost over cost_points."""
    tier, days = {}, {}
    total = {"storage_access": 0.0, "switch": 0.0}
    preds, n_moves = [], 0
    for t in points:
        d = df[df["t"] == t]
        ns = d["namespace"].to_numpy()
        cur = np.array([tier.get(k, P.STANDARD) for k in ns])
        dd = np.array([days.get(k, 10_000) for k in ns])
        new = np.asarray(policy(d, (cur, dd), cm))
        sw = cm.switch_cost(cur, new, d["vol_gb"].to_numpy(), dd)
        hc = cm.horizon_costs(d["y_acc"].to_numpy(), fut_vol(d))[np.arange(len(d)), new]
        if t in cost_points:
            total["storage_access"] += hc.sum()
            total["switch"] += sw.sum()
            n_moves += int((cur != new).sum())
            preds.append(pd.DataFrame({"t": t, "namespace": ns, "pred": new}))
        for k, c, n, x in zip(ns, cur, new, dd):
            tier[k] = n
            days[k] = (x if c == n else 0) + HORIZON * 7
    total["total"] = total["storage_access"] + total["switch"]
    total["tier_moves"] = n_moves
    return total, pd.concat(preds, ignore_index=True)


def simulate_intelligent_tiering(df, cost_points, cm):
    """Weekly approximation of S3 Intelligent-Tiering: an object moves to the
    Infrequent tier after 30 days without access, to Archive Instant after 90,
    and back to Frequent on access; no retrieval fees; monitoring fee per object."""
    cost = 0.0
    for t in cost_points:
        d = df[df["t"] == t]
        counter = d["weeks_since_access"].to_numpy().astype(float)
        for w in range(HORIZON):
            a = d[f"fut_acc_{w}"].to_numpy()
            v = d[f"fut_vol_gb_{w}"].to_numpy()
            counter = np.where(a > 0, 0, counter + 1)
            tier = np.where(counter >= 13, 2, np.where(counter >= 5, 1, 0))
            cost += (v * P.INT_STORAGE_GB_MONTH[tier]).sum() * 7 / P.DAYS_PER_MONTH
            cost += (a * P.INT_GET_PER_REQUEST).sum()
            cost += len(d) * cm.n_obj * P.INT_MONITORING_PER_OBJECT_MONTH * 7 / P.DAYS_PER_MONTH
    return {"storage_access": cost, "switch": 0.0, "total": cost, "tier_moves": None}


# ---------------------------------------------------------------- training
def regret_weight(df, cm):
    """Cost-sensitive sample weight: how much money is at stake for a sample
    (cost of its worst tier minus cost of its best tier)."""
    c = cm.horizon_costs(df["y_acc"].to_numpy(), fut_vol(df))
    return c.max(1) - c.min(1) + 1e-6


def make_classifier(g, train, cm, weighted):
    m = HistGradientBoostingClassifier(max_iter=300, early_stopping=False, random_state=SEED,
                                       class_weight=None if weighted else "balanced",
                                       learning_rate=g["learning_rate"], max_leaf_nodes=g["max_leaf_nodes"])
    return m.fit(train[FEATURES], oracle_labels(train, cm),
                 sample_weight=regret_weight(train, cm) if weighted else None)


def make_forecaster(g, train):
    m = HistGradientBoostingRegressor(loss="poisson", max_iter=300, early_stopping=False, random_state=SEED,
                                      learning_rate=g["learning_rate"], max_leaf_nodes=g["max_leaf_nodes"])
    w = np.maximum(train["vol_gb"].to_numpy(), 1e-3) if g.get("volume_weighted") else None
    return m.fit(train[FEATURES], train["y_acc"], sample_weight=w)


def _val_cost(df, policy, val_pts, cm):
    prev = [p for p in sorted(df["t"].unique()) if p < val_pts[0]][-1:]
    return simulate(df, policy, prev + val_pts, val_pts, cm)[0]["total"]


def fit_classifier(train, val, cm, df, val_pts, weighted):
    best = None
    for g in GRID:
        m = make_classifier(g, train, cm, weighted)
        c = _val_cost(df, classifier_policy(m), val_pts, cm)
        if best is None or c < best[0]:
            best = (c, g)
    return best[1], best[0]


def fit_forecaster(train, val, cm, df, val_pts):
    """Grid over tree size, learning rate, volume weighting and the safety
    factor alpha; selection criterion is simulated cost on the validation point."""
    best = None
    for g in GRID:
        for vw in (False, True):
            g2 = dict(g, volume_weighted=vw)
            m = make_forecaster(g2, train)
            for alpha in (1.0, 1.5, 2.0, 3.0, 5.0):
                c = _val_cost(df, forecast_policy(m, alpha=alpha), val_pts, cm)
                if best is None or c < best[0]:
                    best = (c, dict(g2, alpha=alpha))
    return best[1], best[0]


def classification_metrics(y_true, y_pred):
    return {"accuracy": accuracy_score(y_true, y_pred),
            "macro_f1": f1_score(y_true, y_pred, average="macro"),
            "f1_per_tier": dict(zip(P.TIER_NAMES, f1_score(y_true, y_pred, average=None, labels=[0, 1, 2]).tolist()))}


def evaluate_pop(df, cm, model_dir=None, pop=""):
    train_pts, val_pts, test_pts = split_points(df)
    tr, va = df[df.t.isin(train_pts)], df[df.t.isin(val_pts)]
    trva = df[df.t.isin(train_pts + val_pts)]
    test = df[df.t.isin(test_pts)]
    out = {"split": {"train_points": [int(x) for x in train_pts], "val_points": [int(x) for x in val_pts],
                     "test_points": [int(x) for x in test_pts], "n_train": len(tr), "n_val": len(va),
                     "n_test": len(test)}}

    g_clf, _ = fit_classifier(tr, va, cm, df, val_pts, weighted=False)
    g_cs, _ = fit_classifier(tr, va, cm, df, val_pts, weighted=True)
    g_fc, _ = fit_forecaster(tr, va, cm, df, val_pts)
    out["selected_hyperparameters"] = {"ml_classifier": g_clf, "ml_classifier_cost_sensitive": g_cs,
                                       "ml_forecast_cost": g_fc}

    t0 = time.time()
    clf = make_classifier(g_clf, trva, cm, weighted=False)
    t_clf = time.time() - t0
    t0 = time.time()
    clf_cs = make_classifier(g_cs, trva, cm, weighted=True)
    t_cs = time.time() - t0
    t0 = time.time()
    fc = make_forecaster(g_fc, trva)
    t_fc = time.time() - t0
    alpha = g_fc["alpha"]

    t0 = time.time()
    y_hat = np.clip(fc.predict(test[FEATURES]), 0, None)
    infer_ms_per_1k = (time.time() - t0) / len(test) * 1e6
    out["forecaster"] = {"test_mae_accesses": mean_absolute_error(test["y_acc"], y_hat),
                         "test_poisson_deviance": mean_poisson_deviance(test["y_acc"], y_hat + 1e-9),
                         "naive_last4_mae": mean_absolute_error(test["y_acc"], test["acc_sum4"]),
                         "train_seconds": t_fc, "inference_ms_per_1k": infer_ms_per_1k}

    sim_pts = val_pts + test_pts
    policies = {
        "all_standard": lambda d, s, c: np.zeros(len(d), dtype=int),
        "rule_last_access": rule_policy,
        "ml_classifier": classifier_policy(clf),
        "ml_classifier_cost_sensitive": classifier_policy(clf_cs),
        "ml_forecast_cost_alpha1": forecast_policy(fc, alpha=1.0),
        "ml_forecast_cost_no_switch": forecast_policy(fc, switch_aware=False, alpha=alpha),
        "ml_forecast_cost": forecast_policy(fc, switch_aware=True, alpha=alpha),
        "oracle": oracle_policy,
    }
    y_true = oracle_labels(test, cm)
    key = test[["t", "namespace"]].assign(y=y_true)
    res = {}
    for name, pol in policies.items():
        t0 = time.time()
        c, preds = simulate(df, pol, sim_pts, test_pts, cm)
        c["sim_seconds"] = time.time() - t0
        m = key.merge(preds, on=["t", "namespace"])
        c.update(classification_metrics(m["y"], m["pred"]))
        c["tier_share"] = (np.bincount(m["pred"], minlength=3) / len(m)).tolist()
        res[name] = c
    res["s3_intelligent_tiering"] = simulate_intelligent_tiering(df, test_pts, cm)
    base = res["all_standard"]["total"]
    for c in res.values():
        c["saving_vs_standard_pct"] = 100 * (1 - c["total"] / base)
    res["ml_classifier"]["train_seconds"] = t_clf
    res["ml_classifier_cost_sensitive"]["train_seconds"] = t_cs
    res["ml_forecast_cost"]["train_seconds"] = t_fc
    out["policies"] = res

    if model_dir:
        joblib.dump({"forecaster": fc, "alpha": alpha, "classifier": clf_cs, "features": FEATURES,
                     "read_mb": cm.read_gb * 1024}, os.path.join(model_dir, f"model_{pop}.joblib"))
    return out, fc


def sensitivity(df, read_mbs, g_fc, g_cs):
    """Savings vs. all-Standard when the megabytes read per access change. The
    forecaster is trained once (its target, the access count, does not depend
    on prices); the cost-sensitive classifier is retrained because its labels
    and weights do. Hyperparameters are those selected at the default setting."""
    rows = []
    train_pts, val_pts, test_pts = split_points(df)
    trva = df[df.t.isin(train_pts + val_pts)]
    fc = make_forecaster(g_fc, trva)
    for r in read_mbs:
        cm = P.CostModel(read_mb=r)
        clf = make_classifier(g_cs, trva, cm, weighted=True)
        pols = {"all_standard": lambda d, s, c: np.zeros(len(d), dtype=int), "rule_last_access": rule_policy,
                "ml_classifier_cost_sensitive": classifier_policy(clf),
                "ml_forecast_cost": forecast_policy(fc, alpha=g_fc["alpha"]), "oracle": oracle_policy}
        costs = {n: simulate(df, p, val_pts + test_pts, test_pts, cm)[0]["total"] for n, p in pols.items()}
        costs["s3_intelligent_tiering"] = simulate_intelligent_tiering(df, test_pts, cm)["total"]
        for n, c in costs.items():
            rows.append({"read_mb": r, "policy": n, "cost_usd": c,
                         "saving_vs_standard_pct": 100 * (1 - c / costs["all_standard"])})
    return pd.DataFrame(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--train", default=os.environ.get("SM_CHANNEL_TRAIN", "data/processed"))
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "models"))
    p.add_argument("--output-dir", default=os.environ.get("SM_OUTPUT_DATA_DIR", "results"))
    p.add_argument("--pops", default="Pop1,Pop2")
    p.add_argument("--read-mb", type=float, default=16.0)
    p.add_argument("--sensitivity", default="1,4,16,64,256")
    args = p.parse_args()
    os.makedirs(args.model_dir, exist_ok=True)
    os.makedirs(args.output_dir, exist_ok=True)
    t_start = time.time()
    cm = P.CostModel(read_mb=args.read_mb)
    summary, sens = [], []
    for pop in args.pops.split(","):
        df = pd.read_csv(os.path.join(args.train, f"samples_{pop}.csv.gz"))
        t0 = time.time()
        out, _ = evaluate_pop(df, cm, args.model_dir, pop)
        out["wall_seconds"] = time.time() - t0
        out["read_mb"] = args.read_mb
        with open(os.path.join(args.output_dir, f"metrics_{pop}.json"), "w") as f:
            json.dump(out, f, indent=2, default=float)
        for name, c in out["policies"].items():
            summary.append({"pop": pop, "policy": name, "cost_usd": round(c["total"], 2),
                            "switch_cost_usd": round(c["switch"], 2),
                            "saving_vs_standard_pct": round(c["saving_vs_standard_pct"], 2),
                            "accuracy": round(c.get("accuracy", np.nan), 4),
                            "macro_f1": round(c.get("macro_f1", np.nan), 4),
                            "tier_moves": c.get("tier_moves")})
            print(f"[train] {pop:5s} {name:28s} cost=${c['total']:8.2f} "
                  f"saving={c['saving_vs_standard_pct']:6.2f}%  macroF1={c.get('macro_f1', float('nan')):.3f}")
        if args.sensitivity:
            hp = out["selected_hyperparameters"]
            s = sensitivity(df, [float(x) for x in args.sensitivity.split(",")],
                            hp["ml_forecast_cost"], hp["ml_classifier_cost_sensitive"])
            s.insert(0, "pop", pop)
            sens.append(s)
    pd.DataFrame(summary).to_csv(os.path.join(args.output_dir, "summary.csv"), index=False)
    if sens:
        pd.concat(sens).to_csv(os.path.join(args.output_dir, "sensitivity.csv"), index=False)
    print(f"[train] total wall time {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
