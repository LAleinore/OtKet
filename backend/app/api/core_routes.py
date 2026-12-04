"""Auth, health, dashboard, building structure, sensors, notifications, settings, activity."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.security import create_access_token, get_current_user, read_access, require_role, verify_password
from app.database.session import get_db
from app.ml.model_loader import models_available
from app.models import Building, EventLog, Floor, Incident, Notification, Room, Sensor, SensorReading, User
from app.schemas.requests import LoginRequest, SensorUpdate, ThresholdUpdate
from app.services.realtime import hub
from app.services.serializers import event_dict, notification_dict, sensor_dict
from app.services.settings_service import DEFAULT_THRESHOLDS, get_thresholds, update_thresholds
from app.simulation.engine import engine
from app.utils.time import iso

router = APIRouter(prefix="/api")


# ----------------------------------------------------------------- auth
@router.post("/auth/login", tags=["auth"])
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid username or password")
    return {"access_token": create_access_token(user), "token_type": "bearer", "user": _user(user)}


@router.get("/auth/me", tags=["auth"])
def me(user: User = Depends(get_current_user)):
    return _user(user)


def _user(u: User) -> dict:
    return {"id": u.id, "username": u.username, "email": u.email, "full_name": u.full_name, "role": u.role,
            "created_at": iso(u.created_at)}


# ----------------------------------------------------------------- health / dashboard
@router.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "error",
        "database_backend": "sqlite" if get_settings().is_sqlite else "postgresql",
        "models_loaded": models_available(),
        "simulation_running": engine.loop_running,
        "websocket_clients": hub.client_count,
    }


@router.get("/dashboard/summary", tags=["dashboard"])
def dashboard_summary(building_id: int | None = None, db: Session = Depends(get_db), _=Depends(read_access)):
    s = engine.summary(building_id)
    s["total_buildings"] = db.scalar(select(func.count(Building.id))) or 0
    s["total_floors"] = db.scalar(select(func.count(Floor.id))) or 0
    s["critical_alerts"] = db.scalar(
        select(func.count(Incident.id)).where(Incident.severity == "CRITICAL", Incident.status != "RESOLVED")) or 0
    s["open_incidents"] = db.scalar(select(func.count(Incident.id)).where(Incident.status != "RESOLVED")) or 0
    return s


@router.get("/state", tags=["dashboard"])
def live_state(_=Depends(read_access)):
    """Full live snapshot (same payload as the WebSocket 'tick' message) - polling fallback."""
    return engine.snapshot_message()


@router.get("/activity", tags=["dashboard"])
def activity(limit: int = Query(30, ge=1, le=200), db: Session = Depends(get_db), _=Depends(read_access)):
    names = dict(db.execute(select(Room.id, Room.name)).all())
    rows = db.scalars(select(EventLog).order_by(EventLog.id.desc()).limit(limit)).all()
    return [event_dict(e, names) for e in rows]


# ----------------------------------------------------------------- buildings
def _room_brief(r: Room) -> dict:
    live = engine.room_state(engine.rooms[r.id]) if r.id in engine.rooms else {}
    return {
        "id": r.id, "code": r.code, "name": r.name, "room_type": r.room_type, "floor_id": r.floor_id,
        "layout": {"x": r.layout_x, "y": r.layout_y, "w": r.layout_w, "h": r.layout_h},
        "status": live.get("status", "NORMAL"), "temperature": live.get("temperature"),
        "smoke": live.get("smoke"), "risk_score": live.get("risk_score"),
        "polygon": r.polygon, "area_m2": r.area_m2, "verification_status": r.verification_status,
        "recognition_confidence": r.recognition_confidence,
        "sensors": [sensor_dict(s) for s in r.sensors],
    }


def _iso_spaces(db: Session, f: Floor) -> list[dict]:
    """Corridors / stairs of the approved model, normalised to the 20 x 8 isometric overview plan."""
    from app.models import APPROVED, BuildingObject

    sx, sy = 20.0 / max(f.plan_width or 20, 0.1), 8.0 / max(f.plan_height or 8, 0.1)
    out = []
    for o in db.scalars(select(BuildingObject).where(BuildingObject.floor_id == f.id,
                                                     BuildingObject.object_type.in_(("corridor", "stairs", "elevator")),
                                                     BuildingObject.verification_status == APPROVED)):
        pts = o.geometry["coordinates"]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append({"id": o.id, "type": o.object_type, "name": (o.properties or {}).get("name"),
                    "x": round(min(xs) * sx, 3), "y": round(min(ys) * sy, 3),
                    "w": round((max(xs) - min(xs)) * sx, 3), "h": round((max(ys) - min(ys)) * sy, 3)})
    return out


@router.get("/buildings", tags=["buildings"])
def list_buildings(db: Session = Depends(get_db), _=Depends(read_access)):
    from app.api.building_routes import building_dict

    return [building_dict(db, b) for b in db.scalars(select(Building).order_by(Building.is_demo.desc(),
                                                                                Building.id)).all()]


@router.get("/buildings/{building_id}", tags=["buildings"])
def get_building(building_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    b = db.scalar(select(Building).where(Building.id == building_id).options(
        selectinload(Building.floors).selectinload(Floor.rooms).selectinload(Room.sensors)))
    if b is None:
        raise HTTPException(404, "Building not found")
    from app.api.building_routes import building_dict

    return {
        **building_dict(db, b),
        "plan": {"width": 20, "depth": 8, "corridor": {"y": 3.4, "h": 1.4}, "stairs": {"x": 0, "y": 4.8, "w": 3.5, "h": 3.2}},
        "floors": [{"id": f.id, "floor_number": f.floor_number, "name": f.name, "plan_width": f.plan_width,
                    "plan_height": f.plan_height, "scale_source": f.scale_source, "has_image": bool(f.plan_image_path),
                    "spaces": _iso_spaces(db, f),
                    "rooms": [_room_brief(r) for r in f.rooms]} for f in b.floors],
    }


@router.get("/floors/{floor_id}", tags=["buildings"])
def get_floor(floor_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    f = db.scalar(select(Floor).where(Floor.id == floor_id).options(
        selectinload(Floor.rooms).selectinload(Room.sensors)))
    if f is None:
        raise HTTPException(404, "Floor not found")
    return {"id": f.id, "building_id": f.building_id, "floor_number": f.floor_number, "name": f.name,
            "rooms": [_room_brief(r) for r in f.rooms]}


@router.get("/rooms/{room_id}", tags=["buildings"])
def get_room(room_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    r = db.get(Room, room_id)
    if r is None:
        raise HTTPException(404, "Room not found")
    detail = engine.room_detail(room_id) if room_id in engine.rooms else {}
    detail.update({"floor_id": r.floor_id, "building_name": r.floor.building.name,
                   "layout": {"x": r.layout_x, "y": r.layout_y, "w": r.layout_w, "h": r.layout_h}})
    return detail


@router.get("/rooms/{room_id}/sensors", tags=["buildings"])
def room_sensors(room_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    r = db.get(Room, room_id)
    if r is None:
        raise HTTPException(404, "Room not found")
    return [sensor_dict(s) for s in r.sensors]


@router.get("/rooms/{room_id}/readings", tags=["buildings"])
def room_readings(room_id: int, limit: int = Query(60, ge=1, le=1000), db: Session = Depends(get_db),
                  _=Depends(read_access)):
    """Recent paired readings for a room (temperature + smoke)."""
    r = db.get(Room, room_id)
    if r is None:
        raise HTTPException(404, "Room not found")
    out = {}
    for s in r.sensors:
        rows = db.scalars(select(SensorReading).where(SensorReading.sensor_id == s.id)
                          .order_by(SensorReading.timestamp.desc()).limit(limit)).all()
        out[s.sensor_type] = [{"t": iso(x.timestamp), "v": x.value} for x in reversed(rows)]
    return out


# ----------------------------------------------------------------- sensors
@router.get("/sensors", tags=["sensors"])
def list_sensors(db: Session = Depends(get_db), _=Depends(read_access)):
    rows = db.scalars(select(Sensor).options(selectinload(Sensor.room).selectinload(Room.floor))
                      .order_by(Sensor.id)).all()
    out = []
    for s in rows:
        d = sensor_dict(s)
        live = engine.rooms.get(s.room_id)
        rt = next((x for x in live.sensors if x.id == s.id), None) if live else None
        if rt:
            d.update(status=rt.status, enabled=rt.enabled, last_value=rt.last_value,
                     last_seen=iso(rt.last_seen), fault=rt.fault)
        d.update(room_name=s.room.name, room_code=s.room.code, floor_number=s.room.floor.floor_number,
                 building_name=engine.building_name, room_status=live.status if live else "NORMAL")
        out.append(d)
    return out


@router.get("/sensors/{sensor_id}", tags=["sensors"])
def get_sensor(sensor_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    s = db.get(Sensor, sensor_id)
    if s is None:
        raise HTTPException(404, "Sensor not found")
    d = sensor_dict(s)
    d.update(room_name=s.room.name, floor_number=s.room.floor.floor_number)
    return d


@router.get("/sensors/{sensor_id}/readings", tags=["sensors"])
def sensor_readings(sensor_id: int, limit: int = Query(120, ge=1, le=2000), db: Session = Depends(get_db),
                    _=Depends(read_access)):
    if db.get(Sensor, sensor_id) is None:
        raise HTTPException(404, "Sensor not found")
    rows = db.scalars(select(SensorReading).where(SensorReading.sensor_id == sensor_id)
                      .order_by(SensorReading.timestamp.desc()).limit(limit)).all()
    return [{"id": x.id, "value": x.value, "timestamp": iso(x.timestamp), "is_simulated": x.is_simulated}
            for x in reversed(rows)]


@router.patch("/sensors/{sensor_id}", tags=["sensors"])
def update_sensor(sensor_id: int, body: SensorUpdate, user: User = Depends(require_role("ADMIN"))):
    """Enable/disable a simulated sensor, simulate disconnection (offline) or restore it (online)."""
    if body.enabled is None and body.status is None:
        raise HTTPException(422, "Provide 'enabled' and/or 'status'")
    try:
        engine.set_sensor(sensor_id, enabled=body.enabled, status=body.status, user=user.username)
    except KeyError:
        raise HTTPException(404, "Sensor not found") from None
    live = next(s for r in engine.rooms.values() for s in r.sensors if s.id == sensor_id)
    return {"id": live.id, "code": live.code, "status": live.status, "enabled": live.enabled}


# ----------------------------------------------------------------- notifications
@router.get("/notifications", tags=["notifications"])
def list_notifications(limit: int = Query(50, ge=1, le=200), unread_only: bool = False,
                       db: Session = Depends(get_db), user: User | None = Depends(read_access)):
    q = select(Notification)
    if user is not None:
        q = q.where((Notification.user_id.is_(None)) | (Notification.user_id == user.id))
    else:
        q = q.where(Notification.user_id.is_(None))
    if unread_only:
        q = q.where(Notification.is_read.is_(False))
    rows = db.scalars(q.order_by(Notification.id.desc()).limit(limit)).all()
    unread = db.scalar(select(func.count(Notification.id)).where(Notification.is_read.is_(False))) or 0
    return {"items": [notification_dict(n) for n in rows], "unread": unread}


@router.post("/notifications/{notification_id}/read", tags=["notifications"])
def mark_read(notification_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    n = db.get(Notification, notification_id)
    if n is None:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    db.commit()
    return notification_dict(n)


@router.post("/notifications/read-all", tags=["notifications"])
def mark_all_read(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    from sqlalchemy import update

    res = db.execute(update(Notification).where(Notification.is_read.is_(False)).values(is_read=True))
    db.commit()
    return {"updated": res.rowcount}


# ----------------------------------------------------------------- settings
@router.get("/settings/thresholds", tags=["settings"])
def read_thresholds(db: Session = Depends(get_db), _=Depends(read_access)):
    return {"values": get_thresholds(db), "defaults": DEFAULT_THRESHOLDS}


@router.put("/settings/thresholds", tags=["settings"])
def write_thresholds(body: ThresholdUpdate, db: Session = Depends(get_db), user: User = Depends(require_role("ADMIN"))):
    try:
        values = update_thresholds(db, body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    from app.services.incident_service import log_event

    log_event(db, None, "settings", f"Safety thresholds updated by {user.username}.", "INFO", is_simulated=False)
    db.commit()
    return {"values": values, "defaults": DEFAULT_THRESHOLDS}


@router.get("/users", tags=["settings"])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_role("ADMIN"))):
    return [_user(u) for u in db.scalars(select(User).order_by(User.id)).all()]
