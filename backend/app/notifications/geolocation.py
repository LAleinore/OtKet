"""Geo-aware alert support.

Privacy by design:
* Location is processed only for recipients who explicitly granted permission (and can revoke it).
* Raw latitude/longitude are used for one calculation and discarded - only the derived class, distance,
  accuracy and time are stored, and they expire after LOCATION_RETENTION_HOURS. No location history is kept.
* A phone number alone is never used to locate anybody.

Classification is deliberately conservative: GPS accuracy is subtracted from the distance, so a fix that
*might* be inside the building is treated as inside. Stale or inaccurate fixes are LOCATION_UNKNOWN - a
person is never assumed to be safely outside because of one GPS point.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Building, Geofence, LocationPermission, Recipient, utcnow
from app.utils.time import aware

EARTH_RADIUS_M = 6_371_008.8
INSIDE, NEAR, OUTSIDE, UNKNOWN = "INSIDE_BUILDING", "NEAR_BUILDING", "OUTSIDE_GEOFENCE", "LOCATION_UNKNOWN"
CLASSES = (INSIDE, NEAR, OUTSIDE, UNKNOWN)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def fences(db: Session, building_id: int) -> dict[str, Geofence]:
    return {g.zone_type: g for g in db.scalars(select(Geofence).where(Geofence.building_id == building_id))}


def classify(distance_m: float | None, accuracy_m: float | None, fixed_at: datetime | None,
             inside_radius: float, near_radius: float, now: datetime | None = None) -> str:
    s = get_settings()
    now = now or utcnow()
    if distance_m is None or fixed_at is None:
        return UNKNOWN
    if accuracy_m is None or accuracy_m > s.location_max_accuracy_m:
        return UNKNOWN
    if now - aware(fixed_at) > timedelta(minutes=s.location_max_age_minutes):
        return UNKNOWN
    lower = max(0.0, distance_m - accuracy_m)     # closest the person could be
    if lower <= inside_radius:
        return INSIDE
    if lower <= near_radius:
        return NEAR
    return OUTSIDE


def radii(db: Session, building_id: int) -> tuple[float, float]:
    f = fences(db, building_id)
    inside = f[INSIDE].radius if INSIDE in f else 40.0
    near = f[NEAR].radius if NEAR in f and f[NEAR].enabled else inside
    return inside, max(near, inside)


def current_class(db: Session, perm: LocationPermission | None, building_id: int) -> str:
    """Re-evaluate the stored result now (it becomes UNKNOWN when stale or permission revoked)."""
    if perm is None or perm.permission_status != "GRANTED":
        return UNKNOWN
    inside, near = radii(db, building_id)
    return classify(perm.distance_m, perm.accuracy_m, perm.location_at, inside, near)


def set_permission(db: Session, recipient: Recipient, granted: bool) -> LocationPermission:
    perm = db.scalar(select(LocationPermission).where(LocationPermission.recipient_id == recipient.id))
    if perm is None:
        perm = LocationPermission(recipient_id=recipient.id)
        db.add(perm)
    perm.permission_status = "GRANTED" if granted else "REVOKED"
    perm.updated_at = utcnow()
    if not granted:  # forget everything derived from location immediately
        perm.classification = perm.distance_m = perm.accuracy_m = perm.location_at = None
    db.flush()
    return perm


def update_location(db: Session, recipient: Recipient, lat: float, lon: float, accuracy_m: float,
                    source: str = "browser") -> dict:
    perm = db.scalar(select(LocationPermission).where(LocationPermission.recipient_id == recipient.id))
    if perm is None or perm.permission_status != "GRANTED":
        raise PermissionError("Location permission has not been granted.")
    b = db.get(Building, recipient.building_id)
    if b is None or b.latitude is None or b.longitude is None:
        raise LookupError("The building has no geographic position configured.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or accuracy_m < 0:
        raise ValueError("Invalid coordinates.")
    d = haversine_m(lat, lon, b.latitude, b.longitude)
    now = utcnow()
    inside, near = radii(db, b.id)
    cls = classify(d, accuracy_m, now, inside, near, now)
    # raw lat/lon are NOT stored
    perm.distance_m, perm.accuracy_m, perm.location_at = round(d, 1), round(accuracy_m, 1), now
    perm.classification, perm.source, perm.updated_at = cls, source, now
    db.flush()
    return {"classification": cls, "distance_m": round(d), "accuracy_m": round(accuracy_m),
            "location_at": now.isoformat(), "stored": "derived result only (no coordinates)"}


def purge_expired(db: Session) -> int:
    cutoff = utcnow() - timedelta(hours=get_settings().location_retention_hours)
    res = db.execute(update(LocationPermission).where(LocationPermission.location_at.is_not(None),
                                                      LocationPermission.location_at < cutoff)
                     .values(classification=None, distance_m=None, accuracy_m=None, location_at=None))
    return res.rowcount or 0
