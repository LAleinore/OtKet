"""Incident lifecycle, notifications and activity log."""
from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EventLog, Incident, Notification, Room, User, utcnow
from app.services.serializers import event_dict, incident_dict, notification_dict

OPEN_STATUSES = ("ACTIVE", "ACKNOWLEDGED")

CATEGORY_META = {
    # final status -> (incident severity, event_type, notification category, title template)
    "CRITICAL": ("CRITICAL", "critical_alert", "critical", "CRITICAL: possible fire condition in {room}"),
    "WARNING": ("WARNING", "warning", "warning", "Warning: abnormal conditions in {room}"),
    "SENSOR_FAULT": ("WARNING", "sensor_fault", "sensor", "Sensor fault in {room}"),
    "ANOMALY": ("INFO", "ai_anomaly", "ai", "AI anomaly detected in {room}"),
}


@dataclass
class Outbox:
    """Messages to broadcast after the DB transaction commits."""

    events: list[EventLog] = field(default_factory=list)
    notifications: list[Notification] = field(default_factory=list)
    incidents: list[Incident] = field(default_factory=list)

    def messages(self, room_names: dict[int, str]) -> list[dict]:
        out: list[dict] = []
        if self.events:
            out.append({"type": "events", "items": [event_dict(e, room_names) for e in self.events]})
        for n in self.notifications:
            out.append({"type": "notification", "item": notification_dict(n)})
        for i in self.incidents:
            out.append({"type": "incident", "item": incident_dict(i)})
        return out


def log_event(db: Session, outbox: Outbox | None, event_type: str, message: str, severity: str = "INFO",
              room_id: int | None = None, incident_id: int | None = None, is_simulated: bool = True) -> EventLog:
    e = EventLog(event_type=event_type, message=message, severity=severity, room_id=room_id,
                 incident_id=incident_id, is_simulated=is_simulated, timestamp=utcnow())
    db.add(e)
    if outbox is not None:
        outbox.events.append(e)
    return e


def notify(db: Session, outbox: Outbox | None, title: str, message: str, severity: str, category: str,
           incident_id: int | None = None) -> Notification:
    n = Notification(title=title, message=message, severity=severity, category=category,
                     incident_id=incident_id, created_at=utcnow())
    db.add(n)
    if outbox is not None:
        outbox.notifications.append(n)
    return n


def find_open_incident(db: Session, room_id: int, event_type: str) -> Incident | None:
    return db.scalar(
        select(Incident)
        .where(Incident.room_id == room_id, Incident.event_type == event_type, Incident.status.in_(OPEN_STATUSES))
        .order_by(Incident.id.desc())
    )


def _snapshot(inc: Incident, a: dict) -> None:
    # Latest *actual* readings (None when the sensor did not report) - never imputed values.
    inc.temperature = a.get("temperature")
    inc.smoke = a.get("smoke")
    inc.ai_prediction = a["ai_prediction"]
    inc.ai_confidence = a["confidence"]
    inc.anomaly_score = a["anomaly_score"]
    inc.risk_score = a["risk_score"]
    inc.rule_result = a["rule_status"]
    inc.rule_reasons = a["rule_reasons"]
    inc.explanation = a["explanation"]
    inc.recommended_action = a["recommended_action"]


def raise_incident(db: Session, outbox: Outbox, room: Room, category: str, analysis: dict,
                   building_name: str) -> Incident:
    """Create an incident for `category`, or refresh the open one with peak values."""
    severity, event_type, ncat, title_t = CATEGORY_META[category]
    existing = find_open_incident(db, room.id, event_type)
    if existing is not None:
        from app.services.rule_engine import STATUS_RANK

        rule_escalated = STATUS_RANK.get(analysis["rule_status"], 0) > STATUS_RANK.get(existing.rule_result or "NORMAL", 0)
        if rule_escalated or (analysis["risk_score"] or 0) >= (existing.risk_score or 0):
            _snapshot(existing, analysis)
            if rule_escalated:  # meaningful change -> push to clients
                outbox.incidents.append(existing)
                log_event(db, outbox, "rule_confirmation",
                          f"Safety rule engine confirmed {analysis['rule_status']} for INC-{existing.id:05d} "
                          f"({room.name}).", "CRITICAL" if analysis["rule_status"] == "CRITICAL" else "WARNING",
                          room.id, existing.id)
                if category == "CRITICAL" and analysis["rule_status"] == "CRITICAL":
                    mark_verified(db, outbox, existing, "rule_engine")
        return existing
    title = title_t.format(room=room.name)
    where = f"{building_name}, floor {room.floor.floor_number}, {room.name}"
    inc = Incident(room_id=room.id, severity=severity, event_type=event_type, title=title,
                   description=f"{title}. Location: {where}. Generated from simulated sensor data.",
                   status="ACTIVE", is_simulated=True, timestamp=utcnow())
    _snapshot(inc, analysis)
    db.add(inc)
    db.flush()
    outbox.incidents.append(inc)
    ev_sev = "CRITICAL" if category == "CRITICAL" else "WARNING" if category in ("WARNING", "SENSOR_FAULT") else "INFO"
    ev_type = {"CRITICAL": "emergency_alert", "WARNING": "warning_alert", "SENSOR_FAULT": "sensor_fault",
               "ANOMALY": "anomaly_detected"}[category]
    log_event(db, outbox, ev_type, f"{title} (INC-{inc.id:05d}).", ev_sev, room.id, inc.id)
    notify(db, outbox, title, f"{where}. {analysis['explanation'][:400]}",
           "CRITICAL" if category == "CRITICAL" else "WARNING" if category != "ANOMALY" else "INFO", ncat, inc.id)
    if category == "CRITICAL" and analysis["rule_status"] == "CRITICAL":
        mark_verified(db, outbox, inc, "rule_engine")
    elif category == "ANOMALY":
        _policy_hook("on_anomaly", db, outbox, inc)
    return inc


def _policy_hook(name: str, db: Session, outbox: Outbox, inc: Incident) -> None:
    import logging

    from app.notifications import alert_policy

    try:
        with db.begin_nested():
            getattr(alert_policy, name)(db, outbox, inc)
    except Exception:  # noqa: BLE001 - alerting problems must never break incident handling
        logging.getLogger(__name__).exception("Alert policy hook %s failed for incident %s", name, inc.id)


def mark_verified(db: Session, outbox: Outbox, inc: Incident, by: str) -> bool:
    """A verified emergency = confirmed by the independent rule engine or by an authorized operator.
    ML output alone never verifies an incident."""
    if inc.verified:
        return False
    inc.verified, inc.verified_by, inc.verified_at = True, by, utcnow()
    who = "the independent safety rule engine" if by == "rule_engine" else by
    log_event(db, outbox, "emergency_verified", f"INC-{inc.id:05d} verified as an emergency by {who}.",
              "CRITICAL", inc.room_id, inc.id, is_simulated=inc.is_simulated and by == "rule_engine")
    if outbox is not None and inc not in outbox.incidents:
        outbox.incidents.append(inc)
    db.flush()
    _policy_hook("on_verified_emergency", db, outbox, inc)
    return True


def verify(db: Session, incident_id: int, user: User) -> tuple[Incident, Outbox]:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(404, "Incident not found")
    if inc.status == "RESOLVED":
        raise HTTPException(409, "Incident is already resolved")
    if inc.verified:
        raise HTTPException(409, f"Incident already verified by {inc.verified_by}")
    ob = Outbox()
    mark_verified(db, ob, inc, user.username)
    db.commit()
    return inc, ob


def acknowledge(db: Session, incident_id: int, user: User) -> tuple[Incident, Outbox]:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(404, "Incident not found")
    if inc.status != "ACTIVE":
        raise HTTPException(409, f"Incident is already {inc.status.lower()}")
    inc.status = "ACKNOWLEDGED"
    inc.acknowledged_at = utcnow()
    inc.acknowledged_by = user.username
    ob = Outbox(incidents=[inc])
    log_event(db, ob, "acknowledged", f"INC-{inc.id:05d} acknowledged by {user.username}.", "INFO",
              inc.room_id, inc.id, is_simulated=False)
    db.commit()
    return inc, ob


def resolve(db: Session, incident_id: int, user: User, note: str = "") -> tuple[Incident, Outbox]:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(404, "Incident not found")
    if inc.status == "RESOLVED":
        raise HTTPException(409, "Incident is already resolved")
    inc.status = "RESOLVED"
    inc.resolved_at = utcnow()
    inc.resolved_by = user.username
    inc.resolution_note = note.strip()[:1000]
    if inc.acknowledged_at is None:
        inc.acknowledged_at = inc.resolved_at
        inc.acknowledged_by = user.username
    ob = Outbox(incidents=[inc])
    log_event(db, ob, "resolved", f"INC-{inc.id:05d} resolved by {user.username}."
              + (f" Note: {inc.resolution_note}" if inc.resolution_note else ""), "INFO",
              inc.room_id, inc.id, is_simulated=False)
    db.commit()
    return inc, ob
