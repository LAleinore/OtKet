"""Emergency communication, recipients, geofences, personal safety page and Emergency Center status."""
from __future__ import annotations

import hmac
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import ROLE_LEVEL, get_current_user, read_access, require_role
from app.database.session import get_db
from app.models import (Building, EmergencyNotification, EventLog, Floor, Geofence, Incident, LocationPermission,
                        NotificationDelivery, Recipient, Room, User, utcnow)
from app.notifications import alert_policy
from app.notifications import geolocation as geo
from app.notifications import message_templates as tpl
from app.notifications import notification_dispatcher as nd
from app.notifications import recipient_service as rs
from app.notifications.delivery_tracking import handle_receipt
from app.notifications.email_provider import email_live
from app.notifications.push_provider import push_status
from app.notifications.sms_provider import provider_status
from app.services import incident_service as isvc
from app.services.audit_service import audit
from app.services.realtime import hub
from app.services.serializers import event_dict, incident_dict
from app.simulation.engine import engine
from app.utils.time import iso

router = APIRouter(prefix="/api")
GroupName = Literal["EMPLOYEE", "ADMINISTRATION", "SECURITY", "VISITOR", "COORDINATOR"]
Channel = Literal["sms", "push", "email", "in_app"]


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _building(db: Session, building_id: int) -> Building:
    b = db.get(Building, building_id)
    if b is None:
        raise HTTPException(404, "Building not found")
    return b


def _floor_numbers(db: Session, building_id: int) -> dict[int, int]:
    return dict(db.execute(select(Floor.id, Floor.floor_number).where(Floor.building_id == building_id)).all())


def _publish(ob: isvc.Outbox) -> None:
    for m in ob.messages({}):
        hub.publish(m)


# ------------------------------------------------------------------ recipients
class RecipientIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=128)
    phone: str | None = None
    email: str | None = None
    floor_number: int | None = None
    zone: str = ""
    group: GroupName = "EMPLOYEE"
    role_title: str = ""
    language: Literal["kk", "ru", "en"] = "ru"
    channels: list[Channel] = Field(default_factory=lambda: ["sms"])
    consent_status: Literal["GRANTED", "PENDING", "WITHDRAWN"] = "PENDING"
    is_simulated: bool = False


class RecipientPatch(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=128)
    phone: str | None = None
    email: str | None = None
    floor_number: int | None = None
    zone: str | None = None
    group: GroupName | None = None
    role_title: str | None = None
    language: Literal["kk", "ru", "en"] | None = None
    channels: list[Channel] | None = None
    consent_status: Literal["GRANTED", "PENDING", "WITHDRAWN"] | None = None
    registration_status: Literal["REGISTERED", "INVITED", "INACTIVE"] | None = None


@router.get("/buildings/{building_id}/recipients", tags=["recipients"])
def list_recipients(building_id: int, group: str | None = None, db: Session = Depends(get_db),
                    user: User = Depends(require_role("OPERATOR"))):
    """Operators see masked contact data; administrators see full contact data (data minimisation)."""
    _building(db, building_id)
    full = ROLE_LEVEL[user.role] >= ROLE_LEVEL["ADMIN"]
    q = select(Recipient).where(Recipient.building_id == building_id).order_by(Recipient.id)
    if group:
        q = q.where(Recipient.group == group)
    fl = _floor_numbers(db, building_id)
    perms = {p.recipient_id: p for p in db.scalars(select(LocationPermission).join(Recipient)
                                                   .where(Recipient.building_id == building_id))}
    out = []
    for r in db.scalars(q):
        p = perms.get(r.id)
        loc = {"permission": p.permission_status if p else "UNKNOWN",
               "classification": geo.current_class(db, p, building_id),
               "updated_at": iso(p.location_at) if p and p.location_at else None,
               "source": p.source if p else None}
        if full and p and p.distance_m is not None and loc["classification"] != geo.UNKNOWN:
            loc["distance_m"], loc["accuracy_m"] = p.distance_m, p.accuracy_m
        out.append(rs.recipient_dict(r, fl, full=full, location=loc))
    counts = {"total": len(out), "consent_granted": sum(1 for r in out if r["consent_status"] == "GRANTED"),
              "simulated": sum(1 for r in out if r["is_simulated"])}
    return {"items": out, "counts": counts, "contact_data": "full" if full else "masked"}


@router.post("/buildings/{building_id}/recipients", tags=["recipients"], status_code=201)
def create_recipient(building_id: int, body: RecipientIn, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(require_role("ADMIN"))):
    _building(db, building_id)
    r = Recipient(building_id=building_id, full_name="", is_simulated=body.is_simulated, channels=["sms"])
    try:
        rs.apply_fields(db, r, body.model_dump(), building_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if r.phone and db.scalar(select(Recipient.id).where(Recipient.building_id == building_id,
                                                        Recipient.phone == r.phone)):
        raise HTTPException(409, "A recipient with this phone number already exists")
    db.add(r)
    db.flush()
    db.add(LocationPermission(recipient_id=r.id, permission_status="UNKNOWN"))
    audit(db, user, "recipient.create", "recipient", r.id, {"group": r.group, "simulated": r.is_simulated},
          _ip(request))
    db.commit()
    return rs.recipient_dict(r, _floor_numbers(db, building_id), full=True)


@router.patch("/recipients/{recipient_id}", tags=["recipients"])
def patch_recipient(recipient_id: int, body: RecipientPatch, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_role("ADMIN"))):
    r = db.get(Recipient, recipient_id)
    if r is None:
        raise HTTPException(404, "Recipient not found")
    data = body.model_dump(exclude_unset=True)
    try:
        rs.apply_fields(db, r, data, r.building_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(db, user, "recipient.update", "recipient", r.id, {k: ("***" if k in ("phone", "email") else v)
                                                             for k, v in data.items()}, _ip(request))
    db.commit()
    return rs.recipient_dict(r, _floor_numbers(db, r.building_id), full=True)


@router.delete("/recipients/{recipient_id}", tags=["recipients"])
def delete_recipient(recipient_id: int, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(require_role("ADMIN"))):
    """Erases the recipient's personal data. Delivery records keep only the (now unlinked) message status."""
    r = db.get(Recipient, recipient_id)
    if r is None:
        raise HTTPException(404, "Recipient not found")
    audit(db, user, "recipient.delete", "recipient", r.id, {"group": r.group}, _ip(request))
    db.delete(r)
    db.commit()
    return {"deleted": recipient_id}


class CsvImport(BaseModel):
    csv: str = Field(min_length=10, max_length=2_000_000)
    simulated: bool = False


@router.post("/buildings/{building_id}/recipients/import", tags=["recipients"])
def import_recipients(building_id: int, body: CsvImport, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_role("ADMIN"))):
    _building(db, building_id)
    try:
        res = rs.import_csv(db, building_id, body.csv, body.simulated)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    for r in db.scalars(select(Recipient).outerjoin(LocationPermission)
                        .where(Recipient.building_id == building_id, LocationPermission.id.is_(None))):
        db.add(LocationPermission(recipient_id=r.id, permission_status="UNKNOWN"))
    audit(db, user, "recipient.import_csv", "building", building_id,
          {"created": res["created"], "errors": res["error_count"], "simulated": body.simulated}, _ip(request))
    db.commit()
    return res


@router.post("/buildings/{building_id}/recipients/demo", tags=["recipients"])
def add_demo_recipients(building_id: int, request: Request, db: Session = Depends(get_db),
                        user: User = Depends(require_role("ADMIN"))):
    """Demo helper: adds clearly SIMULATED recipients (fictional +7 700 numbers, simulated locations) and default
    geofences to a building, so the evacuation-alert flow can be demonstrated. Nothing is ever sent to them."""
    from app.database.seed_advanced import add_simulated_recipients

    b = _building(db, building_id)
    created = add_simulated_recipients(db, b)
    total = db.scalar(select(func.count(Recipient.id)).where(Recipient.building_id == building_id))
    audit(db, user, "recipient.demo_seed", "building", building_id, {"created": created, "simulated": True},
          _ip(request))
    db.commit()
    return {"created": created, "total": total, "simulated": True}


# ------------------------------------------------------------------ geofences / geo simulation
class GeofenceIn(BaseModel):
    zone_type: Literal["INSIDE_BUILDING", "NEAR_BUILDING", "AREA_500M", "AREA_1KM"]
    radius: float = Field(gt=5, le=5000)
    enabled: bool = True
    policy: Literal["IMMEDIATE", "WARNING", "NONE"]


@router.get("/buildings/{building_id}/geofences", tags=["geolocation"])
def get_geofences(building_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    b = _building(db, building_id)
    return {"building": {"id": b.id, "latitude": b.latitude, "longitude": b.longitude},
            "geofences": [{"id": g.id, "zone_type": g.zone_type, "radius": g.radius, "enabled": g.enabled,
                           "policy": g.policy} for g in geo.fences(db, building_id).values()],
            "classes": list(geo.CLASSES),
            "limits": {"max_age_minutes": get_settings().location_max_age_minutes,
                       "max_accuracy_m": get_settings().location_max_accuracy_m,
                       "retention_hours": get_settings().location_retention_hours}}


@router.put("/buildings/{building_id}/geofences", tags=["geolocation"])
def put_geofences(building_id: int, body: list[GeofenceIn], request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_role("ADMIN"))):
    _building(db, building_id)
    existing = geo.fences(db, building_id)
    for g in body:
        row = existing.get(g.zone_type)
        if row is None:
            row = Geofence(building_id=building_id, zone_type=g.zone_type)
            db.add(row)
        row.radius, row.enabled, row.policy = g.radius, g.enabled, g.policy
    audit(db, user, "geofence.update", "building", building_id, {"zones": [g.model_dump() for g in body]},
          _ip(request))
    db.commit()
    return get_geofences(building_id, db)


class GeoSimulate(BaseModel):
    recipient_id: int
    distance_m: float | None = Field(None, ge=0, le=100000)
    accuracy_m: float = Field(15, ge=0, le=5000)


@router.post("/buildings/{building_id}/geo/simulate", tags=["geolocation"])
def simulate_location(building_id: int, body: GeoSimulate, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_role("ADMIN"))):
    """Demo helper: set a SIMULATED derived location for a simulated recipient (distance only, no coordinates)."""
    r = db.get(Recipient, body.recipient_id)
    if r is None or r.building_id != building_id:
        raise HTTPException(404, "Recipient not found")
    if not r.is_simulated:
        raise HTTPException(403, "Locations can only be simulated for simulated (demo) recipients.")
    perm = db.scalar(select(LocationPermission).where(LocationPermission.recipient_id == r.id))
    if perm is None:
        perm = LocationPermission(recipient_id=r.id)
        db.add(perm)
    if body.distance_m is None:
        perm.permission_status, perm.classification, perm.distance_m, perm.location_at = "UNKNOWN", None, None, None
    else:
        inside, near = geo.radii(db, building_id)
        now = utcnow()
        perm.permission_status, perm.source = "GRANTED", "simulated"
        perm.distance_m, perm.accuracy_m, perm.location_at = body.distance_m, body.accuracy_m, now
        perm.classification = geo.classify(body.distance_m, body.accuracy_m, now, inside, near, now)
    perm.updated_at = utcnow()
    audit(db, user, "geo.simulate", "recipient", r.id, body.model_dump(), _ip(request))
    db.commit()
    return {"recipient_id": r.id, "classification": geo.current_class(db, perm, building_id), "simulated": True}


# ------------------------------------------------------------------ "My safety" (any signed-in user)
def _my_recipient(db: Session, user: User) -> Recipient | None:
    return db.scalar(select(Recipient).where(Recipient.user_id == user.id))


@router.get("/me/safety", tags=["my safety"])
def my_safety(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = _my_recipient(db, user)
    if r is None:
        return {"registered": False, "message": "Your account is not registered as an alert recipient."}
    b = db.get(Building, r.building_id)
    perm = db.scalar(select(LocationPermission).where(LocationPermission.recipient_id == r.id))
    cls = geo.current_class(db, perm, r.building_id)
    rooms = select(Room.id).join(Floor).where(Floor.building_id == r.building_id)
    incs = db.scalars(select(Incident).where(Incident.room_id.in_(rooms), Incident.status != "RESOLVED",
                                             Incident.severity == "CRITICAL").order_by(Incident.id.desc())).all()
    deliveries = db.execute(select(NotificationDelivery, EmergencyNotification).join(EmergencyNotification)
                            .where(NotificationDelivery.recipient_id == r.id)
                            .order_by(NotificationDelivery.id.desc()).limit(20)).all()
    seen, msgs = set(), []
    for d, en in deliveries:
        if en.id in seen:
            continue
        seen.add(en.id)
        msgs.append({"notification_id": en.id, "delivery_id": d.id, "message_type": en.message_type,
                     "level": en.level, "body": d.body, "channel": d.channel, "status": d.delivery_status,
                     "is_simulated": d.is_simulated, "created_at": iso(d.created_at),
                     "ack_status": d.ack_status, "acknowledged_at": iso(d.acknowledged_at),
                     "incident_id": en.incident_id})
    floor_num = _floor_numbers(db, r.building_id).get(r.floor_id)
    return {"registered": True, "recipient": rs.recipient_dict(r, {r.floor_id: floor_num} if r.floor_id else {},
                                                                full=True),
            "building": {"id": b.id, "name": b.name, "has_position": b.latitude is not None},
            "location": {"permission": perm.permission_status if perm else "UNKNOWN", "classification": cls,
                         "distance_m": perm.distance_m if perm and cls != geo.UNKNOWN else None,
                         "accuracy_m": perm.accuracy_m if perm and cls != geo.UNKNOWN else None,
                         "updated_at": iso(perm.location_at) if perm and perm.location_at else None},
            "active_emergencies": [incident_dict(i) for i in incs], "messages": msgs,
            "privacy": {"stored": "Only the derived zone (inside / near / outside), distance and accuracy - never "
                                  "your coordinates.",
                        "retention_hours": get_settings().location_retention_hours,
                        "background": "Location is shared only while this page is open; FireGuard 360 does not "
                                      "track you in the background."}}


class ConsentIn(BaseModel):
    granted: bool


@router.post("/me/location-consent", tags=["my safety"])
def my_consent(body: ConsentIn, request: Request, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    r = _my_recipient(db, user)
    if r is None:
        raise HTTPException(404, "Your account is not registered as an alert recipient.")
    perm = geo.set_permission(db, r, body.granted)
    audit(db, user, "location.consent", "recipient", r.id, {"granted": body.granted}, _ip(request))
    db.commit()
    return {"permission": perm.permission_status}


class LocationIn(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy: float = Field(ge=0, le=100000)


@router.post("/me/location", tags=["my safety"])
def my_location(body: LocationIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = _my_recipient(db, user)
    if r is None:
        raise HTTPException(404, "Your account is not registered as an alert recipient.")
    try:
        res = geo.update_location(db, r, body.latitude, body.longitude, body.accuracy)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except (LookupError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return res


class AckIn(BaseModel):
    notification_id: int
    status: Literal["RECEIVED", "SAFE", "NEED_HELP"]


@router.post("/me/acknowledge", tags=["my safety"])
def my_ack(body: AckIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = _my_recipient(db, user)
    if r is None:
        raise HTTPException(404, "Your account is not registered as an alert recipient.")
    rows = db.scalars(select(NotificationDelivery).where(NotificationDelivery.recipient_id == r.id,
                                                         NotificationDelivery.emergency_notification_id ==
                                                         body.notification_id)).all()
    if not rows:
        raise HTTPException(404, "No such message for you")
    now = utcnow()
    for d in rows:
        d.ack_status, d.acknowledged_at = body.status, now
    en = db.get(EmergencyNotification, body.notification_id)
    ob = isvc.Outbox()
    isvc.log_event(db, ob, "recipient_ack", f"{r.full_name} acknowledged notification #{en.id}: {body.status}.",
                   "CRITICAL" if body.status == "NEED_HELP" else "INFO", None, en.incident_id, is_simulated=False)
    if body.status == "NEED_HELP":
        isvc.notify(db, ob, f"Assistance requested: {r.full_name}",
                    f"{r.full_name} ({r.zone or 'zone unknown'}) reported NEED HELP in reply to notification #{en.id}.",
                    "CRITICAL", "emergency", en.incident_id)
    db.commit()
    _publish(ob)
    return {"ack_status": body.status}


# ------------------------------------------------------------------ alert policy
class PolicyIn(BaseModel):
    auto_staff_alert: bool | None = None
    staff_groups: list[GroupName] | None = None
    staff_channels: list[Channel] | None = None
    anomaly_staff_notice: bool | None = None
    auto_evacuation_enabled: bool | None = None
    procedure_reference: str | None = Field(None, max_length=200)
    evacuation_channels: list[Channel] | None = None
    rate_limit_per_recipient: int | None = Field(None, ge=1, le=20)
    rate_limit_window_minutes: int | None = Field(None, ge=1, le=120)
    confirm: bool = False


@router.get("/buildings/{building_id}/alert-policy", tags=["emergency"])
def get_policy(building_id: int, db: Session = Depends(get_db), _: User = Depends(require_role("OPERATOR"))):
    _building(db, building_id)
    pol = alert_policy.get_policy(db, building_id)
    db.commit()
    return pol


@router.put("/buildings/{building_id}/alert-policy", tags=["emergency"])
def put_policy(building_id: int, body: PolicyIn, request: Request, db: Session = Depends(get_db),
               user: User = Depends(require_role("ADMIN"))):
    _building(db, building_id)
    try:
        pol = alert_policy.update_policy(db, building_id, body.model_dump(exclude_none=True), user.username)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(db, user, "alert_policy.update", "building", building_id, body.model_dump(exclude_none=True), _ip(request))
    db.commit()
    return pol


# ------------------------------------------------------------------ emergency notifications
class AlertRequest(BaseModel):
    message_type: Literal["fire_emergency", "evacuation", "smoke_warning", "zone_closure", "cancellation",
                          "all_clear", "staff_alert"] = "fire_emergency"
    incident_id: int | None = None
    floors: list[int] | None = None
    groups: list[GroupName] | None = None
    channels: list[Channel] = Field(default_factory=lambda: ["sms", "push", "in_app"])
    language: Literal["auto", "kk", "ru", "en"] = "auto"


class ActivateRequest(AlertRequest):
    confirm: bool = False
    confirmation_text: str = ""


@router.post("/buildings/{building_id}/emergency/preview", tags=["emergency"])
def emergency_preview(building_id: int, body: AlertRequest, db: Session = Depends(get_db),
                      user: User = Depends(require_role("OPERATOR"))):
    try:
        return nd.preview(db, building_id, body.message_type, body.incident_id, body.floors, body.groups,
                          body.channels, body.language, confirmed_by=user.username)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except nd.NotificationRefused as exc:
        raise HTTPException(409, str(exc)) from exc


def _dispatch(db: Session, building_id: int, body: ActivateRequest, user: User, request: Request) -> dict:
    ob = isvc.Outbox()
    try:
        en = nd.dispatch(db, ob, building_id=building_id, message_type=body.message_type,
                         incident_id=body.incident_id, floors=body.floors, groups=body.groups, channels=body.channels,
                         language=body.language, mode="MANUAL", created_by=user.username, confirmed_by=user.username)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except nd.DuplicateNotification as exc:
        raise HTTPException(409, {"message": "This alert was already sent for this incident - repeated "
                                             "notifications are suppressed.", "notification_id": exc.existing.id})
    except nd.NotificationRefused as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, user, f"emergency.{body.message_type}", "emergency_notification", en.id,
          {"incident_id": body.incident_id, "floors": body.floors, "groups": body.groups,
           "channels": body.channels, "language": body.language, "recipients": en.recipient_count}, _ip(request))
    db.commit()
    _publish(ob)
    hub.publish({"type": "emergency_notifications", "ids": [en.id]})
    return nd.notification_dict(db, en)


@router.post("/buildings/{building_id}/emergency/activate", tags=["emergency"])
def emergency_activate(building_id: int, body: ActivateRequest, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(require_role("ADMIN"))):
    """Manual 'ACTIVATE EVACUATION ALERT'. Requires ADMIN, explicit confirmation and the typed word EVACUATE."""
    if body.message_type in ("all_clear", "cancellation"):
        raise HTTPException(422, "Use the All Clear / cancel endpoint for this message type.")
    if not body.confirm or body.confirmation_text.strip().upper() != "EVACUATE":
        raise HTTPException(422, "Confirmation required: set confirm=true and type EVACUATE.")
    return _dispatch(db, building_id, body, user, request)


@router.post("/buildings/{building_id}/emergency/all-clear", tags=["emergency"])
def emergency_all_clear(building_id: int, body: ActivateRequest, request: Request, db: Session = Depends(get_db),
                        user: User = Depends(require_role("ADMIN"))):
    """All Clear / cancellation. All Clear requires the incident to be resolved by an authorized person."""
    if body.message_type not in ("all_clear", "cancellation"):
        raise HTTPException(422, "message_type must be all_clear or cancellation")
    if not body.confirm:
        raise HTTPException(422, "Confirmation required: confirm that the emergency has ended.")
    return _dispatch(db, building_id, body, user, request)


@router.get("/buildings/{building_id}/emergency/notifications", tags=["emergency"])
def list_emergency_notifications(building_id: int, limit: int = Query(30, ge=1, le=200),
                                 db: Session = Depends(get_db), _: User = Depends(require_role("OPERATOR"))):
    rows = db.scalars(select(EmergencyNotification).where(EmergencyNotification.building_id == building_id)
                      .order_by(EmergencyNotification.id.desc()).limit(limit)).all()
    return [nd.notification_dict(db, en) for en in rows]


@router.get("/emergency/notifications/{notification_id}", tags=["emergency"])
def emergency_notification(notification_id: int, db: Session = Depends(get_db),
                           user: User = Depends(require_role("OPERATOR"))):
    en = db.get(EmergencyNotification, notification_id)
    if en is None:
        raise HTTPException(404, "Notification not found")
    full = ROLE_LEVEL[user.role] >= ROLE_LEVEL["ADMIN"]
    d = nd.notification_dict(db, en)
    rows = db.execute(select(NotificationDelivery, Recipient).outerjoin(Recipient)
                      .where(NotificationDelivery.emergency_notification_id == en.id)
                      .order_by(NotificationDelivery.id)).all()
    d["deliveries"] = [{"id": x.id, "recipient_id": x.recipient_id,
                        "recipient": r.full_name if r else "(deleted)", "group": r.group if r else None,
                        "to": (r.phone if full else rs.mask_phone(r.phone)) if (r and x.channel == "sms") else None,
                        "channel": x.channel, "language": x.language, "status": x.delivery_status,
                        "provider": x.provider, "error": x.error, "is_simulated": x.is_simulated,
                        "sent_at": iso(x.sent_at), "delivered_at": iso(x.delivered_at),
                        "ack_status": x.ack_status, "acknowledged_at": iso(x.acknowledged_at),
                        "body": x.body if full else None} for x, r in rows]
    return d


@router.get("/emergency/providers", tags=["emergency"])
def providers(_: User = Depends(require_role("OPERATOR"))):
    return {"sms": provider_status(), "email": {"live": email_live(),
                                                "note": "SMTP" if email_live() else "Simulation mode"},
            "push": push_status(), "templates": {k: list(v) for k, v in tpl.TEMPLATES.items()},
            "emergency_services": "Not integrated - FireGuard 360 does not contact the fire service (101/112). "
                                  "Call emergency services directly."}


@router.post("/emergency/sms/webhook", tags=["emergency"])
def sms_webhook(payload: dict, token: str = Query(""), db: Session = Depends(get_db)):
    """Delivery receipts from a real SMS gateway (protected by SMS_WEBHOOK_TOKEN)."""
    expected = get_settings().sms_webhook_token
    if not expected:
        raise HTTPException(404, "Webhook not configured")
    if not hmac.compare_digest(token, expected):
        raise HTTPException(403, "Invalid token")
    mid = str(payload.get("message_id") or payload.get("id") or "")
    ok = handle_receipt(db, mid, str(payload.get("status", "")), str(payload.get("error", ""))) if mid else False
    db.commit()
    return {"updated": ok}


# ------------------------------------------------------------------ Emergency Center status
@router.get("/buildings/{building_id}/emergency/status", tags=["emergency"])
def emergency_status(building_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    from app.building_ai.building_model_generator import is_routable
    from app.evacuation.service import evacuation_plan

    b = _building(db, building_id)
    room_ids = select(Room.id).join(Floor).where(Floor.building_id == building_id)
    open_incs = db.scalars(select(Incident).where(Incident.room_id.in_(room_ids), Incident.status != "RESOLVED")
                           .order_by(Incident.id.desc())).all()
    critical = [i for i in open_incs if i.severity == "CRITICAL"]
    verified = [i for i in critical if i.verified]
    status = "VERIFIED_EMERGENCY" if verified else "UNVERIFIED_ALERT" if critical else \
        "WARNING" if open_incs else "NORMAL"
    summary = engine.summary(building_id)
    rooms_live = [engine.room_state(r) for r in engine.rooms.values() if r.building_id == building_id]
    affected = [{"id": r["id"], "name": r["name"], "floor_number": r["floor_number"], "status": r["status"],
                 "temperature": r["temperature"], "smoke": r["smoke"], "risk_score": r["risk_score"],
                 "ai_prediction": r["ai_prediction"], "confidence": r["confidence"],
                 "rule_status": r["rule_status"], "is_anomaly": r["is_anomaly"],
                 "sensors": r["sensors"]} for r in rooms_live if r["status"] != "NORMAL"]
    evac = None
    if is_routable(b):
        plan = evacuation_plan(db, building_id)
        evac = {"blocked_edges": sum(1 for e in plan["edges"] if e["status"] == "BLOCKED"),
                "caution_edges": sum(1 for e in plan["edges"] if e["status"] == "CAUTION"),
                "danger_rooms": plan["danger_rooms"], "caution_rooms": plan["caution_rooms"],
                "exits": plan["exits"], "manual_space_status": plan["manual_space_status"]}
    notifs = db.scalars(select(EmergencyNotification).where(EmergencyNotification.building_id == building_id)
                        .order_by(EmergencyNotification.id.desc()).limit(10)).all()
    rec_total = db.scalar(select(func.count(Recipient.id)).where(Recipient.building_id == building_id)) or 0
    rec_consent = db.scalar(select(func.count(Recipient.id)).where(Recipient.building_id == building_id,
                                                                    Recipient.consent_status == "GRANTED")) or 0
    inc_ids = [i.id for i in open_incs] + [n.incident_id for n in notifs if n.incident_id]
    names = dict(db.execute(select(Room.id, Room.name).where(Room.id.in_(room_ids))).all())
    timeline = db.scalars(select(EventLog).where(
        (EventLog.incident_id.in_(inc_ids)) | (EventLog.event_type.in_(("emergency_notification", "notification_result",
                                                                       "evacuation_route_change", "recipient_ack"))))
        .order_by(EventLog.id.desc()).limit(60)).all() if inc_ids else \
        db.scalars(select(EventLog).where(EventLog.event_type.in_(("emergency_notification", "notification_result",
                                                                    "evacuation_route_change", "recipient_ack")))
                   .order_by(EventLog.id.desc()).limit(30)).all()
    names_inc = {i.id: i for i in open_incs}
    return {
        "building": {"id": b.id, "name": b.name, "routable": is_routable(b)},
        "emergency_status": status,
        "verification": "Verified = confirmed by the independent safety rule engine or by an authorized operator. "
                        "AI/ML output alone never triggers mass notifications.",
        "incidents": [incident_dict(i) for i in open_incs[:20]],
        "affected_rooms": affected, "affected_floors": sorted({r["floor_number"] for r in affected}),
        "summary": summary, "evacuation": evac,
        "recipients": {"total": rec_total, "consent_granted": rec_consent},
        "notifications": [nd.notification_dict(db, n) for n in notifs],
        "policy": alert_policy.get_policy(db, building_id),
        "providers": {"sms": provider_status(), "push": push_status()["web_push"], "email_live": email_live()},
        "timeline": [event_dict(e, names) for e in timeline],
        "open_incident_ids": list(names_inc),
    }
