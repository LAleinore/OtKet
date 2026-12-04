# FireGuard 360 — Machine learning documentation

> **Important.** The models are trained and evaluated on **synthetic, scenario-generated data**.
> The metrics below describe how well the models separate *our simulated scenarios*; they are
> **not** evidence of real-world fire-detection performance and the system is not certified.
> All numbers are copied from `ml/models/model_metadata.json`, written by the training script.

## Pipeline

```
60 s window of (time, temperature °C, smoke index 0–1) per room
        │
        ▼
feature engineering (15 features)  ── shared by training and inference
        │
        ├──► Isolation Forest  → anomaly score 0–1, is_anomaly
        ├──► Random Forest     → P(NORMAL, WARNING, CRITICAL, SENSOR_FAULT), contributions
        └──► Rule engine (independent, uses latest readings + rate-of-rise)
                │
                ▼
final status = max(rule status, AI status if ≥ 60 % probability mass)
risk score 0–100, risk factors, natural-language explanation, recommended action
```

## Features (`backend/app/ml/feature_engineering.py`)

| Feature | Meaning |
|---|---|
| `temp_current`, `temp_mean`, `temp_max`, `temp_std` | temperature statistics in the window |
| `temp_delta`, `temp_rate` | change over the window and linear-regression slope (°C/min) |
| `smoke_current`, `smoke_mean`, `smoke_max` | smoke-index statistics |
| `smoke_delta`, `smoke_rate` | change and slope (index/min) |
| `heat_smoke_index` | combined heat × smoke indicator |
| `temp_availability`, `smoke_availability` | share of the window with valid readings |
| `invalid_ratio` | share of impossible readings (e.g. −127 °C, negative smoke) |

Impossible values (temperature outside −40…150 °C, smoke outside 0…1) are **excluded** from the
statistics and counted in `invalid_ratio`, so a sensor error code cannot look like a fire or hide one.
Missing values are handled explicitly; vectors are checked to be finite.

## Synthetic dataset (`backend/app/ml/dataset.py`)

* 10,000 windows, 2,500 per class, seed 42 → `ml/datasets/synthetic_sensor_dataset.csv`.
* 25 % of windows are short (4–14 points) to match the moments after a restart or reset.
* **NORMAL** — room-type baselines with noise, small drifts (HVAC, occupancy).
* **WARNING** — gradual heating 2–9 °C/min capped at 34–55 °C, or rising smoke below the critical level.
* **CRITICAL** — rapid rise (10–80 °C/min), heavy smoke, combined developing fire, sustained very high temperature.
* **SENSOR_FAULT** — communication loss, impossible values (−127 / 255 °C, negative smoke), erratic readings, intermittent gaps.

## Models (`backend/app/ml/train.py`)

**Random Forest classifier** — 200 trees, `max_depth=14`, `min_samples_leaf=2`, `class_weight="balanced"`.
Stratified 75 / 25 split (7,500 train / 2,500 test) plus 5-fold cross-validation on the training set.

**Isolation Forest anomaly detector** — `StandardScaler` + 300 trees, `contamination=0.03`, trained on
**NORMAL training windows only** (1,875). The raw score is calibrated to 0–1 between the median of normal
windows and the 95th percentile of critical windows.

## Results (held-out synthetic test split, model version 1.0.0)

### Random Forest
| Metric | Value |
|---|---|
| Accuracy | 0.9928 |
| Macro precision | 0.9929 |
| Macro recall | 0.9928 |
| Macro F1 | 0.9928 |
| 5-fold CV accuracy | 0.9896 ± 0.0024 |

| Class | Precision | Recall | F1 |
|---|---|---|---|
| NORMAL | 0.978 | 0.997 | 0.987 |
| WARNING | 0.994 | 0.979 | 0.986 |
| CRITICAL | 1.000 | 0.997 | 0.998 |
| SENSOR_FAULT | 1.000 | 0.998 | 0.999 |

Confusion matrix (rows = true, columns = predicted; order NORMAL, WARNING, CRITICAL, SENSOR_FAULT):
```
NORMAL        623    2    0    0
WARNING        13  612    0    0
CRITICAL        0    2  623    0
SENSOR_FAULT    1    0    0  624
```

Most important features: `heat_smoke_index` 0.127, `smoke_availability` 0.125, `temp_availability` 0.106,
`temp_std` 0.093, `smoke_current` 0.087, `temp_rate` 0.071.

### Isolation Forest
Evaluated as a binary detector (NORMAL vs any non-normal class) on the same test split:

| Metric | Value |
|---|---|
| Precision | 0.9946 |
| Recall | 0.6864 |
| F1 | 0.8122 |
| ROC AUC | 0.9709 |
| False-positive rate on NORMAL | 1.12 % |

Flag rate by class: CRITICAL 99.8 %, WARNING 67.8 %, SENSOR_FAULT 38.2 %. The lower recall is expected:
the detector is unsupervised and early-stage warnings are close to normal behaviour. That is why it is
used as **one signal** feeding the risk score and the explanation, not as an alarm on its own.

## Risk score
```
risk = 85 × (0.45 × P(WARNING) + P(CRITICAL)) + 15 × anomaly_score
```
then floored by the rule status (WARNING ≥ 30, CRITICAL ≥ 60) and by the final status, and capped to the
final-status band (NORMAL / SENSOR_FAULT ≤ 29, WARNING ≤ 59) so the number always matches the colour shown.
Bands: 0–29 normal, 30–59 warning, 60–100 critical. Each analysis lists the components that produced the score.

## Explanations
`backend/app/ml/explanation.py` builds the text from **actual window values** (start/end temperature,
rise rate, smoke change), the rules that fired, the classifier prediction and confidence, the anomaly
score and the top feature contributions (importance × standardized deviation from normal).
Recommended actions for CRITICAL tell the operator to call **112 / 101 manually** and state that the
system does not call emergency services.

## Retraining
```bash
cd backend
python -m app.ml.train
```
Outputs `ml/models/risk_classifier.joblib`, `anomaly_detector.joblib`, `model_metadata.json` and the
dataset CSV. Training is deterministic (seed 42) and takes well under a minute on a laptop. Restart the
backend to load new models. If the artifacts are missing at startup they are trained automatically.

## Known limitations
* Synthetic data only — real deployments need recorded sensor data and labelled incidents.
* The smoke value is a normalized **simulated smoke index**, not a calibrated ppm or obscuration reading.
* One temperature and one smoke sensor per room; no spatial reasoning between rooms.
* The Isolation Forest misses about a third of early, slow-developing abnormal windows; the rule engine
  and the classifier cover those cases.
