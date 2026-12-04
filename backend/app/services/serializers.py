"""Plain-dict serializers shared by REST and WebSocket payloads."""
from __future__ import annotations

from app.models import EventLog, Incident, Notification, Room, Sensor
from app.utils.time import iso


def sensor_dict(s: Sensor) -> dict:
    return {
        "id": s.id, "code": s.code, "sensor_type": s.sensor_type, "status": s.status, "enabled": s.enabled,
        "last_value": s.last_value, "last_seen": iso(s.last_seen), "room_id": s.room_id,
        "unit": "°C" if s.sensor_type == "temperature" else "index (simulated)",
    }


def incident_dict(i: Incident, room: Room | None = None) -> dict:
    room = room or i.room
    floor = room.floor if room is not None else None
    return {
        "id": i.id, "code": f"INC-{i.id:05d}", "room_id": i.room_id,
        "room_name": room.name if room else None, "room_code": room.code if room else None,
        "floor_number": floor.floor_number if floor else None,
        "building_name": floor.building.name if floor else None,
        "building_id": floor.building_id if floor else None,
        "verified": bool(i.verified), "verified_by": i.verified_by, "verified_at": iso(i.verified_at),
        "severity": i.severity, "event_type": i.event_type, "title": i.title, "description": i.description,
        "status": i.status, "temperature": i.temperature, "smoke": i.smoke,
        "ai_prediction": i.ai_prediction, "ai_confidence": i.ai_confidence, "anomaly_score": i.anomaly_score,
        "risk_score": i.risk_score, "rule_result": i.rule_result, "rule_reasons": i.rule_reasons or [],
        "explanation": i.explanation, "recommended_action": i.recommended_action,
        "is_simulated": i.is_simulated, "timestamp": iso(i.timestamp),
        "acknowledged_at": iso(i.acknowledged_at), "acknowledged_by": i.acknowledged_by,
        "resolved_at": iso(i.resolved_at), "resolved_by": i.resolved_by, "resolution_note": i.resolution_note,
    }


def notification_dict(n: Notification) -> dict:
    return {
        "id": n.id, "incident_id": n.incident_id, "category": n.category, "title": n.title,
        "message": n.message, "severity": n.severity, "is_read": n.is_read, "created_at": iso(n.created_at),
    }


def event_dict(e: EventLog, room_names: dict[int, str] | None = None) -> dict:
    return {
        "id": e.id, "room_id": e.room_id, "room_name": (room_names or {}).get(e.room_id) if e.room_id else None,
        "incident_id": e.incident_id, "event_type": e.event_type, "severity": e.severity,
        "message": e.message, "is_simulated": e.is_simulated, "timestamp": iso(e.timestamp),
    }
