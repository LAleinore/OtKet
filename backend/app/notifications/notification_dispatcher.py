"""Emergency notification dispatch: preview -> EmergencyNotification + per-recipient deliveries (queued).

Deliveries are sent by the delivery worker (delivery_tracking). Every dispatch is deduplicated per incident and
message type, every recipient is rate-limited, and everything is recorded in the audit log / event timeline.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (Building, EmergencyNotification, Floor, Incident, Notification, NotificationDelivery,
                        Recipient, Room, utcnow)
from app.notifications import message_templates as tpl
from app.notifications.alert_policy import get_policy
from app.notifications.email_provider import email_live
from app.notifications.recipient_selector import select_recipients
from app.notifications.sms_provider import provider_status
from app.services import incident_service as isvc

ALL_CHANNELS = ("sms", "push", "email", "in_app")
NO_INCIDENT_DEDUP_MINUTES = 10


class DuplicateNotification(Exception):
    def __init__(self, existing: EmergencyNotification) -> None:
        super().__init__(f"Already sent as notification #{existing.id}")
        self.existing = existing


class NotificationRefused(Exception):
    pass


def _ctx(db: Session, b: Building, inc: Incident | None, confirmed_by: str | None = None) -> dict:
    from app.evacuation.service import evacuation_plan

    ctx = {"building": b.name, "floor": "-", "room": "-", "incident": "-", "confirmed_by": confirmed_by or "-"}
    if inc is not None:
        room = inc.room
        ctx.update(floor=room.floor.floor_number, room=room.name, incident=f"INC-{inc.id:05d}")
    exits = []
    try:
        plan = evacuation_plan(db, b.id)
        blocked_nodes = {e["a"] for e in plan["edges"] if e["status"] == "BLOCKED"} | \
                        {e["b"] for e in plan["edges"] if e["status"] == "BLOCKED"}
        exits = [x["label"] for x in plan["exits"] if x["id"] not in blocked_nodes and x["floor_number"] == 1] or \
                [x["label"] for x in plan["exits"] if x["id"] not in blocked_nodes]
    except Exception:  # noqa: BLE001 - message must still go out without routing data
        exits = []
    ctx["exit"] = ", ".join(dict.fromkeys(exits[:2])) if exits else "nearest safe exit"
    return ctx


def _channels_simulated() -> dict[str, bool]:
    return {"sms": not provider_status()["live"], "email": not email_live(), "push": True, "in_app": False}


def _dedup_key(building_id: int, incident_id: int | None, message_type: str, level: str) -> str:
    return f"{building_id}:{incident_id or '-'}:{message_type}:{level}"


def find_duplicate(db: Session, key: str, incident_id: int | None) -> EmergencyNotification | None:
    q = select(EmergencyNotification).where(EmergencyNotification.dedup_key == key,
                                            EmergencyNotification.status != "FAILED")
    if incident_id is None:
        q = q.where(EmergencyNotification.created_at >= utcnow() - timedelta(minutes=NO_INCIDENT_DEDUP_MINUTES))
    return db.scalar(q.order_by(EmergencyNotification.id.desc()))


def _previous_recipients(db: Session, incident_id: int) -> set[int]:
    return set(db.scalars(select(NotificationDelivery.recipient_id).join(EmergencyNotification).where(
        EmergencyNotification.incident_id == incident_id,
        EmergencyNotification.message_type.notin_(("all_clear", "cancellation")),
        NotificationDelivery.delivery_status.in_(("SENT", "DELIVERED")))))


def _check(db: Session, b: Building, message_type: str, inc: Incident | None) -> None:
    if message_type not in tpl.TEMPLATES:
        raise NotificationRefused(f"Unknown message type '{message_type}'")
    if message_type == "all_clear":
        if inc is None:
            raise NotificationRefused("All Clear must reference the incident that ended.")
        if inc.status != "RESOLVED":
            raise NotificationRefused("All Clear can only be sent after an authorized person has resolved the "
                                      "incident (confirmed the emergency is over).")
    if message_type == "staff_alert" and (inc is None or not inc.verified):
        raise NotificationRefused("Staff alerts are only sent for verified emergencies.")
    if inc is not None and inc.room.floor.building_id != b.id:
        raise NotificationRefused("The incident belongs to another building.")


def preview(db: Session, building_id: int, message_type: str, incident_id: int | None = None,
            floors: list[int] | None = None, groups: list[str] | None = None, channels: list[str] | None = None,
            language: str = "auto", confirmed_by: str | None = None) -> dict:
    b = db.get(Building, building_id)
    if b is None:
        raise LookupError("Building not found")
    inc = db.get(Incident, incident_id) if incident_id else None
    if incident_id and inc is None:
        raise LookupError("Incident not found")
    _check(db, b, message_type, inc)
    channels = [c for c in (channels or ["sms", "push", "in_app"]) if c in ALL_CHANNELS]
    only = _previous_recipients(db, inc.id) if (message_type == "all_clear" and inc) else None
    sel = select_recipients(db, b.id, message_type, channels, floors, groups, only_ids=only)
    ctx = _ctx(db, b, inc, confirmed_by)
    sim = _channels_simulated()
    langs = ["kk", "ru", "en"] if language == "auto" else [language]
    previews = {lg: tpl.render(message_type, lg, ctx, simulated=sim["sms"]) for lg in langs}
    near = any(t.message_type == "near_warning" for t in sel.targets)
    key = _dedup_key(b.id, incident_id, message_type, tpl.LEVEL_OF[message_type])
    dup = find_duplicate(db, key, incident_id)
    floor_numbers = dict(db.execute(select(Floor.id, Floor.floor_number).where(Floor.building_id == b.id)).all())
    return {
        "building": {"id": b.id, "name": b.name},
        "incident": {"id": inc.id, "code": f"INC-{inc.id:05d}", "title": inc.title, "status": inc.status,
                     "verified": inc.verified, "room": inc.room.name,
                     "floor_number": inc.room.floor.floor_number} if inc else None,
        "message_type": message_type, "level": tpl.LEVEL_OF[message_type],
        "floors": floors or sorted(floor_numbers.values()), "groups": groups or "all",
        "channels": channels, "language": language,
        "estimated_recipients": len(sel.targets), "by_channel": sel.by_channel(), "by_location": sel.by_class(),
        "excluded": sel.excluded,
        "sms_preview": {lg: {"text": p["sms"], "segments": p["sms_segments"]} for lg, p in previews.items()},
        "push_preview": {lg: {"title": p["push_title"], "body": p["push_body"]} for lg, p in previews.items()},
        "near_warning_preview": {lg: tpl.render("near_warning", lg, ctx, sim["sms"])["sms"] for lg in langs} if near else None,
        "simulation": {"channels": sim, "any_simulated": any(sim[c] for c in channels) or
                       any(t.recipient.is_simulated for t in sel.targets),
                       "simulated_recipients": sum(1 for t in sel.targets if t.recipient.is_simulated),
                       "sms_provider": provider_status()},
        "duplicate_of": dup.id if dup else None,
        "recipients_sample": [{"id": t.recipient.id, "name": t.recipient.full_name, "group": t.recipient.group,
                               "floor_number": floor_numbers.get(t.recipient.floor_id), "channels": t.channels,
                               "location": t.geo_class, "message_type": t.message_type,
                               "simulated": t.recipient.is_simulated} for t in sel.targets[:60]],
    }


def _rate_limited(db: Session, recipient_id: int, pol: dict) -> bool:
    since = utcnow() - timedelta(minutes=pol["rate_limit_window_minutes"])
    n = db.scalar(select(func.count(func.distinct(NotificationDelivery.emergency_notification_id))).where(
        NotificationDelivery.recipient_id == recipient_id, NotificationDelivery.created_at >= since,
        NotificationDelivery.delivery_status != "SKIPPED"))
    return (n or 0) >= pol["rate_limit_per_recipient"]


def _already_notified(db: Session, recipient_id: int, incident_id: int | None, message_type: str) -> bool:
    if incident_id is None:
        return False
    return bool(db.scalar(select(NotificationDelivery.id).join(EmergencyNotification).where(
        NotificationDelivery.recipient_id == recipient_id, EmergencyNotification.incident_id == incident_id,
        EmergencyNotification.message_type == message_type,
        NotificationDelivery.delivery_status.in_(("QUEUED", "SENT", "DELIVERED"))).limit(1)))


def dispatch(db: Session, outbox: isvc.Outbox | None, *, building_id: int, message_type: str,
             incident_id: int | None = None, floors: list[int] | None = None, groups: list[str] | None = None,
             channels: list[str] | None = None, language: str = "auto", mode: str = "MANUAL",
             created_by: str = "system", confirmed_by: str | None = None) -> EmergencyNotification:
    b = db.get(Building, building_id)
    if b is None:
        raise LookupError("Building not found")
    inc = db.get(Incident, incident_id) if incident_id else None
    if incident_id and inc is None:
        raise LookupError("Incident not found")
    _check(db, b, message_type, inc)
    level = tpl.LEVEL_OF[message_type]
    key = _dedup_key(b.id, incident_id, message_type, level)
    dup = find_duplicate(db, key, incident_id)
    if dup is not None:
        raise DuplicateNotification(dup)
    channels = [c for c in (channels or ["sms", "push", "in_app"]) if c in ALL_CHANNELS]
    pol = get_policy(db, b.id)
    only = _previous_recipients(db, inc.id) if (message_type == "all_clear" and inc) else None
    sel = select_recipients(db, b.id, message_type, channels, floors, groups, only_ids=only)
    sim = _channels_simulated()
    ctx = _ctx(db, b, inc, confirmed_by)
    now = utcnow()
    en = EmergencyNotification(
        building_id=b.id, incident_id=incident_id, created_by=created_by, notification_mode=mode, level=level,
        message_type=message_type, target_zones={"floors": floors or [], "groups": groups or [],
                                                 "excluded": sel.excluded},
        channels=channels, language=language, status="DISPATCHING", recipient_count=len(sel.targets),
        is_simulated=any(sim[c] for c in channels) or all(t.recipient.is_simulated for t in sel.targets),
        dedup_key=key, created_at=now)
    db.add(en)
    db.flush()
    user_ids = []
    for t in sel.targets:
        r = t.recipient
        lang = r.language if language == "auto" else language
        msg = tpl.render(t.message_type, lang, ctx, simulated=sim["sms"] or r.is_simulated)
        skip = None
        if _already_notified(db, r.id, incident_id, message_type):
            skip = "Already notified for this incident"
        elif _rate_limited(db, r.id, pol):
            skip = "Rate limit reached for this recipient"
        for ch in t.channels:
            body = msg["sms"] if ch in ("sms", "push", "in_app") else msg["email_body"]
            d = NotificationDelivery(emergency_notification_id=en.id, recipient_id=r.id, channel=ch, language=lang,
                                     body=body, delivery_status="SKIPPED" if skip else "QUEUED", error=skip or "",
                                     is_simulated=sim[ch] or r.is_simulated, created_at=now)
            if ch == "in_app" and not skip:
                d.delivery_status, d.provider, d.sent_at, d.delivered_at = "DELIVERED", "in-app", now, now
                d.is_simulated = False
                user_ids.append((r.user_id, msg))
            db.add(d)
    # in-app: personal notification for linked users + one app-wide banner for evacuation-level alerts
    sev = "CRITICAL" if level in ("EVACUATION_COMMAND", "VERIFIED_EMERGENCY") else \
        "INFO" if level == "ALL_CLEAR" else "WARNING"
    for uid, msg in user_ids:
        db.add(Notification(user_id=uid, incident_id=incident_id, category="emergency", title=msg["push_title"],
                            message=msg["push_body"], severity=sev, created_at=now))
    if level in ("EVACUATION_COMMAND", "ALL_CLEAR"):
        banner = tpl.render(message_type, "en", ctx, simulated=en.is_simulated)
        isvc.notify(db, outbox, banner["push_title"], banner["push_body"], sev, "emergency", incident_id)
    label = "[SIMULATED] " if en.is_simulated else ""
    isvc.log_event(db, outbox, "emergency_notification",
                   f"{label}{mode.title()} {level.replace('_', ' ').lower()} '{message_type}' queued for "
                   f"{len(sel.targets)} recipient(s) via {', '.join(channels)} by {created_by} (#{en.id}).",
                   "CRITICAL" if sev == "CRITICAL" else "INFO", inc.room_id if inc else None, incident_id,
                   is_simulated=en.is_simulated)
    from app.services.audit_service import audit

    audit(db, created_by, "emergency_notification.dispatch", "emergency_notification", en.id,
          {"mode": mode, "level": level, "message_type": message_type, "incident_id": incident_id,
           "floors": floors or [], "groups": groups or [], "channels": channels,
           "recipients": len(sel.targets), "simulated": en.is_simulated})
    if not sel.targets:
        en.status, en.completed_at = "COMPLETED", now
    db.flush()
    return en


def notification_dict(db: Session, en: EmergencyNotification, with_stats: bool = True) -> dict:
    d = {"id": en.id, "building_id": en.building_id, "incident_id": en.incident_id,
         "incident_code": f"INC-{en.incident_id:05d}" if en.incident_id else None,
         "created_by": en.created_by, "mode": en.notification_mode, "level": en.level,
         "message_type": en.message_type, "target_zones": en.target_zones, "channels": en.channels,
         "language": en.language, "status": en.status, "recipient_count": en.recipient_count,
         "is_simulated": en.is_simulated, "created_at": en.created_at.isoformat() if en.created_at else None,
         "completed_at": en.completed_at.isoformat() if en.completed_at else None}
    if with_stats:
        from app.notifications.delivery_tracking import stats

        d["stats"] = stats(db, en.id)
    return d


def recipients_for_user(db: Session, user_id: int) -> Recipient | None:
    return db.scalar(select(Recipient).where(Recipient.user_id == user_id))


def room_of(db: Session, room_id: int) -> Room | None:
    return db.get(Room, room_id)
