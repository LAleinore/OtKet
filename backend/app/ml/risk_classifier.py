"""Random Forest fire-risk classification and the 0-100 risk score."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.ml.feature_engineering import FEATURE_NAMES
from app.ml.model_loader import load_models

CLASSES = ["NORMAL", "WARNING", "CRITICAL", "SENSOR_FAULT"]


@dataclass
class ClassificationResult:
    predicted_class: str
    probabilities: dict[str, float]
    confidence: float
    contributions: list[dict] = field(default_factory=list)


def classify_many(matrix: np.ndarray) -> list[ClassificationResult]:
    m = load_models()
    clf = m.classifier
    out = []
    for i, proba in enumerate(clf.predict_proba(matrix)):
        probs = {str(c): float(p) for c, p in zip(clf.classes_, proba)}
        for c in CLASSES:
            probs.setdefault(c, 0.0)
        pred = max(probs, key=probs.get)
        out.append(ClassificationResult(
            predicted_class=pred,
            probabilities=probs,
            confidence=probs[pred],
            contributions=feature_contributions(matrix[i:i + 1]),
        ))
    return out


def classify(vector: np.ndarray) -> ClassificationResult:
    return classify_many(vector)[0]


def feature_contributions(vector: np.ndarray, top: int = 6) -> list[dict]:
    """Local attribution: global RF importance x |deviation from normal reference| (z-score).

    This is a transparent heuristic (not SHAP); it highlights which inputs deviate most from
    typical NORMAL windows, weighted by how much the forest relies on each input.
    """
    m = load_models()
    ref = m.metadata["normal_reference"]
    imp = {d["feature"]: d["importance"] for d in m.metadata["classifier"]["feature_importances"]}
    raw = []
    for i, f in enumerate(FEATURE_NAMES):
        x = float(vector[0, i])
        z = (x - ref["mean"][f]) / ref["std"][f]
        raw.append((f, x, z, imp.get(f, 0.0) * min(abs(z), 10.0)))
    total = sum(r[3] for r in raw) or 1.0
    out = [
        {"feature": f, "value": round(x, 4), "z_score": round(z, 2), "weight": round(w / total, 4),
         "direction": "above normal" if z > 0 else "below normal"}
        for f, x, z, w in sorted(raw, key=lambda r: r[3], reverse=True)[:top]
    ]
    return out


def compute_risk_score(probs: dict[str, float], anomaly_score: float, rule_status: str) -> tuple[float, list[dict]]:
    """Risk 0-100. 0-29 Normal, 30-59 Warning, 60-100 Critical.

    risk = 85 * (0.45*P(WARNING) + 1.0*P(CRITICAL)) + 15 * anomaly_score,
    then floored by the independent safety rules (WARNING >= 30, CRITICAL >= 60).
    """
    pw, pc = probs.get("WARNING", 0.0), probs.get("CRITICAL", 0.0)
    ai_part = 85.0 * (0.45 * pw + 1.0 * pc)
    an_part = 15.0 * float(anomaly_score)
    score = ai_part + an_part
    parts = [
        {"component": "AI class probabilities", "points": round(ai_part, 1),
         "detail": f"85 x (0.45 x P(WARNING)={pw:.2f} + P(CRITICAL)={pc:.2f})"},
        {"component": "Anomaly score", "points": round(an_part, 1),
         "detail": f"15 x anomaly score {anomaly_score:.2f}"},
    ]
    floor = 60.0 if rule_status == "CRITICAL" else 30.0 if rule_status == "WARNING" else 0.0
    if score < floor:
        parts.append({"component": "Safety rule floor", "points": round(floor - score, 1),
                      "detail": f"Safety rules reported {rule_status}; minimum score {floor:.0f}"})
        score = floor
    return round(float(min(max(score, 0.0), 100.0)), 1), parts


def risk_band(score: float) -> str:
    return "CRITICAL" if score >= 60 else "WARNING" if score >= 30 else "NORMAL"
