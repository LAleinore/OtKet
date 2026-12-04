"""Seed data for the default demonstration building (idempotent)."""
from __future__ import annotations

import logging
import random
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.models import Building, EventLog, Floor, Room, Sensor, SensorReading, SystemSetting, User, utcnow
from app.services.settings_service import DEFAULT_THRESHOLDS, THRESHOLDS_KEY
from app.simulation.profiles import baseline_for

log = logging.getLogger(__name__)

# Floor plan is 20 x 8 plan units. Corridor occupies y=3.4..4.8; staircase x=0..3.5 on the front row.
BUILDING_LAYOUT: list[dict] = [
    {
        "floor": 1,
        "name": "Ground Floor",
        "rooms": [
            ("Main Office", "office", (0, 0, 8, 3.4)),
            ("Meeting Room", "meeting", (8, 0, 6, 3.4)),
            ("Server Room", "server", (14, 0, 6, 3.4)),
            ("Reception", "reception", (3.5, 4.8, 9.5, 3.2)),
            ("Electrical Room", "electrical", (13, 4.8, 7, 3.2)),
        ],
    },
    {
        "floor": 2,
        "name": "Second Floor",
        "rooms": [
            ("Office A", "office", (0, 0, 6.5, 3.4)),
            ("Office B", "office", (6.5, 0, 6.5, 3.4)),
            ("Conference Room", "meeting", (13, 0, 7, 3.4)),
            ("Archive", "archive", (3.5, 4.8, 8, 3.2)),
            ("Technical Room", "technical", (11.5, 4.8, 8.5, 3.2)),
        ],
    },
    {
        "floor": 3,
        "name": "Third Floor",
        "rooms": [
            ("Executive Office", "office", (0, 0, 7, 3.4)),
            ("Open Workspace", "workspace", (7, 0, 9, 3.4)),
            ("Kitchen", "kitchen", (16, 0, 4, 3.4)),
            ("Storage Room", "storage", (3.5, 4.8, 7, 3.2)),
            ("Mechanical Room", "mechanical", (10.5, 4.8, 9.5, 3.2)),
        ],
    },
]


def seed_users(db: Session) -> None:
    if db.scalar(select(func.count(User.id))):
        return
    s = get_settings()
    db.add_all(
        [
            User(username="admin", email="admin@fireguard360.local", full_name="Demo Administrator",
                 password_hash=hash_password(s.seed_admin_password), role="ADMIN"),
            User(username="operator", email="operator@fireguard360.local", full_name="Safety Operator",
                 password_hash=hash_password(s.seed_operator_password), role="OPERATOR"),
            User(username="viewer", email="viewer@fireguard360.local", full_name="Read-only Viewer",
                 password_hash=hash_password(s.seed_viewer_password), role="VIEWER"),
        ]
    )
    log.info("Seeded demo users")


def seed_building(db: Session) -> None:
    if db.scalar(select(func.count(Building.id))):
        return
    b = Building(name="FireGuard Business Center", address="Demo Avenue 1, Kyzylorda, Kazakhstan",
                 floors_count=len(BUILDING_LAYOUT))
    db.add(b)
    db.flush()
    for fl in BUILDING_LAYOUT:
        floor = Floor(building_id=b.id, floor_number=fl["floor"], name=fl["name"])
        db.add(floor)
        db.flush()
        for idx, (name, rtype, (x, y, w, h)) in enumerate(fl["rooms"], start=1):
            code = f"F{fl['floor']}-R{idx:02d}"
            room = Room(floor_id=floor.id, code=code, name=name, room_type=rtype,
                        layout_x=x, layout_y=y, layout_w=w, layout_h=h)
            db.add(room)
            db.flush()
            db.add_all(
                [
                    Sensor(room_id=room.id, code=f"TMP-{code}", sensor_type="temperature", status="online"),
                    Sensor(room_id=room.id, code=f"SMK-{code}", sensor_type="smoke", status="online"),
                ]
            )
    db.add(EventLog(event_type="system", severity="INFO", is_simulated=False,
                    message="FireGuard Business Center registered with 3 floors, 15 rooms and 30 sensors."))
    log.info("Seeded demonstration building")


def seed_settings(db: Session) -> None:
    if db.get(SystemSetting, THRESHOLDS_KEY) is None:
        db.add(SystemSetting(key=THRESHOLDS_KEY, value=dict(DEFAULT_THRESHOLDS)))


def seed_history(db: Session, hours: int = 3, step_minutes: int = 2) -> None:
    """Backfill simulated normal-operation history so trend charts have context on first start."""
    if db.scalar(select(func.count(SensorReading.id))):
        return
    rng = random.Random(360)
    now = utcnow()
    sensors = db.scalars(select(Sensor)).all()
    rows = []
    for s in sensors:
        base_t, base_s = baseline_for(s.room.room_type)
        base = base_t if s.sensor_type == "temperature" else base_s
        value = base
        n = hours * 60 // step_minutes
        for i in range(n, 0, -1):
            ts = now - timedelta(minutes=i * step_minutes)
            # gentle daily-like drift + mean-reverting noise
            if s.sensor_type == "temperature":
                value += 0.25 * (base - value) + rng.gauss(0, 0.25)
                v = round(value, 2)
            else:
                value += 0.3 * (base - value) + rng.gauss(0, 0.004)
                v = round(max(0.0, value), 4)
            rows.append(SensorReading(sensor_id=s.id, value=v, timestamp=ts, is_simulated=True))
        s.last_value = rows[-1].value
        s.last_seen = rows[-1].timestamp
    db.add_all(rows)
    log.info("Backfilled %d simulated historical readings", len(rows))


def run_seed(db: Session) -> None:
    seed_users(db)
    seed_building(db)
    seed_settings(db)
    db.flush()
    seed_history(db)
    from app.database.seed_advanced import run_advanced_seed

    run_advanced_seed(db)
    db.commit()
