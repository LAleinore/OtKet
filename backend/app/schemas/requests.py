"""Pydantic request schemas (input validation)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ScenarioStart(BaseModel):
    room_id: int = Field(gt=0)
    scenario: Literal[
        "gradual_overheat", "rapid_overheat", "smoke_gradual", "smoke_sudden",
        "combined_fire", "sensor_malfunction", "sensor_disconnect",
    ] = "combined_fire"


class DemoStart(BaseModel):
    room_id: int | None = Field(default=None, gt=0)


class StopRequest(BaseModel):
    room_id: int | None = Field(default=None, gt=0)


class ResolveRequest(BaseModel):
    note: str = Field(default="", max_length=1000)


class SensorUpdate(BaseModel):
    enabled: bool | None = None
    status: Literal["online", "offline", "maintenance"] | None = None


class ThresholdUpdate(BaseModel):
    temp_warning: float | None = Field(default=None, ge=20, le=120)
    temp_critical: float | None = Field(default=None, ge=25, le=150)
    smoke_warning: float | None = Field(default=None, ge=0.01, le=0.95)
    smoke_critical: float | None = Field(default=None, ge=0.02, le=1.0)
    temp_rate_critical: float | None = Field(default=None, ge=1, le=100)
    stale_after_seconds: float | None = Field(default=None, ge=3, le=600)


class WindowPoint(BaseModel):
    t: float = Field(description="Seconds (monotonic within the window)")
    temperature: float | None = Field(default=None, description="°C, null if missing")
    smoke: float | None = Field(default=None, description="Simulated smoke index 0..1, null if missing")


class AnalyzeRequest(BaseModel):
    """Analyze either a live room (room_id) or an explicit window of readings."""

    room_id: int | None = Field(default=None, gt=0)
    window: list[WindowPoint] | None = Field(default=None, max_length=500)
    temp_sensor_ok: bool = True
    smoke_sensor_ok: bool = True

    @field_validator("window")
    @classmethod
    def _ordered(cls, v):
        if v is not None:
            if len(v) == 0:
                raise ValueError("window must contain at least one point")
            ts = [p.t for p in v]
            if any(b < a for a, b in zip(ts, ts[1:])):
                raise ValueError("window points must be ordered by t")
            for p in v:
                for val in (p.temperature, p.smoke):
                    if val is not None and (val != val or abs(val) > 1e6):
                        raise ValueError("readings must be finite numbers")
        return v
