"""Who receives an emergency message, on which channels, and with which template.

Rules:
* Only recipients with GRANTED consent and an active registration are messaged.
* A channel is used only if the recipient opted into it and has the needed contact data.
* Staff groups (security / coordinators / administration) always receive evacuation-level messages.
* Geo policy (evacuation-level messages only), per configured geofences:
    INSIDE_BUILDING  -> policy of that zone (default IMMEDIATE -> full evacuation message)
    NEAR_BUILDING    -> default WARNING -> "do not enter / keep clear" message
    OUTSIDE_GEOFENCE -> default NONE -> no message
    LOCATION_UNKNOWN -> decided by assignment (floor / group), as without geolocation.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Floor, LocationPermission, Recipient
from app.notifications import geolocation as geo

STAFF_GROUPS = ("SECURITY", "COORDINATOR", "ADMINISTRATION")
GEO_TYPES = ("fire_emergency", "evacuation")


@dataclass
class Target:
    recipient: Recipient
    channels: list[str]
    message_type: str
    geo_class: str
    reason: str


@dataclass
class Selection:
    targets: list[Target] = field(default_factory=list)
    excluded: dict[str, int] = field(default_factory=dict)

    def exclude(self, why: str) -> None:
        self.excluded[why] = self.excluded.get(why, 0) + 1

    def by_channel(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for t in self.targets:
            for c in t.channels:
                out[c] = out.get(c, 0) + 1
        return out

    def by_class(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for t in self.targets:
            out[t.geo_class] = out.get(t.geo_class, 0) + 1
        return out


def _feasible(r: Recipient, wanted: list[str]) -> list[str]:
    out = []
    for c in wanted:
        if c not in (r.channels or []):
            continue
        if c == "sms" and not r.phone:
            continue
        if c == "email" and not r.email:
            continue
        if c == "in_app" and not r.user_id:
            continue
        out.append(c)
    return out


def select_recipients(db: Session, building_id: int, message_type: str, channels: list[str],
                      floors: list[int] | None = None, groups: list[str] | None = None,
                      use_geo: bool = True, only_ids: set[int] | None = None) -> Selection:
    sel = Selection()
    floor_ids = None
    if floors:
        floor_ids = set(db.scalars(select(Floor.id).where(Floor.building_id == building_id,
                                                          Floor.floor_number.in_(floors))))
    fences = geo.fences(db, building_id)
    policy_of = {z: (f.policy if f.enabled else "NONE") for z, f in fences.items()}
    perms = {p.recipient_id: p for p in db.scalars(
        select(LocationPermission).join(Recipient).where(Recipient.building_id == building_id))}
    geo_applies = use_geo and message_type in GEO_TYPES
    for r in db.scalars(select(Recipient).where(Recipient.building_id == building_id).order_by(Recipient.id)):
        if only_ids is not None and r.id not in only_ids:
            continue
        if groups and r.group not in groups:
            sel.exclude("not in selected groups")
            continue
        if r.consent_status != "GRANTED":
            sel.exclude("no consent" if r.consent_status == "PENDING" else "consent withdrawn")
            continue
        if r.registration_status == "INACTIVE":
            sel.exclude("inactive registration")
            continue
        cls = geo.current_class(db, perms.get(r.id), building_id) if use_geo else geo.UNKNOWN
        on_floor = floor_ids is None or r.floor_id is None or r.floor_id in floor_ids
        mtype, reason = message_type, "assigned to the selected floors/groups"
        if r.group in STAFF_GROUPS and message_type in GEO_TYPES:
            reason = "staff role - always notified"
        elif geo_applies and cls != geo.UNKNOWN:
            zone = {geo.INSIDE: geo.INSIDE, geo.NEAR: geo.NEAR}.get(cls)
            pol = policy_of.get(zone, "NONE") if zone else "NONE"
            if pol == "NONE":
                sel.exclude("outside the alert geofence (shared location)" if cls == geo.OUTSIDE
                            else "geofence policy: no alert")
                continue
            if cls == geo.INSIDE and not on_floor:
                sel.exclude("not on the selected floors")
                continue
            if pol == "WARNING":
                mtype, reason = "near_warning", "near the building - warning only"
            else:
                reason = "inside the building (shared location)"
        elif not on_floor:
            sel.exclude("not on the selected floors")
            continue
        chans = _feasible(r, channels)
        if not chans:
            sel.exclude("no usable channel / contact data")
            continue
        sel.targets.append(Target(r, chans, mtype, cls, reason))
    return sel
