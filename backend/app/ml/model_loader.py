"""Loads trained model artifacts (training them first if they do not exist yet)."""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

import joblib

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class LoadedModels:
    classifier: object
    anomaly: object
    metadata: dict
    model_dir: Path


_lock = threading.Lock()
_models: LoadedModels | None = None


def _paths(model_dir: Path):
    return (model_dir / "risk_classifier.joblib", model_dir / "anomaly_detector.joblib",
            model_dir / "model_metadata.json")


def load_models(force_reload: bool = False, auto_train: bool = True) -> LoadedModels:
    global _models
    with _lock:
        if _models is not None and not force_reload:
            return _models
        mdir = Path(get_settings().model_dir)
        clf_p, an_p, meta_p = _paths(mdir)
        if not (clf_p.exists() and an_p.exists() and meta_p.exists()):
            if not auto_train:
                raise FileNotFoundError(f"Model artifacts not found in {mdir}")
            log.warning("Model artifacts missing in %s - training now (synthetic dataset)", mdir)
            from app.ml.train import train

            train()
        clf = joblib.load(clf_p)
        # Live inference scores small batches; thread fan-out costs more than it saves.
        if hasattr(clf, "n_jobs"):
            clf.n_jobs = 1
        _models = LoadedModels(
            classifier=clf,
            anomaly=joblib.load(an_p),
            metadata=json.loads(meta_p.read_text(encoding="utf-8")),
            model_dir=mdir,
        )
        log.info("Loaded ML models v%s", _models.metadata.get("model_version"))
        return _models


def models_available() -> bool:
    return _models is not None
