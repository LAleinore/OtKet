"""Seed data for the advanced modules (idempotent).

* Approved floor geometry for the demo building (rooms, corridor, stairs, doors, exits) so that the
  evacuation graph, 2D digital twin and sensor positions work out of the box.
* Default geofences around the (fictional) demo location.
* SIMULATED recipients with fictional phone numbers (+7 700 000 xxxx). Messages to them always go
  through the simulation provider - nothing is ever sent to these numbers.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.building_ai.geometry_builder import polygon_area, rect_polygon
from app.models import (APPROVED, Building, BuildingObject, Floor, Geofence, LocationPermission, Recipient, Room,
                        SensorPlacementRecommendation, User, utcnow)

log = logging.getLogger(__name__)

DEMO_LAT, DEMO_LON = 44.8488, 65.4823        # Kyzylorda city centre (approximate, demo only)
CORRIDOR = (0.0, 3.4, 20.0, 1.4)
STAIRS = (0.0, 4.8, 3.5, 3.2)

DEFAULT_GEOFENCES = [
    ("INSIDE_BUILDING", 40.0, True, "IMMEDIATE"),
    ("NEAR_BUILDING", 100.0, True, "WARNING"),
    ("AREA_500M", 500.0, False, "NONE"),
    ("AREA_1KM", 1000.0, False, "NONE"),
]

# (full name, group, role title, language, floor, consent, channels, location state)
DEMO_RECIPIENTS = [
    ("Aigerim Sadykova", "COORDINATOR", "Fire safety coordinator", "kk", 1, "GRANTED", ["sms", "push", "in_app"], "INSIDE"),
    ("Daniyar Omarov", "SECURITY", "Security shift lead", "ru", 1, "GRANTED", ["sms", "push", "in_app"], "INSIDE"),
    ("Yerlan Bekov", "SECURITY", "Security officer", "kk", 1, "GRANTED", ["sms", "in_app"], "NEAR"),
    ("Olga Petrova", "ADMINISTRATION", "Office manager", "ru", 1, "GRANTED", ["sms", "email", "in_app"], "INSIDE"),
    ("Timur Akhmetov", "ADMINISTRATION", "Facility manager", "ru", 2, "GRANTED", ["sms", "email", "push"], "OUTSIDE"),
    ("Madina Nurlanovna", "EMPLOYEE", "Accountant", "kk", 1, "GRANTED", ["sms", "push"], "INSIDE"),
    ("Arman Zhaksylykov", "EMPLOYEE", "Engineer", "kk", 1, "GRANTED", ["sms"], "UNKNOWN"),
    ("Svetlana Kim", "EMPLOYEE", "Analyst", "ru", 1, "PENDING", ["sms", "push"], "UNKNOWN"),
    ("Nurlan Abenov", "EMPLOYEE", "Developer", "ru", 2, "GRANTED", ["sms", "push"], "INSIDE"),
    ("Aliya Tulegenova", "EMPLOYEE", "Designer", "kk", 2, "GRANTED", ["sms", "push", "email"], "INSIDE"),
    ("Sergey Ivanov", "EMPLOYEE", "System administrator", "ru", 2, "GRANTED", ["sms"], "NEAR"),
    ("Gulnara Seitkali", "EMPLOYEE", "HR specialist", "kk", 2, "WITHDRAWN", ["sms"], "UNKNOWN"),
    ("John Miller", "EMPLOYEE", "Consultant", "en", 2, "GRANTED", ["sms", "email"], "OUTSIDE"),
    ("Askar Mukhamedov", "COORDINATOR", "Floor warden (floor 2)", "kk", 2, "GRANTED", ["sms", "push", "in_app"], "INSIDE"),
    ("Dana Rakhimova", "EMPLOYEE", "Lawyer", "ru", 3, "GRANTED", ["sms", "push"], "INSIDE"),
    ("Bauyrzhan Ospanov", "EMPLOYEE", "Project manager", "kk", 3, "GRANTED", ["sms"], "INSIDE"),
    ("Irina Smirnova", "EMPLOYEE", "Marketing", "ru", 3, "GRANTED", ["sms", "push"], "UNKNOWN"),
    ("Kairat Dzhumabaev", "EMPLOYEE", "Sales", "kk", 3, "PENDING", ["sms"], "UNKNOWN"),
    ("Emily Clark", "EMPLOYEE", "Partner liaison", "en", 3, "GRANTED", ["email", "push"], "NEAR"),
    ("Zhanar Ermekova", "COORDINATOR", "Floor warden (floor 3)", "kk", 3, "GRANTED", ["sms", "push", "in_app"], "INSIDE"),
    ("Visitor - Ruslan T.", "VISITOR", "Visitor (badge V-112)", "ru", 1, "GRANTED", ["sms"], "INSIDE"),
    ("Visitor - Assel K.", "VISITOR", "Visitor (badge V-113)", "kk", 3, "GRANTED", ["sms"], "UNKNOWN"),
    ("Maksat Ilyasov", "EMPLOYEE", "Technician", "kk", 1, "GRANTED", ["sms", "push"], "INSIDE"),
    ("Test - Failing number", "EMPLOYEE", "Simulated delivery failure", "ru", 2, "GRANTED", ["sms"], "UNKNOWN"),
]
LINKED_USERS = [  # username -> (group, role title, language, floor)
    ("admin", "ADMINISTRATION", "Building administrator (demo account)", "ru", 1),
    ("operator", "SECURITY", "Safety operator (demo account)", "ru", 1),
    ("viewer", "EMPLOYEE", "Employee (demo account)", "en", 2),
]
LOC_DISTANCE = {"INSIDE": (12.0, "INSIDE_BUILDING"), "NEAR": (70.0, "NEAR_BUILDING"),
                "OUTSIDE": (850.0, "OUTSIDE_GEOFENCE")}


def demo_building(db: Session) -> Building | None:
    return db.scalar(select(Building).order_by(Building.is_demo.desc(), Building.id))


def _seed_geometry(db: Session, b: Building) -> None:
    floors = db.scalars(select(Floor).where(Floor.building_id == b.id).order_by(Floor.floor_number)).all()
    if not floors or db.scalar(select(func.count(BuildingObject.id)).join(Floor).where(Floor.building_id == b.id)):
        return

    def add(fl: Floor, kind: str, geometry: dict, props: dict, room_id: int | None = None) -> BuildingObject:
        o = BuildingObject(floor_id=fl.id, object_type=kind, geometry=geometry, properties=props, confidence=1.0,
                           verification_status=APPROVED, source="seed", room_id=room_id, updated_by="seed")
        db.add(o)
        return o

    for fl in floors:
        fl.plan_width, fl.plan_height, fl.scale_source, fl.height_m = 20.0, 8.0, "design", 3.5
        add(fl, "corridor", {"type": "Polygon", "coordinates": rect_polygon(*CORRIDOR)},
            {"name": "Main corridor", "room_type": "corridor"})
        add(fl, "stairs", {"type": "Polygon", "coordinates": rect_polygon(*STAIRS)},
            {"name": "Staircase A", "room_type": "stairs", "stair_group": "A"})
        add(fl, "door", {"type": "Point", "coordinates": [STAIRS[0] + STAIRS[2] / 2, 4.8]},
            {"width_m": 1.2, "horizontal": True, "name": "Staircase A door"})
        for room in fl.rooms:
            poly = rect_polygon(room.layout_x, room.layout_y, room.layout_w, room.layout_h)
            room.polygon, room.area_m2 = poly, round(polygon_area(poly), 2)
            room.recognition_confidence, room.verification_status = 1.0, APPROVED
            obj = add(fl, "room", {"type": "Polygon", "coordinates": poly},
                      {"name": room.name, "room_type": room.room_type}, room.id)
            db.flush()
            door_y = 3.4 if room.layout_y < 3.4 else 4.8
            add(fl, "door", {"type": "Point", "coordinates": [round(room.layout_x + room.layout_w / 2, 2), door_y]},
                {"width_m": 0.9, "horizontal": True, "name": f"{room.name} door"})
            cx, cy = room.layout_x + room.layout_w / 2, room.layout_y + room.layout_h / 2
            for s in room.sensors:
                dx = -0.8 if s.sensor_type == "temperature" else 0.8
                db.add(SensorPlacementRecommendation(
                    floor_id=fl.id, room_object_id=obj.id, room_id=room.id, sensor_type=s.sensor_type,
                    coordinates=[round(cx + dx, 2), round(cy, 2)], confidence=1.0, approval_status=APPROVED,
                    reason=f"Installed demo device {s.code} (simulated sensor)."))
        if fl.floor_number == 1:
            add(fl, "exit", {"type": "Point", "coordinates": [0.0, 4.1]}, {"name": "West exit", "width_m": 1.4})
            add(fl, "exit", {"type": "Point", "coordinates": [20.0, 4.1]}, {"name": "East exit", "width_m": 1.4})
            add(fl, "exit", {"type": "Point", "coordinates": [8.25, 8.0]}, {"name": "Main entrance", "width_m": 2.0})
        else:
            add(fl, "exit", {"type": "Point", "coordinates": [20.0, 4.1]},
                {"name": "East fire escape (external stair)", "width_m": 1.2})
    db.flush()
    from app.evacuation.service import rebuild_graph

    g = rebuild_graph(db, b.id)
    log.info("Seeded demo geometry: %d evacuation nodes, %d edges", len(g.nodes), len(g.edges))


def _seed_geofences(db: Session, b: Building) -> None:
    if db.scalar(select(func.count(Geofence.id)).where(Geofence.building_id == b.id)):
        return
    for zone, radius, enabled, policy in DEFAULT_GEOFENCES:
        db.add(Geofence(building_id=b.id, zone_type=zone, radius=radius, enabled=enabled, policy=policy))


def _seed_recipients(db: Session, b: Building) -> None:
    if db.scalar(select(func.count(Recipient.id)).where(Recipient.building_id == b.id)):
        return
    floors = {f.floor_number: f.id for f in db.scalars(select(Floor).where(Floor.building_id == b.id))}
    now = utcnow()
    for i, (name, group, title, lang, fl, consent, channels, loc) in enumerate(DEMO_RECIPIENTS, start=1):
        phone = "+77000000099" if name.startswith("Test - Failing") else f"+7700000{i:04d}"
        email = f"recipient{i:02d}@example.invalid" if "email" in channels else None
        r = Recipient(building_id=b.id, full_name=name, phone=phone, email=email, floor_id=floors.get(fl),
                      zone=f"Floor {fl}", group=group, role_title=title, language=lang, channels=channels,
                      consent_status=consent, consent_at=now - timedelta(days=30) if consent == "GRANTED" else None,
                      registration_status="REGISTERED", is_simulated=True)
        db.add(r)
        db.flush()
        _seed_location(db, r, loc, now)
    for j, (username, group, title, lang, fl) in enumerate(LINKED_USERS, start=1):
        u = db.scalar(select(User).where(User.username == username))
        if u is None or db.scalar(select(Recipient.id).where(Recipient.user_id == u.id)):
            continue
        r = Recipient(building_id=b.id, user_id=u.id, full_name=u.full_name or username,
                      phone=f"+770000009{j:02d}", email=None, floor_id=floors.get(fl), zone=f"Floor {fl}",
                      group=group, role_title=title, language=lang, channels=["sms", "push", "in_app"],
                      consent_status="GRANTED", consent_at=now, registration_status="REGISTERED", is_simulated=True)
        db.add(r)
        db.flush()
        db.add(LocationPermission(recipient_id=r.id, permission_status="UNKNOWN", source="browser"))
    log.info("Seeded %d simulated recipients", len(DEMO_RECIPIENTS) + len(LINKED_USERS))


def _seed_location(db: Session, r: Recipient, loc: str, now) -> None:
    if loc == "UNKNOWN":
        db.add(LocationPermission(recipient_id=r.id, permission_status="UNKNOWN", source="simulated"))
        return
    dist, cls = LOC_DISTANCE[loc]
    db.add(LocationPermission(recipient_id=r.id, permission_status="GRANTED", classification=cls, distance_m=dist,
                              accuracy_m=15.0, location_at=now - timedelta(minutes=2), source="simulated"))


def add_simulated_recipients(db: Session, b: Building) -> int:
    """Admin demo helper for buildings created through the designer: adds the default geofences (if missing)
    and a set of clearly SIMULATED recipients with fictional numbers (+7 700 bbb iiii) and simulated
    location states. Idempotent per recipient name. Returns the number of recipients created."""
    _seed_geofences(db, b)
    floor_rows = db.scalars(select(Floor).where(Floor.building_id == b.id).order_by(Floor.floor_number)).all()
    numbers = [f.floor_number for f in floor_rows]
    by_number = {f.floor_number: f.id for f in floor_rows}
    existing = set(db.scalars(select(Recipient.full_name).where(Recipient.building_id == b.id)))
    now, created = utcnow(), 0
    for i, (name, group, title, lang, fl, consent, channels, loc) in enumerate(DEMO_RECIPIENTS, start=1):
        if name in existing:
            continue
        fl_no = numbers[min(fl, len(numbers)) - 1] if numbers else None
        failing = name.startswith("Test - Failing")
        phone = f"+7700{b.id % 1000:03d}{99 if failing else i:04d}"  # ...0099 = simulated failure
        email = f"b{b.id}-recipient{i:02d}@example.invalid" if "email" in channels else None
        r = Recipient(building_id=b.id, full_name=name, phone=phone, email=email, floor_id=by_number.get(fl_no),
                      zone=f"Floor {fl_no}" if fl_no is not None else "", group=group, role_title=title, language=lang, channels=channels,
                      consent_status=consent, consent_at=now if consent == "GRANTED" else None,
                      registration_status="REGISTERED", is_simulated=True)
        db.add(r)
        db.flush()
        _seed_location(db, r, loc, now)
        created += 1
    return created


def run_advanced_seed(db: Session) -> None:
    b = demo_building(db)
    if b is None:
        return
    if not b.is_demo and b.latitude is None:
        b.is_demo = True
    if b.latitude is None:
        b.latitude, b.longitude = DEMO_LAT, DEMO_LON
    if b.processing_status != "PUBLISHED" and b.is_demo and not b.approved_at:
        b.processing_status, b.approval_status = "PUBLISHED", "APPROVED"
    if b.approved_at is None and b.approval_status == "APPROVED":
        b.approved_by, b.approved_at = "seed (demo design data)", utcnow()
    _seed_geometry(db, b)
    _seed_geofences(db, b)
    _seed_recipients(db, b)
    from app.notifications.alert_policy import get_policy

    get_policy(db, b.id)  # creates the default (conservative) policy
    db.flush()
