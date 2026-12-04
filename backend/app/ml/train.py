"""Train the FireGuard 360 models.

Usage (from backend/):  python -m app.ml.train  [--samples-per-class 2500] [--seed 42]

Produces in ML model dir (default ../ml/models):
  - anomaly_detector.joblib   StandardScaler + IsolationForest (trained on NORMAL windows only)
  - risk_classifier.joblib    RandomForestClassifier (NORMAL/WARNING/CRITICAL/SENSOR_FAULT)
  - model_metadata.json       version, dataset info, and evaluation metrics on the held-out test split
and the dataset CSV in the dataset dir (default ../ml/datasets).
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.core.config import get_settings
from app.ml.dataset import CLASSES, DEFAULT_SEED, generate_dataset
from app.ml.feature_engineering import FEATURE_NAMES, WINDOW_SECONDS

MODEL_VERSION = "1.0.0"
log = logging.getLogger("fireguard.train")


def train(samples_per_class: int = 2500, seed: int = DEFAULT_SEED, model_dir: str | None = None,
          dataset_dir: str | None = None) -> dict:
    s = get_settings()
    mdir = Path(model_dir or s.model_dir)
    ddir = Path(dataset_dir or s.dataset_dir)
    mdir.mkdir(parents=True, exist_ok=True)
    ddir.mkdir(parents=True, exist_ok=True)

    df = generate_dataset(samples_per_class=samples_per_class, seed=seed)
    df.to_csv(ddir / "synthetic_sensor_dataset.csv", index=False)

    X = df[FEATURE_NAMES].to_numpy(dtype=float)
    y = df["label"].to_numpy()
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=seed, stratify=y
    )

    # ---------------- Random Forest risk classifier ----------------
    rf = RandomForestClassifier(
        n_estimators=200, max_depth=14, min_samples_leaf=2, class_weight="balanced",
        random_state=seed, n_jobs=-1,
    )
    cv_scores = cross_val_score(rf, X_train, y_train, cv=5, scoring="accuracy", n_jobs=-1)
    rf.fit(X_train, y_train)
    y_pred = rf.predict(X_test)
    labels = CLASSES
    prec, rec, f1, support = precision_recall_fscore_support(y_test, y_pred, labels=labels, zero_division=0)
    mp, mr, mf, _ = precision_recall_fscore_support(y_test, y_pred, labels=labels, average="macro", zero_division=0)
    cm = confusion_matrix(y_test, y_pred, labels=labels)
    importances = sorted(
        ({"feature": f, "importance": float(v)} for f, v in zip(FEATURE_NAMES, rf.feature_importances_)),
        key=lambda d: d["importance"], reverse=True,
    )

    # ---------------- Isolation Forest anomaly detector ----------------
    normal_train = X_train[y_train == "NORMAL"]
    iforest = Pipeline([
        ("scaler", StandardScaler()),
        ("iforest", IsolationForest(n_estimators=300, contamination=0.03, random_state=seed)),
    ])
    iforest.fit(normal_train)
    # raw anomaly score: higher = more anomalous
    raw_test = -iforest.score_samples(X_test)
    flagged = iforest.predict(X_test) == -1
    normal_raw_train = -iforest.score_samples(normal_train)
    crit_raw = raw_test[y_test == "CRITICAL"]
    calib = {
        "raw_p50_normal": float(np.percentile(normal_raw_train, 50)),
        "raw_p95_critical": float(np.percentile(crit_raw, 95)) if len(crit_raw) else float(raw_test.max()),
        # threshold equivalent to the fitted IsolationForest offset (decision_function < 0)
        "raw_threshold": float(-iforest.named_steps["iforest"].offset_),
    }
    is_abnormal = y_test != "NORMAL"
    a_tp = int(np.sum(flagged & is_abnormal))
    a_fp = int(np.sum(flagged & ~is_abnormal))
    a_fn = int(np.sum(~flagged & is_abnormal))
    a_prec = a_tp / (a_tp + a_fp) if (a_tp + a_fp) else 0.0
    a_rec = a_tp / (a_tp + a_fn) if (a_tp + a_fn) else 0.0
    anomaly_metrics = {
        "evaluated_as": "binary: NORMAL vs any non-normal class, on the held-out test split",
        "precision": a_prec,
        "recall": a_rec,
        "f1": (2 * a_prec * a_rec / (a_prec + a_rec)) if (a_prec + a_rec) else 0.0,
        "roc_auc": float(roc_auc_score(is_abnormal.astype(int), raw_test)),
        "flag_rate_by_class": {c: float(flagged[y_test == c].mean()) for c in labels},
        "false_positive_rate_normal": float(flagged[~is_abnormal].mean()),
    }

    meta = {
        "model_version": MODEL_VERSION,
        "trained_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "sklearn_version": sklearn.__version__,
        "random_seed": seed,
        "window_seconds": WINDOW_SECONDS,
        "feature_names": FEATURE_NAMES,
        "classes": labels,
        "dataset": {
            "synthetic": True,
            "note": "Synthetic, scenario-generated data. Not a substitute for real fire certification data.",
            "total_samples": int(len(df)),
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
            "class_counts": {c: int((y == c).sum()) for c in labels},
        },
        "classifier": {
            "algorithm": "RandomForestClassifier",
            "params": {"n_estimators": 200, "max_depth": 14, "min_samples_leaf": 2, "class_weight": "balanced"},
            "accuracy": float(accuracy_score(y_test, y_pred)),
            "precision_macro": float(mp),
            "recall_macro": float(mr),
            "f1_macro": float(mf),
            "cv_accuracy_mean": float(cv_scores.mean()),
            "cv_accuracy_std": float(cv_scores.std()),
            "per_class": {
                c: {"precision": float(p), "recall": float(r), "f1": float(f), "support": int(n)}
                for c, p, r, f, n in zip(labels, prec, rec, f1, support)
            },
            "confusion_matrix": {"labels": labels, "matrix": cm.tolist()},
            "feature_importances": importances,
        },
        "anomaly_detector": {
            "algorithm": "IsolationForest",
            "preprocessing": "StandardScaler (fit on NORMAL training windows)",
            "params": {"n_estimators": 300, "contamination": 0.03},
            "trained_on": int(len(normal_train)),
            "calibration": calib,
            "metrics": anomaly_metrics,
        },
        # Reference statistics of NORMAL windows, used for per-instance explanations.
        "normal_reference": {
            "mean": dict(zip(FEATURE_NAMES, map(float, normal_train.mean(axis=0)))),
            "std": dict(zip(FEATURE_NAMES, map(float, normal_train.std(axis=0) + 1e-6))),
        },
    }

    joblib.dump(rf, mdir / "risk_classifier.joblib")
    joblib.dump(iforest, mdir / "anomaly_detector.joblib")
    (mdir / "model_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log.info("Models saved to %s (accuracy=%.4f)", mdir, meta["classifier"]["accuracy"])
    return meta


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Train FireGuard 360 ML models on synthetic data")
    ap.add_argument("--samples-per-class", type=int, default=2500)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = ap.parse_args()
    meta = train(args.samples_per_class, args.seed)
    c = meta["classifier"]
    print(f"Dataset: {meta['dataset']['total_samples']} synthetic samples "
          f"(train {meta['dataset']['train_samples']}, test {meta['dataset']['test_samples']})")
    print(f"RandomForest  accuracy={c['accuracy']:.4f} precision={c['precision_macro']:.4f} "
          f"recall={c['recall_macro']:.4f} f1={c['f1_macro']:.4f}")
    a = meta["anomaly_detector"]["metrics"]
    print(f"IsolationForest precision={a['precision']:.4f} recall={a['recall']:.4f} roc_auc={a['roc_auc']:.4f}")
    print("Confusion matrix (rows=true, cols=pred):", c["confusion_matrix"]["labels"])
    for lbl, row in zip(c["confusion_matrix"]["labels"], c["confusion_matrix"]["matrix"]):
        print(f"  {lbl:<13} {row}")


if __name__ == "__main__":
    main()
