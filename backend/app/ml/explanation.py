"""Explanations built strictly from actual model inputs and outputs (no fabricated values)."""
from __future__ import annotations

from app.ml.feature_engineering import FEATURE_LABELS, WindowSummary

RECOMMENDATIONS = {
    "CRITICAL": (
        "Immediate verification required. Dispatch on-site staff to the room, follow the building's "
        "evacuation procedure if fire or smoke is confirmed, and contact emergency services (112/101) "
        "manually. FireGuard 360 does not contact emergency services automatically."
    ),
    "WARNING": (
        "Verify conditions on site: inspect equipment, ventilation and possible heat or smoke sources. "
        "Keep the room under close observation until readings return to normal."
    ),
    "SENSOR_FAULT": (
        "Room monitoring is degraded. Check sensor power, wiring and network connectivity, and arrange "
        "a manual inspection until the sensor is restored."
    ),
    "NORMAL": "No action required. Continue routine monitoring.",
}


def risk_factors(f: dict[str, float], anomaly: bool, th: dict[str, float]) -> list[dict]:
    def level(high: bool, mod: bool) -> str:
        return "HIGH" if high else "MODERATE" if mod else "LOW"

    temp_inc = level(f["temp_rate"] >= 8 or f["temp_delta"] >= 15, f["temp_rate"] >= 2 or f["temp_delta"] >= 5)
    temp_lvl = level(f["temp_current"] >= th["temp_critical"], f["temp_current"] >= th["temp_warning"])
    smoke_lvl = level(f["smoke_current"] >= th["smoke_critical"] or f["smoke_rate"] >= 0.5,
                      f["smoke_current"] >= th["smoke_warning"] * 0.6 or f["smoke_rate"] >= 0.1)
    avail = min(f["temp_availability"], f["smoke_availability"])
    if f["invalid_ratio"] > 0.2 or avail < 0.5:
        rel = "FAILED"
    elif f["invalid_ratio"] > 0 or avail < 0.9:
        rel = "DEGRADED"
    else:
        rel = "NORMAL"
    combined = (f["temp_rate"] >= 2 or f["temp_current"] >= th["temp_warning"]) and \
               (f["smoke_current"] >= th["smoke_warning"] * 0.6 or f["smoke_rate"] >= 0.1)
    return [
        {"factor": "Temperature increase", "level": temp_inc,
         "detail": f"{f['temp_delta']:+.1f} °C in window, {f['temp_rate']:+.1f} °C/min"},
        {"factor": "Temperature level", "level": temp_lvl, "detail": f"{f['temp_current']:.1f} °C"},
        {"factor": "Smoke level / increase", "level": smoke_lvl,
         "detail": f"index {f['smoke_current']:.2f}, {f['smoke_rate']:+.2f}/min"},
        {"factor": "Sensor reliability", "level": rel,
         "detail": f"availability {avail * 100:.0f}%, invalid readings {f['invalid_ratio'] * 100:.0f}%"},
        {"factor": "Combined heat + smoke pattern", "level": "DETECTED" if combined else "NOT DETECTED",
         "detail": f"heat-smoke index {f['heat_smoke_index']:.2f}"},
        {"factor": "Isolation Forest anomaly", "level": "DETECTED" if anomaly else "NOT DETECTED",
         "detail": "pattern deviates from learned normal behaviour" if anomaly else "pattern consistent with normal"},
    ]


def build_explanation(
    final_status: str,
    f: dict[str, float],
    summary: WindowSummary,
    ai_class: str,
    ai_conf: float,
    anomaly_score: float,
    is_anomaly: bool,
    rule_reasons: list[dict],
    contributions: list[dict],
) -> str:
    parts: list[str] = []
    span = max(summary.span_seconds, 0.0)
    if summary.temp_first is not None and summary.temp_last is not None:
        d = summary.temp_last - summary.temp_first
        if abs(d) >= 3:
            verb = "increased" if d > 0 else "decreased"
            parts.append(
                f"Temperature {verb} from {summary.temp_first:.1f} °C to {summary.temp_last:.1f} °C within the "
                f"last {span:.0f} seconds ({f['temp_rate']:+.1f} °C/min)."
            )
    if summary.smoke_first is not None and summary.smoke_last is not None:
        d = summary.smoke_last - summary.smoke_first
        if d >= 0.05:
            parts.append(
                f"Smoke readings also increased from {summary.smoke_first:.2f} to {summary.smoke_last:.2f} "
                "(simulated smoke index)."
            )
    if summary.n_points and (summary.temp_missing or summary.smoke_missing):
        parts.append(
            f"Missing measurements: temperature {summary.temp_missing}/{summary.n_points}, "
            f"smoke {summary.smoke_missing}/{summary.n_points} recent intervals."
        )
    if summary.invalid_count:
        parts.append(f"{summary.invalid_count} physically impossible reading(s) received in the window.")
    for r in rule_reasons:
        parts.append(f"Safety rule: {r['message']}")
    parts.append(f"Random Forest prediction: {ai_class} ({ai_conf * 100:.0f}% confidence).")
    if is_anomaly:
        parts.append(f"Isolation Forest flagged the pattern as anomalous (score {anomaly_score:.2f}).")
    if final_status != "NORMAL" and contributions:
        top = ", ".join(FEATURE_LABELS.get(c["feature"], c["feature"]).lower() for c in contributions[:3])
        parts.append(f"Most influential inputs: {top}.")
    if final_status == "NORMAL" and not rule_reasons:
        parts.insert(0, "All readings are within normal operating ranges.")
    if final_status == "CRITICAL":
        parts.append("The system recommends immediate verification.")
    elif final_status == "WARNING":
        parts.append("The system recommends on-site verification.")
    return " ".join(parts)
