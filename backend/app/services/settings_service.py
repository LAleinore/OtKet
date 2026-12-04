"""Runtime-configurable safety thresholds stored in the database."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import SystemSetting, utcnow

THRESHOLDS_KEY = "safety_thresholds"

# Smoke is a *simulated, normalized smoke index* in [0, 1] (not certified ppm / obscuration).
DEFAULT_THRESHOLDS: dict[str, float] = {
    "temp_warning": 45.0,          # °C
    "temp_critical": 60.0,         # °C
    "smoke_warning": 0.20,         # index
    "smoke_critical": 0.45,        # index
    "temp_rate_critical": 10.0,    # °C per minute (rate-of-rise rule)
    "stale_after_seconds": 15.0,   # no data for longer than this => sensor fault
}

_cache: dict[str, float] | None = None


def get_thresholds(db: Session | None = None) -> dict[str, float]:
    global _cache
    if _cache is not None:
        return dict(_cache)
    values = dict(DEFAULT_THRESHOLDS)
    if db is not None:
        row = db.get(SystemSetting, THRESHOLDS_KEY)
        if row is not None:
            values.update({k: float(v) for k, v in row.value.items() if k in DEFAULT_THRESHOLDS})
        _cache = values
    return dict(values)


def update_thresholds(db: Session, updates: dict[str, float]) -> dict[str, float]:
    global _cache
    current = get_thresholds(db)
    current.update({k: float(v) for k, v in updates.items() if k in DEFAULT_THRESHOLDS})
    if current["temp_warning"] >= current["temp_critical"]:
        raise ValueError("temp_warning must be lower than temp_critical")
    if current["smoke_warning"] >= current["smoke_critical"]:
        raise ValueError("smoke_warning must be lower than smoke_critical")
    row = db.get(SystemSetting, THRESHOLDS_KEY)
    if row is None:
        db.add(SystemSetting(key=THRESHOLDS_KEY, value=current))
    else:
        row.value = current
        row.updated_at = utcnow()
    db.commit()
    _cache = current
    return dict(current)


def clear_cache() -> None:
    global _cache
    _cache = None
