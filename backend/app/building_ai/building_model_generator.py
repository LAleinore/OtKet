"""Blueprint import orchestration and publishing of a verified building model.

Import:  file -> parse -> per-floor recognition -> draft BuildingObjects (AI_DETECTED) + sensor suggestions.
Publish: validation -> Room / Sensor rows for monitoring -> persisted evacuation graph -> PUBLISHED/APPROVED.
Nothing produced by recognition is routable or monitored until an administrator approves it.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.building_ai import sensor_placement
from app.building_ai.document_parser import InvalidDocument, UnsupportedFormat, parse_document
from app.building_ai.geometry_builder import analyze_drawing, centroid, polygon_area
from app.building_ai.validation import validate_building
from app.core.config import get_settings
from app.models import (AI_DETECTED, APPROVED, Building, BuildingBlueprint, BuildingObject, EventLog, Floor, Room,
                        Sensor, SensorPlacementRecommendation, utcnow)

log = logging.getLogger(__name__)

STAIR_GROUP_MATCH_M = 2.5
ISO_W, ISO_H = 20.0, 8.0   # plan size used by the isometric overview


class ImportError_(Exception):
    """Raised for files that cannot be accepted (size, type, corrupt)."""


def plain(v):
    """Deep-convert numpy scalars/arrays to JSON-serialisable Python types."""
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            return plain(v.tolist()) if getattr(v, "ndim", 0) else v.item()
        except (AttributeError, ValueError):
            return v
    return v


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name)[:80]
    return stem or "blueprint"


def _floor_dir(building_id: int) -> Path:
    d = Path(get_settings().upload_dir) / str(building_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _get_floor(db: Session, building: Building, number: int) -> Floor:
    fl = db.scalar(select(Floor).where(Floor.building_id == building.id, Floor.floor_number == number))
    if fl is None:
        fl = Floor(building_id=building.id, floor_number=number,
                   name="Ground Floor" if number == 1 else f"Floor {number}")
        db.add(fl)
        db.flush()
    return fl


def _clear_floor_drafts(db: Session, floor: Floor) -> None:
    db.execute(delete(SensorPlacementRecommendation).where(SensorPlacementRecommendation.floor_id == floor.id))
    db.execute(delete(BuildingObject).where(BuildingObject.floor_id == floor.id))


def _encode_png(image) -> bytes:
    import cv2

    img = image
    scale = min(1.0, 1600 / max(img.shape[:2]))
    if scale < 1:
        img = cv2.resize(img, (int(img.shape[1] * scale), int(img.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".png", img)[1].tobytes()


def _assign_stair_groups(db: Session, building: Building) -> None:
    """Stairs at (nearly) the same plan position on different floors form one stair group."""
    stairs = db.execute(select(BuildingObject, Floor.floor_number).join(Floor)
                        .where(Floor.building_id == building.id, BuildingObject.object_type == "stairs")).all()
    groups: list[tuple[str, tuple[float, float]]] = []
    for obj, _num in sorted(stairs, key=lambda t: t[1]):
        props = dict(obj.properties or {})
        if props.get("stair_group"):
            c = centroid(obj.geometry["coordinates"])
            if all(g != props["stair_group"] for g, _ in groups):
                groups.append((props["stair_group"], c))
            continue
        c = centroid(obj.geometry["coordinates"])
        match = next((g for g, gc in groups if math.dist(gc, c) <= STAIR_GROUP_MATCH_M), None)
        if match is None:
            match = chr(ord("A") + len(groups)) if len(groups) < 26 else f"S{len(groups) + 1}"
            groups.append((match, c))
        props["stair_group"] = match
        obj.properties = props


def _recommendations_for_floor(db: Session, floor: Floor) -> int:
    objs = db.scalars(select(BuildingObject).where(BuildingObject.floor_id == floor.id)).all()
    spaces = [{"object_id": o.id, "kind": o.object_type, "polygon": o.geometry["coordinates"],
               "name": (o.properties or {}).get("name", o.object_type),
               "room_type": (o.properties or {}).get("room_type"), "confidence": o.confidence,
               "occupiable": (o.properties or {}).get("occupiable", True)}
              for o in objs if o.object_type in ("room", "corridor", "stairs", "elevator")]
    exits = [{"xy": o.geometry["coordinates"], "name": (o.properties or {}).get("name", "Exit")}
             for o in objs if o.object_type == "exit"]
    recs = sensor_placement.recommend(spaces, exits, scale_assumed=floor.scale_source == "assumed")
    for r in plain(recs):
        db.add(SensorPlacementRecommendation(floor_id=floor.id, room_object_id=r["object_id"],
                                             sensor_type=r["sensor_type"], coordinates=r["coordinates"],
                                             reason=r["reason"], confidence=r["confidence"]))
    return len(recs)


def regenerate_recommendations(db: Session, building: Building) -> int:
    n = 0
    for fl in db.scalars(select(Floor).where(Floor.building_id == building.id)):
        db.execute(delete(SensorPlacementRecommendation).where(SensorPlacementRecommendation.floor_id == fl.id,
                                                               SensorPlacementRecommendation.approval_status != APPROVED))
        n += _recommendations_for_floor(db, fl)
    return n


PUBLISHED_STATES = ("PUBLISHED", "CHANGES_PENDING")


def is_routable(building: Building) -> bool:
    return building.approval_status == "APPROVED" and building.processing_status in PUBLISHED_STATES


def mark_modified(building: Building) -> None:
    """Edits never change what is published: routing and monitoring keep using the last approved, published
    model until the edited model passes validation and is published again."""
    if building.processing_status in PUBLISHED_STATES:
        building.processing_status = "CHANGES_PENDING"
    else:
        building.processing_status = "NEEDS_REVIEW"


def process_blueprint(db: Session, building: Building, filename: str, data: bytes, user: str,
                      assumed_width_m: float = 30.0, floor_number: int | None = None) -> BuildingBlueprint:
    s = get_settings()
    if not data:
        raise ImportError_("The uploaded file is empty.")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise ImportError_(f"File is larger than {s.max_upload_mb} MB.")
    digest = hashlib.sha256(data).hexdigest()
    folder = _floor_dir(building.id)
    stored = folder / f"{digest[:12]}_{_safe_name(filename)}"
    stored.write_bytes(data)
    bp = BuildingBlueprint(building_id=building.id, file_name=Path(filename).name[:255],
                           file_type=Path(filename).suffix.lower().lstrip(".")[:16] or "?",
                           storage_path=str(stored), sha256=digest, size_bytes=len(data),
                           processing_status="PROCESSING", uploaded_by=user, processing_log=[])
    db.add(bp)
    was_published = building.processing_status in PUBLISHED_STATES
    building.processing_status = "PROCESSING"
    db.flush()
    plog: list[dict] = []
    try:
        kind, drawings = parse_document(filename, data)
    except (UnsupportedFormat, InvalidDocument) as exc:
        bp.processing_status = "FAILED"
        bp.processing_log = [{"level": "error", "message": str(exc)}]
        # A rejected file changes no geometry: keep a published model's status as it is.
        if not was_published:
            building.processing_status = "FAILED" if not building.floors else "NEEDS_REVIEW"
        db.flush()
        return bp
    bp.file_type = kind
    plog.append({"level": "info", "message": f"{kind.upper()} parsed: {len(drawings)} drawing(s) found."})

    used = set()
    next_num = 1
    any_failed = False
    for i, d in enumerate(drawings):
        res = analyze_drawing(d, assumed_width_m=assumed_width_m)
        num = floor_number if (floor_number is not None and len(drawings) == 1) else res.floor_number
        if num is None or num in used:
            while next_num in used:
                next_num += 1
            num = next_num
            plog.append({"level": "warning", "message": f"Drawing {i + 1}: floor number not found in the drawing - "
                                                        f"assigned floor {num}. Correct it if needed."})
        used.add(num)
        fl = _get_floor(db, building, num)
        _clear_floor_drafts(db, fl)
        img_path = folder / f"floor_{fl.id}.png"
        if res.status == "FAILED":
            any_failed = True
            img_path.write_bytes(_encode_png(d.image))
            h, w = d.image.shape[:2]
            mpp = d.m_per_px or (assumed_width_m / max(1, w))
            fl.plan_width, fl.plan_height = round(w * mpp, 2), round(h * mpp, 2)
            fl.scale, fl.scale_source = mpp, "drawing" if d.m_per_px else "assumed"
            fl.plan_image_path = str(img_path)
            plog.append({"level": "error", "floor": num,
                         "message": "Automatic interpretation failed - draw this floor manually in the editor. "
                                    + " ".join(res.warnings)})
            continue
        img_path.write_bytes(res.image_png or b"")
        fl.plan_image_path = str(img_path)
        fl.plan_width, fl.plan_height = float(res.plan_width), float(res.plan_height)
        fl.scale, fl.scale_source = float(res.m_per_px or 0) or None, res.scale_source
        for o in plain(res.objects):
            db.add(BuildingObject(floor_id=fl.id, object_type=o["object_type"], geometry=o["geometry"],
                                  properties=o["properties"], confidence=o["confidence"],
                                  verification_status=AI_DETECTED, source="ai", updated_by=user))
        db.flush()
        plog.append({"level": "info", "floor": num, "stats": plain(res.stats),
                     "message": f"Floor {num}: {res.stats.get('room', 0)} room(s), {res.stats.get('corridor', 0)} "
                                f"corridor(s), {res.stats.get('stairs', 0)} stair(s), {res.stats.get('door', 0)} "
                                f"door(s), {res.stats.get('exit', 0)} exit(s) detected."})
        for w in res.warnings:
            plog.append({"level": "warning", "floor": num, "message": w})

    _assign_stair_groups(db, building)
    db.flush()
    for fl in db.scalars(select(Floor).where(Floor.building_id == building.id)):
        if fl.floor_number in used:
            _recommendations_for_floor(db, fl)
    building.floors_count = len(building.floors) if building.floors else len(used)
    db.flush()
    db.refresh(building)
    building.floors_count = len(building.floors)
    building.processing_status = "PUBLISHED" if was_published else "DRAFT"
    mark_modified(building)
    bp.processing_status = "NEEDS_MANUAL" if any_failed else "PROCESSED"
    plog.append({"level": "info", "message": "Draft model created. Every detected element must be reviewed and "
                                             "approved by an administrator before publishing."})
    bp.processing_log = plog
    db.add(EventLog(event_type="building_import", severity="INFO", is_simulated=False,
                    message=f"Blueprint '{bp.file_name}' imported for {building.name} by {user}: "
                            f"{len(used)} floor(s), status {bp.processing_status}."))
    db.flush()
    return bp


def approve_all(db: Session, building: Building, user: str, floor_id: int | None = None,
                include_recommendations: bool = True) -> int:
    q = select(BuildingObject).join(Floor).where(Floor.building_id == building.id,
                                                 BuildingObject.verification_status != APPROVED)
    if floor_id:
        q = q.where(BuildingObject.floor_id == floor_id)
    n = 0
    for o in db.scalars(q):
        o.verification_status = APPROVED
        o.updated_by = user
        n += 1
    if include_recommendations:
        rq = select(SensorPlacementRecommendation).join(Floor).where(
            Floor.building_id == building.id, SensorPlacementRecommendation.approval_status.in_(("PROPOSED", "MODIFIED")))
        if floor_id:
            rq = rq.where(SensorPlacementRecommendation.floor_id == floor_id)
        for r in db.scalars(rq):
            r.approval_status = APPROVED
    if n:
        mark_modified(building)
    db.flush()
    return n


def _room_code(bid: int, floor_number: int, idx: int) -> str:
    return f"B{bid}-F{floor_number}-R{idx:02d}"


def publish(db: Session, building: Building, user: str) -> dict:
    """Create monitoring rooms/sensors and the evacuation graph from the approved model."""
    from app.evacuation.service import rebuild_graph

    report = validate_building(db, building)
    if not report["ok"]:
        return {"published": False, **report}
    created_rooms = created_sensors = 0
    floors = db.scalars(select(Floor).where(Floor.building_id == building.id).order_by(Floor.floor_number)).all()
    for fl in floors:
        sx = ISO_W / max(fl.plan_width or ISO_W, 0.1)
        sy = ISO_H / max(fl.plan_height or ISO_H, 0.1)
        room_objs = db.scalars(select(BuildingObject).where(BuildingObject.floor_id == fl.id,
                                                            BuildingObject.object_type == "room")
                               .order_by(BuildingObject.id)).all()
        keep_ids = set()
        existing_codes = {r.code for r in fl.rooms}
        idx = 0
        for o in room_objs:
            props = o.properties or {}
            if not props.get("occupiable", True):
                continue
            pts = o.geometry["coordinates"]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            room = db.get(Room, o.room_id) if o.room_id else None
            if room is None:
                idx += 1
                code = _room_code(building.id, fl.floor_number, idx)
                while code in existing_codes or db.scalar(select(Room.id).where(Room.code == code)):
                    idx += 1
                    code = _room_code(building.id, fl.floor_number, idx)
                room = Room(floor_id=fl.id, code=code, name="", room_type="office")
                db.add(room)
                existing_codes.add(code)
                created_rooms += 1
            room.name = str(props.get("name") or "Room")[:64]
            room.room_type = str(props.get("room_type") or "office")[:32]
            room.layout_x, room.layout_y = round(min(xs) * sx, 3), round(min(ys) * sy, 3)
            room.layout_w = round(max(0.3, (max(xs) - min(xs)) * sx), 3)
            room.layout_h = round(max(0.3, (max(ys) - min(ys)) * sy), 3)
            room.polygon = pts
            room.area_m2 = round(polygon_area(pts), 2)
            room.recognition_confidence = o.confidence
            room.verification_status = APPROVED
            db.flush()
            o.room_id = room.id
            keep_ids.add(room.id)
            approved_types = set(db.scalars(select(SensorPlacementRecommendation.sensor_type).where(
                SensorPlacementRecommendation.room_object_id == o.id,
                SensorPlacementRecommendation.approval_status == APPROVED)))
            have = {s.sensor_type for s in db.scalars(select(Sensor).where(Sensor.room_id == room.id))}
            for st, prefix in (("temperature", "TMP"), ("smoke", "SMK")):
                if st in approved_types and st not in have:
                    db.add(Sensor(room_id=room.id, code=f"{prefix}-{room.code}", sensor_type=st, status="online"))
                    created_sensors += 1
            for r in db.scalars(select(SensorPlacementRecommendation).where(
                    SensorPlacementRecommendation.room_object_id == o.id)):
                r.room_id = room.id
        # rooms whose geometry was removed by the administrator
        for r in list(fl.rooms):
            if r.id not in keep_ids:
                db.delete(r)
    db.flush()
    g = rebuild_graph(db, building.id)
    building.processing_status = "PUBLISHED"
    building.approval_status = "APPROVED"
    building.approved_by = user
    building.approved_at = utcnow()
    building.floors_count = len(floors)
    db.add(EventLog(event_type="building_published", severity="INFO", is_simulated=False,
                    message=f"{building.name} published by {user}: {len(floors)} floor(s), "
                            f"{len(g.nodes)} evacuation nodes, {len(g.edges)} edges."))
    db.flush()
    # the caller commits and then calls engine.sync() so monitoring picks up the new rooms/sensors
    return {"published": True, "created_rooms": created_rooms, "created_sensors": created_sensors,
            "graph_nodes": len(g.nodes), "graph_edges": len(g.edges), **report}
