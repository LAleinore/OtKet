"""Unit tests: safety rule engine, feature engineering, ML models and the combined pipeline."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app.core.config import get_settings
from app.ml import anomaly_detector, risk_classifier
from app.ml.feature_engineering import FEATURE_NAMES, compute_features, to_vector
from app.ml.model_loader import load_models
from app.services.analysis_service import analyze
from app.services.rule_engine import RuleInput, combine_status, evaluate_rules
from app.services.settings_service import DEFAULT_THRESHOLDS

TH = dict(DEFAULT_THRESHOLDS)


def window(temps, smokes, step=2.0):
    return [(i * step, t, s) for i, (t, s) in enumerate(zip(temps, smokes))]


NORMAL = window([22.0 + 0.05 * np.sin(i) for i in range(30)], [0.02] * 30)
FIRE = window(list(np.linspace(40, 95, 30)), list(np.linspace(0.1, 0.65, 30)))


@pytest.fixture(scope="module", autouse=True)
def models():
    return load_models()


# ------------------------------------------------------------------ rule engine
def test_rules_normal():
    assert evaluate_rules(RuleInput(temperature=22, smoke=0.02), TH).status == "NORMAL"


def test_rules_temperature_thresholds():
    assert evaluate_rules(RuleInput(temperature=50, smoke=0.02), TH).status == "WARNING"
    r = evaluate_rules(RuleInput(temperature=65, smoke=0.02), TH)
    assert r.status == "CRITICAL"
    assert any(x["code"] == "TEMP_CRITICAL" for x in r.reasons)


def test_rules_smoke_thresholds():
    assert evaluate_rules(RuleInput(temperature=22, smoke=0.25), TH).status == "WARNING"
    assert evaluate_rules(RuleInput(temperature=22, smoke=0.5), TH).status == "CRITICAL"


def test_rules_rate_of_rise():
    r = evaluate_rules(RuleInput(temperature=35, smoke=0.02, temp_rate=15, temp_delta=10), TH)
    assert r.status == "CRITICAL"
    assert any(x["code"] == "TEMP_RATE_OF_RISE" for x in r.reasons)


def test_rules_sensor_faults():
    assert evaluate_rules(RuleInput(temperature=-127, smoke=0.02), TH).status == "SENSOR_FAULT"
    assert evaluate_rules(RuleInput(temperature=22, smoke=-1.0), TH).status == "SENSOR_FAULT"
    r = evaluate_rules(RuleInput(temperature=None, smoke=0.02, temp_sensor_ok=False, temp_sensor_state="offline"), TH)
    assert r.status == "SENSOR_FAULT"


def test_rule_fault_does_not_hide_fire():
    # A broken temperature sensor must not mask a critical smoke reading.
    r = evaluate_rules(RuleInput(temperature=None, smoke=0.6, temp_sensor_ok=False), TH)
    assert r.status == "CRITICAL"


def test_ai_normal_cannot_cancel_rule_critical():
    ai_normal = {"NORMAL": 0.99, "WARNING": 0.01, "CRITICAL": 0.0, "SENSOR_FAULT": 0.0}
    assert combine_status(ai_normal, "CRITICAL") == "CRITICAL"
    assert combine_status(ai_normal, "WARNING") == "WARNING"


def test_ai_can_escalate_only_with_enough_probability_mass():
    weak = {"NORMAL": 0.55, "WARNING": 0.3, "CRITICAL": 0.1, "SENSOR_FAULT": 0.05}
    assert combine_status(weak, "NORMAL") == "NORMAL"
    strong = {"NORMAL": 0.1, "WARNING": 0.7, "CRITICAL": 0.15, "SENSOR_FAULT": 0.05}
    assert combine_status(strong, "NORMAL") == "WARNING"


# ------------------------------------------------------------------ features
def test_features_shape_and_finite():
    feats, summary = compute_features(NORMAL)
    assert list(feats) == FEATURE_NAMES
    v = to_vector(feats)
    assert v.shape == (1, len(FEATURE_NAMES)) and np.all(np.isfinite(v))
    assert summary.n_points == 30


def test_features_exclude_impossible_values():
    w = window([22.0] * 10 + [-127.0] * 5, [0.02] * 15)
    feats, _ = compute_features(w)
    assert feats["temp_max"] < 30  # -127 must not pollute statistics
    assert feats["invalid_ratio"] > 0


def test_features_handle_missing_data():
    w = window([None] * 10, [None] * 10)
    v = to_vector(compute_features(w)[0])
    assert np.all(np.isfinite(v))


# ------------------------------------------------------------------ models
def test_models_load_and_metadata_is_real():
    m = load_models()
    assert m.classifier is not None and m.anomaly is not None
    meta_path = Path(get_settings().model_dir) / "model_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    clf = meta["classifier"]
    # Metrics come from the held-out split written at training time - just check they exist and are sane.
    assert 0 < clf["accuracy"] <= 1
    assert "confusion_matrix" in clf
    assert meta["dataset"]["synthetic"] is True


def test_classifier_normal_vs_critical():
    n = risk_classifier.classify(to_vector(compute_features(NORMAL)[0]))
    c = risk_classifier.classify(to_vector(compute_features(FIRE)[0]))
    assert n.predicted_class == "NORMAL"
    assert c.predicted_class == "CRITICAL"
    assert abs(sum(c.probabilities.values()) - 1) < 1e-6


def test_anomaly_detector_flags_fire_not_normal():
    n = anomaly_detector.detect(to_vector(compute_features(NORMAL)[0]))
    c = anomaly_detector.detect(to_vector(compute_features(FIRE)[0]))
    assert 0 <= n.score <= 1 and 0 <= c.score <= 1
    assert c.score > n.score
    assert c.is_anomaly and not n.is_anomaly


# ------------------------------------------------------------------ pipeline
def test_pipeline_normal():
    o = analyze(NORMAL, RuleInput(temperature=22, smoke=0.02), TH)
    assert o.final_status == "NORMAL" and o.risk_score < 30
    assert o.explanation


def test_pipeline_fire_is_critical_with_explanation():
    o = analyze(FIRE, RuleInput(temperature=95, smoke=0.65), TH)
    assert o.final_status == "CRITICAL"
    assert o.risk_score >= 60
    assert o.rule_status == "CRITICAL"
    assert "112" in o.recommended_action or "101" in o.recommended_action


def test_pipeline_risk_band_matches_status():
    for w, ri in ((NORMAL, RuleInput(temperature=22, smoke=0.02)), (FIRE, RuleInput(temperature=95, smoke=0.65))):
        o = analyze(w, ri, TH)
        band = "CRITICAL" if o.risk_score >= 60 else "WARNING" if o.risk_score >= 30 else "NORMAL"
        if o.final_status in ("NORMAL", "SENSOR_FAULT"):
            assert band == "NORMAL"
        else:
            assert band == o.final_status
