"""End-to-end analysis pipeline: features -> Isolation Forest -> Random Forest -> rules -> final status."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from app.ml import anomaly_detector, risk_classifier
from app.ml.explanation import RECOMMENDATIONS, build_explanation, risk_factors
from app.ml.feature_engineering import Window, compute_features, to_vector
from app.services.rule_engine import RuleInput, combine_status, evaluate_rules


@dataclass
class AnalysisOutcome:
    features: dict[str, float]
    ai_prediction: str
    probabilities: dict[str, float]
    confidence: float
    anomaly_score: float
    anomaly_raw: float
    is_anomaly: bool
    rule_status: str
    rule_reasons: list[dict]
    final_status: str
    risk_score: float
    risk_components: list[dict]
    contributions: list[dict]
    factors: list[dict]
    explanation: str
    recommended_action: str
    window_summary: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def analyze(window: Window, rule_input: RuleInput, thresholds: dict[str, float]) -> AnalysisOutcome:
    return analyze_many([(window, rule_input)], thresholds)[0]


def analyze_many(items: list[tuple[Window, RuleInput]], thresholds: dict[str, float]) -> list[AnalysisOutcome]:
    """Batch analysis: one model call for all rooms in a simulation tick."""
    if not items:
        return []
    prepared = [compute_features(w) for w, _ in items]
    matrix = np.vstack([to_vector(f) for f, _ in prepared])
    anomalies = anomaly_detector.detect_many(matrix)
    classes = risk_classifier.classify_many(matrix)
    return [
        _finish(feats, summary, ri, an, cl, thresholds)
        for (feats, summary), (_, ri), an, cl in zip(prepared, items, anomalies, classes)
    ]


def _finish(feats, summary, rule_input: RuleInput, an, cl, thresholds) -> AnalysisOutcome:
    rule_input.temp_rate = feats["temp_rate"]
    rule_input.temp_delta = feats["temp_delta"]
    rules = evaluate_rules(rule_input, thresholds)

    final = combine_status(cl.probabilities, rules.status)
    score, components = risk_classifier.compute_risk_score(cl.probabilities, an.score, rules.status)
    # Keep the numeric score consistent with the final status band.
    if final == "CRITICAL" and score < 60:
        components.append({"component": "Final status floor", "points": round(60 - score, 1),
                           "detail": "Final status CRITICAL; minimum score 60"})
        score = 60.0
    elif final == "WARNING" and score < 30:
        components.append({"component": "Final status floor", "points": round(30 - score, 1),
                           "detail": "Final status WARNING; minimum score 30"})
        score = 30.0
    # A low-confidence AI signal alone does not move the room into a higher band.
    cap = {"NORMAL": 29.0, "SENSOR_FAULT": 29.0, "WARNING": 59.0}.get(final)
    if cap is not None and score > cap:
        components.append({"component": "Confidence cap", "points": round(cap - score, 1),
                           "detail": f"AI probability mass below 0.60 - score capped to the {final} band"})
        score = cap

    explanation = build_explanation(final, feats, summary, cl.predicted_class, cl.confidence, an.score,
                                    an.is_anomaly, rules.reasons, cl.contributions)
    return AnalysisOutcome(
        features={k: round(v, 4) for k, v in feats.items()},
        ai_prediction=cl.predicted_class,
        probabilities={k: round(v, 4) for k, v in cl.probabilities.items()},
        confidence=round(cl.confidence, 4),
        anomaly_score=round(an.score, 4),
        anomaly_raw=round(an.raw_score, 4),
        is_anomaly=an.is_anomaly,
        rule_status=rules.status,
        rule_reasons=rules.reasons,
        final_status=final,
        risk_score=score,
        risk_components=components,
        contributions=cl.contributions,
        factors=risk_factors(feats, an.is_anomaly, thresholds),
        explanation=explanation,
        recommended_action=RECOMMENDATIONS[final],
        window_summary={
            "temp_first": summary.temp_first, "temp_last": summary.temp_last,
            "smoke_first": summary.smoke_first, "smoke_last": summary.smoke_last,
            "span_seconds": round(summary.span_seconds, 1), "n_points": summary.n_points,
        },
    )
