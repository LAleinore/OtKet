"""Isolation Forest anomaly detection (StandardScaler -> IsolationForest pipeline)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.ml.model_loader import load_models


@dataclass
class AnomalyResult:
    raw_score: float      # -score_samples: higher = more anomalous
    score: float          # calibrated to 0..1 (0 = typical normal window, 1 = strongly anomalous)
    is_anomaly: bool      # IsolationForest decision (decision_function < 0)


def detect_many(matrix: np.ndarray) -> list[AnomalyResult]:
    m = load_models()
    pipe = m.anomaly
    raw = -pipe.score_samples(matrix)
    calib = m.metadata["anomaly_detector"]["calibration"]
    lo, hi = calib["raw_p50_normal"], calib["raw_p95_critical"]
    thr = calib["raw_threshold"]
    scores = np.clip((raw - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    # raw > threshold  <=>  decision_function < 0  <=>  predict == -1
    return [AnomalyResult(float(r), float(s), bool(r > thr)) for r, s in zip(raw, scores)]


def detect(vector: np.ndarray) -> AnomalyResult:
    return detect_many(vector)[0]
