"""Baseline operating conditions per room type (simulated)."""
from __future__ import annotations

# (temperature °C, smoke index)
BASELINES: dict[str, tuple[float, float]] = {
    "office": (22.0, 0.03),
    "workspace": (22.5, 0.03),
    "reception": (21.5, 0.03),
    "meeting": (22.0, 0.03),
    "archive": (20.0, 0.04),
    "storage": (20.5, 0.04),
    "server": (24.0, 0.02),
    "electrical": (26.0, 0.03),
    "technical": (25.0, 0.03),
    "mechanical": (27.0, 0.05),
    "kitchen": (25.5, 0.06),
}


def baseline_for(room_type: str) -> tuple[float, float]:
    return BASELINES.get(room_type, (22.0, 0.03))
