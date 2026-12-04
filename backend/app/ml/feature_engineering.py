"""Feature engineering shared by training and live inference.

The *same* function (`compute_features`) is used to build the synthetic training set and to
featurize live sensor windows, which guarantees train/serve consistency.

A window is a list of ``(t_seconds, temperature | None, smoke | None)`` tuples ordered by time and
covering the most recent ``WINDOW_SECONDS`` of monitoring. ``None`` means "no measurement".
Physically impossible values are excluded from statistics and counted in ``invalid_ratio``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

WINDOW_SECONDS = 60.0

# Physical validity range of the (simulated) sensors.
TEMP_MIN_VALID, TEMP_MAX_VALID = -40.0, 150.0
SMOKE_MIN_VALID, SMOKE_MAX_VALID = 0.0, 1.0

# Neutral values used when a channel has no valid data in the window (availability features
# carry the information that data is missing).
NEUTRAL_TEMP = 22.0
NEUTRAL_SMOKE = 0.03

FEATURE_NAMES: list[str] = [
    "temp_current",
    "smoke_current",
    "temp_delta",
    "smoke_delta",
    "temp_rate",
    "smoke_rate",
    "temp_mean",
    "smoke_mean",
    "temp_max",
    "temp_std",
    "smoke_max",
    "temp_availability",
    "smoke_availability",
    "invalid_ratio",
    "heat_smoke_index",
]

FEATURE_LABELS: dict[str, str] = {
    "temp_current": "Current temperature",
    "smoke_current": "Current smoke index",
    "temp_delta": "Temperature change in window",
    "smoke_delta": "Smoke change in window",
    "temp_rate": "Temperature rate of rise",
    "smoke_rate": "Smoke rate of rise",
    "temp_mean": "Temperature moving average",
    "smoke_mean": "Smoke moving average",
    "temp_max": "Recent maximum temperature",
    "temp_std": "Temperature variability",
    "smoke_max": "Recent maximum smoke",
    "temp_availability": "Temperature sensor availability",
    "smoke_availability": "Smoke sensor availability",
    "invalid_ratio": "Impossible-value ratio",
    "heat_smoke_index": "Combined heat-smoke indicator",
}

Window = Sequence[tuple[float, float | None, float | None]]


@dataclass
class WindowSummary:
    """Human-readable facts about a window, used by explanations (never fabricated)."""

    temp_first: float | None
    temp_last: float | None
    smoke_first: float | None
    smoke_last: float | None
    span_seconds: float
    n_points: int
    temp_missing: int
    smoke_missing: int
    invalid_count: int


def _valid_temp(v: float | None) -> bool:
    return v is not None and not math.isnan(v) and TEMP_MIN_VALID <= v <= TEMP_MAX_VALID


def _valid_smoke(v: float | None) -> bool:
    return v is not None and not math.isnan(v) and SMOKE_MIN_VALID <= v <= SMOKE_MAX_VALID


def _slope_per_minute(ts: np.ndarray, vs: np.ndarray) -> float:
    if len(ts) < 2 or float(ts[-1] - ts[0]) < 1e-6:
        return 0.0
    t = ts - ts.mean()
    denom = float((t * t).sum())
    if denom < 1e-9:
        return 0.0
    return float((t * (vs - vs.mean())).sum() / denom) * 60.0


def _channel(ts: np.ndarray, raw: list[float | None], valid_fn, neutral: float):
    mask = np.array([valid_fn(v) for v in raw], dtype=bool)
    invalid = sum(1 for v in raw if v is not None and not (isinstance(v, float) and math.isnan(v)) and not valid_fn(v))
    if mask.sum() == 0:
        return dict(current=neutral, delta=0.0, rate=0.0, mean=neutral, max=neutral, std=0.0,
                    availability=0.0, first=None, last=None, invalid=invalid)
    vals = np.array([v for v, m in zip(raw, mask) if m], dtype=float)
    vts = ts[mask]
    return dict(
        current=float(vals[-1]),
        delta=float(vals[-1] - vals[0]),
        rate=_slope_per_minute(vts, vals),
        mean=float(vals.mean()),
        max=float(vals.max()),
        std=float(vals.std()),
        availability=float(mask.mean()),
        first=float(vals[0]),
        last=float(vals[-1]),
        invalid=invalid,
    )


def compute_features(window: Window) -> tuple[dict[str, float], WindowSummary]:
    """Return a feature dict (keys = FEATURE_NAMES) plus a factual summary of the window."""
    if not window:
        feats = {
            "temp_current": NEUTRAL_TEMP, "smoke_current": NEUTRAL_SMOKE, "temp_delta": 0.0,
            "smoke_delta": 0.0, "temp_rate": 0.0, "smoke_rate": 0.0, "temp_mean": NEUTRAL_TEMP,
            "smoke_mean": NEUTRAL_SMOKE, "temp_max": NEUTRAL_TEMP, "temp_std": 0.0,
            "smoke_max": NEUTRAL_SMOKE, "temp_availability": 0.0, "smoke_availability": 0.0,
            "invalid_ratio": 0.0, "heat_smoke_index": 0.0,
        }
        return feats, WindowSummary(None, None, None, None, 0.0, 0, 0, 0, 0)

    ts = np.array([float(p[0]) for p in window], dtype=float)
    temps = [p[1] for p in window]
    smokes = [p[2] for p in window]
    t = _channel(ts, temps, _valid_temp, NEUTRAL_TEMP)
    s = _channel(ts, smokes, _valid_smoke, NEUTRAL_SMOKE)
    n = len(window)
    invalid_ratio = (t["invalid"] + s["invalid"]) / (2 * n)

    heat = min(max((t["current"] - 30.0) / 30.0, 0.0), 3.0)
    smoke_n = min(max(s["current"] / 0.4, 0.0), 2.5)
    heat_smoke_index = heat * smoke_n + 0.5 * (heat + smoke_n)

    feats = {
        "temp_current": t["current"],
        "smoke_current": s["current"],
        "temp_delta": t["delta"],
        "smoke_delta": s["delta"],
        "temp_rate": t["rate"],
        "smoke_rate": s["rate"],
        "temp_mean": t["mean"],
        "smoke_mean": s["mean"],
        "temp_max": t["max"],
        "temp_std": t["std"],
        "smoke_max": s["max"],
        "temp_availability": t["availability"],
        "smoke_availability": s["availability"],
        "invalid_ratio": float(invalid_ratio),
        "heat_smoke_index": float(heat_smoke_index),
    }
    summary = WindowSummary(
        temp_first=t["first"], temp_last=t["last"], smoke_first=s["first"], smoke_last=s["last"],
        span_seconds=float(ts[-1] - ts[0]), n_points=n,
        temp_missing=sum(1 for v in temps if v is None), smoke_missing=sum(1 for v in smokes if v is None),
        invalid_count=t["invalid"] + s["invalid"],
    )
    return feats, summary


def to_vector(features: dict[str, float]) -> np.ndarray:
    """Validate and order a feature dict into a model input row."""
    missing = [k for k in FEATURE_NAMES if k not in features]
    if missing:
        raise ValueError(f"Missing features: {missing}")
    row = []
    for k in FEATURE_NAMES:
        v = features[k]
        if v is None or not isinstance(v, (int, float)) or math.isnan(float(v)) or math.isinf(float(v)):
            raise ValueError(f"Feature '{k}' must be a finite number")
        row.append(float(v))
    return np.array(row, dtype=float).reshape(1, -1)


def features_matrix(rows: Iterable[dict[str, float]]) -> np.ndarray:
    return np.array([[float(r[k]) for k in FEATURE_NAMES] for r in rows], dtype=float)
