"""Independent, deterministic safety rule engine.

Runs alongside the ML models. Its result can only *raise* the final status; an AI prediction
of NORMAL can never cancel a rule-based CRITICAL alarm (see `combine_status`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.ml.feature_engineering import SMOKE_MAX_VALID, SMOKE_MIN_VALID, TEMP_MAX_VALID, TEMP_MIN_VALID

STATUS_RANK = {"NORMAL": 0, "SENSOR_FAULT": 1, "WARNING": 2, "CRITICAL": 3}


@dataclass
class RuleInput:
    temperature: float | None          # latest raw reading (may be invalid)
    smoke: float | None
    temp_rate: float = 0.0             # °C/min over the monitoring window
    temp_delta: float = 0.0
    temp_sensor_ok: bool = True        # enabled, online and reporting recently
    smoke_sensor_ok: bool = True
    temp_sensor_state: str = "online"
    smoke_sensor_state: str = "online"


@dataclass
class RuleResult:
    status: str = "NORMAL"
    reasons: list[dict] = field(default_factory=list)

    def add(self, severity: str, code: str, message: str) -> None:
        self.reasons.append({"severity": severity, "code": code, "message": message})
        if STATUS_RANK[severity] > STATUS_RANK[self.status]:
            self.status = severity


def evaluate_rules(inp: RuleInput, th: dict[str, float]) -> RuleResult:
    r = RuleResult()
    t, s = inp.temperature, inp.smoke

    # --- sensor availability ---
    if not inp.temp_sensor_ok:
        r.add("SENSOR_FAULT", "TEMP_SENSOR_UNAVAILABLE",
              f"Temperature sensor unavailable ({inp.temp_sensor_state}); room is not fully monitored.")
    if not inp.smoke_sensor_ok:
        r.add("SENSOR_FAULT", "SMOKE_SENSOR_UNAVAILABLE",
              f"Smoke sensor unavailable ({inp.smoke_sensor_state}); room is not fully monitored.")

    # --- temperature ---
    if inp.temp_sensor_ok and t is not None:
        if t > TEMP_MAX_VALID:
            r.add("CRITICAL", "TEMP_ABOVE_RANGE",
                  f"Temperature reading {t:.1f} °C is above the sensor range - possible fire or sensor damage.")
        elif t < TEMP_MIN_VALID:
            r.add("SENSOR_FAULT", "TEMP_IMPOSSIBLE", f"Impossible temperature reading {t:.1f} °C.")
        elif t >= th["temp_critical"]:
            r.add("CRITICAL", "TEMP_CRITICAL",
                  f"Temperature {t:.1f} °C reached the critical threshold ({th['temp_critical']:.0f} °C).")
        elif t >= th["temp_warning"]:
            r.add("WARNING", "TEMP_WARNING",
                  f"Temperature {t:.1f} °C exceeded the warning threshold ({th['temp_warning']:.0f} °C).")
        if (TEMP_MIN_VALID <= t <= TEMP_MAX_VALID and inp.temp_rate >= th["temp_rate_critical"]
                and inp.temp_delta >= 8.0):
            r.add("CRITICAL", "TEMP_RATE_OF_RISE",
                  f"Rate-of-rise {inp.temp_rate:.1f} °C/min exceeds {th['temp_rate_critical']:.0f} °C/min.")

    # --- smoke (simulated normalized index) ---
    if inp.smoke_sensor_ok and s is not None:
        if s < SMOKE_MIN_VALID or s > SMOKE_MAX_VALID:
            r.add("SENSOR_FAULT", "SMOKE_IMPOSSIBLE", f"Impossible smoke index {s:.2f} (valid range 0-1).")
        elif s >= th["smoke_critical"]:
            r.add("CRITICAL", "SMOKE_CRITICAL",
                  f"Smoke index {s:.2f} reached the critical threshold ({th['smoke_critical']:.2f}).")
        elif s >= th["smoke_warning"]:
            r.add("WARNING", "SMOKE_WARNING",
                  f"Smoke index {s:.2f} exceeded the warning threshold ({th['smoke_warning']:.2f}).")
    return r


AI_ESCALATION_THRESHOLD = 0.6


def ai_implied_status(probs: dict[str, float]) -> str:
    """Status the AI alone supports, requiring >= 60% probability mass."""
    pc, pw, pf = probs.get("CRITICAL", 0.0), probs.get("WARNING", 0.0), probs.get("SENSOR_FAULT", 0.0)
    if pc >= AI_ESCALATION_THRESHOLD:
        return "CRITICAL"
    if pc + pw >= AI_ESCALATION_THRESHOLD:
        return "WARNING"
    if pf >= AI_ESCALATION_THRESHOLD:
        return "SENSOR_FAULT"
    return "NORMAL"


def combine_status(probs: dict[str, float], rule_status: str) -> str:
    """Final status = the more severe of (safety-rule result, AI-implied status).

    * Rules are authoritative for alarms: the AI can never lower a rule status, so an AI
      prediction of NORMAL can never cancel a rule-based CRITICAL alarm.
    * The AI may escalate (early warning) when its probability mass is >= 60%.
    """
    ai = ai_implied_status(probs)
    return ai if STATUS_RANK[ai] > STATUS_RANK[rule_status] else rule_status
