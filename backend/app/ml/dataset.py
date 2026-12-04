"""Reproducible SYNTHETIC training data generator.

IMPORTANT: this dataset is synthetic. It is produced from parametric scenario models of
sensor behaviour and is NOT a substitute for real fire-test or certification data.

Each sample is a monitoring window (irregular sampling interval, 4–35 readings) generated
from one scenario, then featurized with exactly the same code used at inference time.
Scenario parameters intentionally overlap near class boundaries (e.g. nuisance kitchen smoke,
slow warm-ups) so that the evaluation metrics are honest rather than trivially perfect.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.ml.feature_engineering import FEATURE_NAMES, compute_features

CLASSES = ["NORMAL", "WARNING", "CRITICAL", "SENSOR_FAULT"]
DEFAULT_SEED = 42


def _timeline(rng: np.random.Generator) -> np.ndarray:
    # 25% short windows (monitoring just started / after a reset), otherwise a full minute.
    n = int(rng.integers(4, 15)) if rng.random() < 0.25 else int(rng.integers(15, 36))
    dt = rng.uniform(1.5, 4.0)
    jitter = rng.normal(0, 0.1, n).cumsum()
    t = np.arange(n) * dt + jitter
    t -= t[0]
    return t[t <= 60.0] if t[-1] > 60.0 else t


def _ramp(t: np.ndarray, start: float, rate_per_min: float, onset_frac: float, cap: float) -> np.ndarray:
    onset = t[-1] * onset_frac
    v = start + np.clip(t - onset, 0, None) / 60.0 * rate_per_min
    return np.minimum(v, cap)


def _normal(rng, t):
    base_t = rng.uniform(18, 30)
    drift = rng.uniform(-0.6, 0.6)
    temp = base_t + drift * t / 60.0 + rng.normal(0, rng.uniform(0.08, 0.45), len(t))
    base_s = rng.uniform(0.01, 0.08)
    smoke = base_s + rng.normal(0, 0.005, len(t))
    if rng.random() < 0.12:  # nuisance: brief cooking / dust event, still normal
        smoke += np.clip(rng.normal(rng.uniform(0.02, 0.06), 0.01, len(t)), 0, None)
    temp, smoke = list(temp), list(np.clip(smoke, 0, 1))
    if rng.random() < 0.15:  # occasional single dropped packet
        i = int(rng.integers(0, len(t)))
        temp[i] = None
    return temp, smoke


def _warning(rng, t):
    kind = rng.integers(0, 4)
    base_t = rng.uniform(19, 30)
    base_s = rng.uniform(0.01, 0.08)
    noise_t = rng.normal(0, 0.3, len(t))
    noise_s = rng.normal(0, 0.006, len(t))
    if kind == 0:  # gradual overheating
        temp = _ramp(t, base_t, rng.uniform(2.0, 9.0), rng.uniform(0, 0.3), rng.uniform(34, 55)) + noise_t
        smoke = base_s + noise_s
    elif kind == 1:  # elevated / slowly rising smoke
        temp = base_t + rng.uniform(0, 4) + noise_t
        smoke = _ramp(t, rng.uniform(0.08, 0.18), rng.uniform(0.05, 0.25), rng.uniform(0, 0.4),
                      rng.uniform(0.16, 0.36)) + noise_s
    elif kind == 2:  # mild suspicious combination
        temp = base_t + rng.uniform(7, 16) + _ramp(t, 0, rng.uniform(0.5, 3), 0, 6) + noise_t
        smoke = rng.uniform(0.10, 0.24) + noise_s
    else:  # stable but abnormally high temperature (overheated equipment)
        temp = rng.uniform(40, 56) + noise_t
        smoke = base_s + rng.uniform(0, 0.06) + noise_s
    return list(temp), list(np.clip(smoke, 0, 1))


def _critical(rng, t):
    kind = rng.integers(0, 4)
    base_t = rng.uniform(20, 32)
    noise_t = rng.normal(0, 0.5, len(t))
    noise_s = rng.normal(0, 0.01, len(t))
    if kind == 0:  # rapid temperature rise (up to flashover-like 80 °C/min)
        temp = _ramp(t, base_t, rng.uniform(10, 80), rng.uniform(0, 0.3), rng.uniform(55, 130)) + noise_t
        smoke = _ramp(t, rng.uniform(0.02, 0.1), rng.uniform(0.05, 0.5), 0.3, 0.5) + noise_s
    elif kind == 1:  # sudden heavy smoke
        temp = base_t + rng.uniform(0, 12) + noise_t
        smoke = _ramp(t, rng.uniform(0.03, 0.1), rng.uniform(0.8, 3.0), rng.uniform(0, 0.5),
                      rng.uniform(0.45, 1.0)) + noise_s
    elif kind == 2:  # combined developing fire
        temp = _ramp(t, base_t + rng.uniform(5, 20), rng.uniform(5, 65), 0, rng.uniform(52, 130)) + noise_t
        smoke = _ramp(t, rng.uniform(0.1, 0.25), rng.uniform(0.3, 1.5), 0, rng.uniform(0.35, 0.95)) + noise_s
    else:  # sustained very high temperature
        temp = rng.uniform(53, 140) + _ramp(t, 0, rng.uniform(0, 10), 0, 20) + noise_t
        smoke = rng.uniform(0.1, 0.8) + noise_s
    return list(np.clip(temp, -40, 150)), list(np.clip(smoke, 0, 1))


def _fault(rng, t):
    kind = rng.integers(0, 4)
    base_t = rng.uniform(18, 30)
    temp = list(base_t + rng.normal(0, 0.3, len(t)))
    smoke = list(np.clip(rng.uniform(0.01, 0.08) + rng.normal(0, 0.005, len(t)), 0, 1))
    n = len(t)
    if kind == 0:  # communication loss (temperature and/or smoke channel)
        start = int(rng.integers(0, max(1, n // 2)))
        channel = rng.integers(0, 3)
        for i in range(start, n):
            if channel in (0, 2):
                temp[i] = None
            if channel in (1, 2):
                smoke[i] = None
    elif kind == 1:  # impossible values (e.g. -127 °C error code, negative smoke)
        start = int(rng.integers(0, max(1, n - 3)))
        for i in range(start, n):
            if rng.random() < 0.85:
                temp[i] = float(rng.choice([-127.0, -85.0, 255.0, 400.0]))
            if rng.random() < 0.5:
                smoke[i] = float(rng.choice([-1.0, -0.5, 1.5, 9.99]))
    elif kind == 2:  # erratic readings (loose connector / interference)
        for i in range(n):
            if rng.random() < 0.5:
                temp[i] = float(rng.uniform(-30, 120))
            if rng.random() < 0.3:
                smoke[i] = float(rng.uniform(0, 1))
    else:  # intermittent packets: many sporadic gaps on both channels
        for i in range(n):
            if rng.random() < rng.uniform(0.45, 0.8):
                temp[i] = None
            if rng.random() < rng.uniform(0.45, 0.8):
                smoke[i] = None
    return temp, smoke


_GENERATORS = {"NORMAL": _normal, "WARNING": _warning, "CRITICAL": _critical, "SENSOR_FAULT": _fault}


def generate_dataset(samples_per_class: int = 2500, seed: int = DEFAULT_SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for label in CLASSES:
        gen = _GENERATORS[label]
        for _ in range(samples_per_class):
            t = _timeline(rng)
            temp, smoke = gen(rng, t)
            window = [(float(ti), None if v is None else float(v), None if s is None else float(s))
                      for ti, v, s in zip(t, temp, smoke)]
            feats, _ = compute_features(window)
            feats["label"] = label
            rows.append(feats)
    df = pd.DataFrame(rows, columns=FEATURE_NAMES + ["label"])
    return df.sample(frac=1.0, random_state=seed).reset_index(drop=True)
