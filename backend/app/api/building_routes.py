"""AI Building Designer, building model editor, publishing and evacuation routing."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.building_ai import building_model_generator as gen
from app.building_ai.geometry_builder import validate_polygon
from app.building_ai.validation import validate_building
from app.core.config import get_settings
from app.core.security import read_access, require_role
from app.database.session import get_db
from app.evacuation import service as evac
from app.models import (APPROVED, MANUALLY_CORRECTED, OBJECT_TYPES, AuditLog, Building, BuildingBlueprint,
                        BuildingObject, Floor, Room, SensorPlacementRecommendation, User)
from app.services import incident_service as isvc
from app.services.audit_service import audit, audit_dict
from app.services.realtime import hub
from app.services.serializers import incident_dict
from app.simulation.engine import engine
from app.utils.time import iso

router = APIRouter(prefix="/api")


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _building(db: Session, building_id: int) -> Building:
    b = db.get(Building, building_id)
    if b is None:
        raise HTTPException(404, "Building not found")
    return b


def building_dict(db: Session, b: Building) -> dict:
    rooms = db.scalar(select(func.count(Room.id)).join(Floor).where(Floor.building_id == b.id)) or 0
    return {"id": b.id, "name": b.name, "address": b.address, "floors_count": b.floors_count,
            "latitude": b.latitude, "longitude": b.longitude, "processing_status": b.processing_status,
            "approval_status": b.approval_status, "approved_by": b.approved_by, "approved_at": iso(b.approved_at),
            "is_demo": b.is_demo, "monitored_rooms": rooms, "created_at": iso(b.created_at),
            "routable": gen.is_routable(b), "changes_pending": b.processing_status == "CHANGES_PENDING"}


def object_dict(o: BuildingObject) -> dict:
    return {"id": o.id, "floor_id": o.floor_id, "object_type": o.object_type, "geometry": o.geometry,
            "properties": o.properties or {}, "confidence": o.confidence, "verification_status": o.verification_status,
            "source": o.source, "room_id": o.room_id, "updated_at": iso(o.updated_at), "updated_by": o.updated_by}


def rec_dict(r: SensorPlacementRecommendation) -> dict:
    return {"id": r.id, "floor_id": r.floor_id, "room_object_id": r.room_object_id, "room_id": r.room_id,
            "sensor_type": r.sensor_type, "coordinates": r.coordinates, "reason": r.reason,
            "confidence": r.confidence, "approval_status": r.approval_status}


# ------------------------------------------------------------------ buildings
class BuildingCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    address: str = Field("", max_length=255)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)


class BuildingPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=128)
    address: str | None = Field(None, max_length=255)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)


@router.post("/buildings", tags=["building designer"], status_code=201)
def create_building(body: BuildingCreate, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_role("ADMIN"))):
    b = Building(name=body.name.strip(), address=body.address.strip(), latitude=body.latitude,
                 longitude=body.longitude, floors_count=0, processing_status="DRAFT", approval_status="PENDING",
                 is_demo=False)
    db.add(b)
    db.flush()
    audit(db, user, "building.create", "building", b.id, {"name": b.name}, _ip(request))
    db.commit()
    return building_dict(db, b)


@router.patch("/buildings/{building_id}", tags=["building designer"])
def patch_building(building_id: int, body: BuildingPatch, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_role("ADMIN"))):
    b = _building(db, building_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(b, k, v.strip() if isinstance(v, str) else v)
    audit(db, user, "building.update", "building", b.id, changes, _ip(request))
    db.commit()
    return building_dict(db, b)


@router.delete("/buildings/{building_id}", tags=["building designer"])
def delete_building(building_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_role("ADMIN"))):
    """Delete an imported building (e.g. a rehearsal import). The demo building and buildings with
    incident history cannot be deleted, so the safety record is never lost."""
    from app.models import Incident

    b = _building(db, building_id)
    if b.is_demo:
        raise HTTPException(409, "The demonstration building cannot be deleted.")
    incidents = db.scalar(select(func.count(Incident.id)).join(Room, Incident.room_id == Room.id)
                          .join(Floor, Room.floor_id == Floor.id).where(Floor.building_id == b.id)) or 0
    if incidents:
        raise HTTPException(409, f"This building has {incidents} incident record(s) and cannot be deleted.")
    name = b.name
    db.delete(b)
    audit(db, user, "building.delete", "building", building_id, {"name": name}, _ip(request))
    db.commit()
    import shutil

    shutil.rmtree(Path(get_settings().upload_dir) / str(building_id), ignore_errors=True)  # stored drawings
    engine.sync()
    hub.publish(engine.snapshot_message())
    return {"deleted": building_id}


@router.get("/buildings/{building_id}/blueprints", tags=["building designer"])
def list_blueprints(building_id: int, db: Session = Depends(get_db), _: User = Depends(require_role("OPERATOR"))):
    _building(db, building_id)
    rows = db.scalars(select(BuildingBlueprint).where(BuildingBlueprint.building_id == building_id)
                      .order_by(BuildingBlueprint.id.desc())).all()
    return [{"id": r.id, "file_name": r.file_name, "file_type": r.file_type, "size_bytes": r.size_bytes,
             "sha256": r.sha256, "processing_status": r.processing_status, "processing_log": r.processing_log,
             "uploaded_by": r.uploaded_by, "uploaded_at": iso(r.uploaded_at)} for r in rows]


def _import_response(db: Session, b: Building, bp: BuildingBlueprint) -> dict:
    return {"blueprint": {"id": bp.id, "file_name": bp.file_name, "file_type": bp.file_type,
                          "processing_status": bp.processing_status, "processing_log": bp.processing_log},
            "building": building_dict(db, b)}


@router.post("/buildings/{building_id}/blueprints", tags=["building designer"])
def upload_blueprint(building_id: int, request: Request, file: UploadFile = File(...),
                     assumed_width_m: float = Form(30.0, gt=2, le=500), floor_number: int | None = Form(None),
                     db: Session = Depends(get_db), user: User = Depends(require_role("ADMIN"))):
    b = _building(db, building_id)
    if b.is_demo:
        raise HTTPException(409, "The demo building's geometry is fixed - create a new building to import a plan.")
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {get_settings().max_upload_mb} MB")
    try:
        bp = gen.process_blueprint(db, b, file.filename or "upload", data, user.username, assumed_width_m,
                                   floor_number)
    except gen.ImportError_ as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(db, user, "blueprint.upload", "building", b.id,
          {"file": bp.file_name, "type": bp.file_type, "sha256": bp.sha256, "status": bp.processing_status},
          _ip(request))
    db.commit()
    return _import_response(db, b, bp)


class SampleRequest(BaseModel):
    kind: Literal["pdf", "png", "dxf", "svg"] = "pdf"


@router.post("/buildings/{building_id}/blueprints/sample", tags=["building designer"])
def import_sample(building_id: int, body: SampleRequest, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_role("ADMIN"))):
    """Import a generated sample drawing (synthetic office plan) - for demonstrations."""
    from app.building_ai import samples

    b = _building(db, building_id)
    if b.is_demo:
        raise HTTPException(409, "Create a new building to import a sample plan.")
    makers = {"pdf": (samples.make_pdf, "sample_office_plan.pdf"), "png": (samples.make_png, "sample_scan_floor1.png"),
              "dxf": (samples.make_dxf, "sample_office_plan.dxf"), "svg": (samples.make_svg, "sample_floor1.svg")}
    fn, name = makers[body.kind]
    bp = gen.process_blueprint(db, b, name, fn(), user.username)
    audit(db, user, "blueprint.sample", "building", b.id, {"kind": body.kind}, _ip(request))
    db.commit()
    return _import_response(db, b, bp)


@router.get("/buildings/{building_id}/model", tags=["building designer"])
def building_model(building_id: int, include_walls: bool = True, db: Session = Depends(get_db),
                   _=Depends(read_access)):
    b = _building(db, building_id)
    floors = db.scalars(select(Floor).where(Floor.building_id == b.id).order_by(Floor.floor_number)).all()
    out = []
    counts = {"AI_DETECTED": 0, "MANUALLY_CORRECTED": 0, "APPROVED": 0}
    for fl in floors:
        q = select(BuildingObject).where(BuildingObject.floor_id == fl.id).order_by(BuildingObject.id)
        if not include_walls:
            q = q.where(BuildingObject.object_type != "wall")
        objs = db.scalars(q).all()
        for o in objs:
            if o.object_type != "wall":
                counts[o.verification_status] = counts.get(o.verification_status, 0) + 1
        recs = db.scalars(select(SensorPlacementRecommendation).where(SensorPlacementRecommendation.floor_id == fl.id)
                          .order_by(SensorPlacementRecommendation.id)).all()
        out.append({"id": fl.id, "floor_number": fl.floor_number, "name": fl.name, "plan_width": fl.plan_width,
                    "plan_height": fl.plan_height, "has_image": bool(fl.plan_image_path and
                                                                     Path(fl.plan_image_path).exists()),
                    "scale_m_per_px": fl.scale, "scale_source": fl.scale_source, "height_m": fl.height_m,
                    "coordinate_system": fl.coordinate_system,
                    "objects": [object_dict(o) for o in objs], "recommendations": [rec_dict(r) for r in recs]})
    return {"building": building_dict(db, b), "floors": out, "verification_counts": counts,
            "notice": "Geometry detected by AI is a draft. It must be reviewed and approved by an administrator; "
                      "it is not a certified survey of the building."}


@router.get("/floors/{floor_id}/plan-image", tags=["building designer"])
def floor_image(floor_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    fl = db.get(Floor, floor_id)
    if fl is None or not fl.plan_image_path:
        raise HTTPException(404, "No plan image for this floor")
    p = Path(fl.plan_image_path).resolve()
    root = Path(get_settings().upload_dir).resolve()
    if root not in p.parents or not p.is_file():
        raise HTTPException(404, "No plan image for this floor")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


class FloorPatch(BaseModel):
    floor_number: int | None = Field(None, ge=-5, le=200)
    name: str | None = Field(None, min_length=1, max_length=64)
    height_m: float | None = Field(None, gt=1.5, le=20)
    real_width_m: float | None = Field(None, gt=1, le=2000, description="Rescale: true width of the drawing in m")


@router.patch("/floors/{floor_id}", tags=["building designer"])
def patch_floor(floor_id: int, body: FloorPatch, request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_role("ADMIN"))):
    fl = db.get(Floor, floor_id)
    if fl is None:
        raise HTTPException(404, "Floor not found")
    b = fl.building
    if body.floor_number is not None and body.floor_number != fl.floor_number:
        if db.scalar(select(Floor.id).where(Floor.building_id == b.id, Floor.floor_number == body.floor_number)):
            raise HTTPException(409, f"Floor {body.floor_number} already exists")
        fl.floor_number = body.floor_number
    if body.name is not None:
        fl.name = body.name.strip()
    if body.height_m is not None:
        fl.height_m = body.height_m
    if body.real_width_m is not None:
        f = body.real_width_m / max(fl.plan_width, 0.01)

        def sc(c):
            return [sc(x) for x in c] if c and isinstance(c[0], list) else [round(c[0] * f, 3), round(c[1] * f, 3)]

        for o in db.scalars(select(BuildingObject).where(BuildingObject.floor_id == fl.id)):
            o.geometry = {**o.geometry, "coordinates": sc(o.geometry["coordinates"])}
        for r in db.scalars(select(SensorPlacementRecommendation).where(SensorPlacementRecommendation.floor_id == fl.id)):
            r.coordinates = sc(r.coordinates)
        fl.plan_width, fl.plan_height = round(fl.plan_width * f, 2), round(fl.plan_height * f, 2)
        fl.scale = (fl.scale or 1) * f
        fl.scale_source = "admin"
    gen.mark_modified(b)
    audit(db, user, "floor.update", "floor", fl.id, body.model_dump(exclude_none=True), _ip(request))
    db.commit()
    return {"id": fl.id, "floor_number": fl.floor_number, "name": fl.name, "plan_width": fl.plan_width,
            "plan_height": fl.plan_height, "scale_source": fl.scale_source, "height_m": fl.height_m}


class ObjectIn(BaseModel):
    object_type: str
    geometry: dict
    properties: dict = Field(default_factory=dict)


class ObjectPatch(BaseModel):
    object_type: str | None = None
    geometry: dict | None = None
    properties: dict | None = None
    verification_status: Literal["MANUALLY_CORRECTED", "APPROVED"] | None = None


def _check_geometry(object_type: str, geometry: dict) -> dict:
    if object_type not in OBJECT_TYPES:
        raise HTTPException(422, f"Unknown object type '{object_type}'")
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    try:
        if object_type in ("room", "corridor", "stairs", "elevator"):
            if gtype != "Polygon":
                raise ValueError("needs a Polygon")
            pts = [[float(x), float(y)] for x, y in coords]
            ok, why = validate_polygon(pts)
            if not ok:
                raise ValueError(why)
            return {"type": "Polygon", "coordinates": [[round(x, 3), round(y, 3)] for x, y in pts]}
        if object_type in ("door", "exit", "label", "window"):
            if gtype != "Point":
                raise ValueError("needs a Point")
            return {"type": "Point", "coordinates": [round(float(coords[0]), 3), round(float(coords[1]), 3)]}
        if gtype != "LineString" or len(coords) < 2:
            raise ValueError("needs a LineString")
        return {"type": "LineString", "coordinates": [[round(float(x), 3), round(float(y), 3)] for x, y in coords]}
    except (TypeError, ValueError, IndexError) as exc:
        raise HTTPException(422, f"Invalid geometry for {object_type}: {exc}") from exc


def _clean_props(p: dict) -> dict:
    out = {}
    for k in ("name", "room_type", "stair_group", "occupiable", "width_m", "label_missing", "horizontal", "notes"):
        if k in p:
            v = p[k]
            out[k] = v[:64] if isinstance(v, str) else v
    return out


@router.post("/floors/{floor_id}/objects", tags=["building designer"], status_code=201)
def add_object(floor_id: int, body: ObjectIn, request: Request, db: Session = Depends(get_db),
               user: User = Depends(require_role("ADMIN"))):
    fl = db.get(Floor, floor_id)
    if fl is None:
        raise HTTPException(404, "Floor not found")
    geom = _check_geometry(body.object_type, body.geometry)
    o = BuildingObject(floor_id=fl.id, object_type=body.object_type, geometry=geom,
                       properties=_clean_props(body.properties), confidence=None,
                       verification_status=MANUALLY_CORRECTED, source="manual", updated_by=user.username)
    db.add(o)
    gen.mark_modified(fl.building)
    db.flush()
    audit(db, user, "object.create", "building_object", o.id, {"type": o.object_type, "floor": fl.floor_number},
          _ip(request))
    db.commit()
    return object_dict(o)


@router.patch("/objects/{object_id}", tags=["building designer"])
def patch_object(object_id: int, body: ObjectPatch, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_role("ADMIN"))):
    o = db.get(BuildingObject, object_id)
    if o is None:
        raise HTTPException(404, "Object not found")
    fl = db.get(Floor, o.floor_id)
    changed = {}
    if body.object_type is not None or body.geometry is not None:
        t = body.object_type or o.object_type
        o.geometry = _check_geometry(t, body.geometry or o.geometry)
        o.object_type = t
        changed["geometry"] = True
    if body.properties is not None:
        props = dict(o.properties or {})
        props.update(_clean_props(body.properties))
        if "name" in body.properties:
            props["label_missing"] = False
        o.properties = props
        changed["properties"] = _clean_props(body.properties)
    if changed:
        o.verification_status = MANUALLY_CORRECTED
    if body.verification_status:
        o.verification_status = body.verification_status
    o.updated_by = user.username
    gen.mark_modified(fl.building)
    audit(db, user, "object.update", "building_object", o.id,
          {**changed, "status": o.verification_status}, _ip(request))
    db.commit()
    return object_dict(o)


@router.post("/objects/{object_id}/approve", tags=["building designer"])
def approve_object(object_id: int, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_role("ADMIN"))):
    o = db.get(BuildingObject, object_id)
    if o is None:
        raise HTTPException(404, "Object not found")
    o.verification_status, o.updated_by = APPROVED, user.username
    gen.mark_modified(db.get(Floor, o.floor_id).building)
    audit(db, user, "object.approve", "building_object", o.id, {}, _ip(request))
    db.commit()
    return object_dict(o)


@router.delete("/objects/{object_id}", tags=["building designer"])
def delete_object(object_id: int, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_role("ADMIN"))):
    o = db.get(BuildingObject, object_id)
    if o is None:
        raise HTTPException(404, "Object not found")
    b = db.get(Floor, o.floor_id).building
    if b.is_demo:
        raise HTTPException(409, "The demo building's geometry is fixed.")
    audit(db, user, "object.delete", "building_object", o.id, {"type": o.object_type,
                                                                "name": (o.properties or {}).get("name")}, _ip(request))
    db.delete(o)
    gen.mark_modified(b)
    db.commit()
    return {"deleted": object_id}


class ApproveAll(BaseModel):
    floor_id: int | None = None
    include_recommendations: bool = True
    confirm: bool = False


@router.post("/buildings/{building_id}/approve-all", tags=["building designer"])
def approve_all(building_id: int, body: ApproveAll, request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_role("ADMIN"))):
    if not body.confirm:
        raise HTTPException(422, "Confirm that you reviewed the floor plan(s) before approving all elements.")
    b = _building(db, building_id)
    n = gen.approve_all(db, b, user.username, body.floor_id, body.include_recommendations)
    audit(db, user, "objects.approve_all", "building", b.id, {"floor_id": body.floor_id, "approved": n}, _ip(request))
    db.commit()
    return {"approved": n, "building": building_dict(db, b)}


class RecPatch(BaseModel):
    approval_status: Literal["PROPOSED", "MODIFIED", "APPROVED", "REJECTED"] | None = None
    coordinates: list[float] | None = Field(None, min_length=2, max_length=2)
    sensor_type: Literal["smoke", "temperature", "manual_call_point", "sounder", "heat"] | None = None


@router.patch("/recommendations/{rec_id}", tags=["building designer"])
def patch_recommendation(rec_id: int, body: RecPatch, request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_role("ADMIN"))):
    r = db.get(SensorPlacementRecommendation, rec_id)
    if r is None:
        raise HTTPException(404, "Recommendation not found")
    if body.coordinates is not None:
        r.coordinates = [round(body.coordinates[0], 2), round(body.coordinates[1], 2)]
        r.approval_status = "MODIFIED"
    if body.sensor_type is not None:
        r.sensor_type = body.sensor_type
        r.approval_status = "MODIFIED"
    if body.approval_status is not None:
        r.approval_status = body.approval_status
    audit(db, user, "recommendation.update", "sensor_recommendation", r.id,
          body.model_dump(exclude_none=True), _ip(request))
    db.commit()
    return rec_dict(r)


@router.post("/buildings/{building_id}/recommendations/regenerate", tags=["building designer"])
def regenerate_recs(building_id: int, db: Session = Depends(get_db), user: User = Depends(require_role("ADMIN"))):
    b = _building(db, building_id)
    n = gen.regenerate_recommendations(db, b)
    audit(db, user, "recommendations.regenerate", "building", b.id, {"created": n})
    db.commit()
    return {"created": n}


@router.get("/buildings/{building_id}/validation", tags=["building designer"])
def validation(building_id: int, db: Session = Depends(get_db), _: User = Depends(require_role("OPERATOR"))):
    return validate_building(db, _building(db, building_id))


class PublishRequest(BaseModel):
    confirm: bool = False


@router.post("/buildings/{building_id}/publish", tags=["building designer"])
def publish(building_id: int, body: PublishRequest, request: Request, db: Session = Depends(get_db),
            user: User = Depends(require_role("ADMIN"))):
    if not body.confirm:
        raise HTTPException(422, "Publishing requires explicit confirmation by an administrator.")
    b = _building(db, building_id)
    res = gen.publish(db, b, user.username)
    if not res["published"]:
        db.rollback()
        raise HTTPException(409, {"message": "Validation failed - the model cannot be published yet.",
                                  "errors": res["errors"], "warnings": res["warnings"]})
    audit(db, user, "building.publish", "building", b.id,
          {k: res[k] for k in ("created_rooms", "created_sensors", "graph_nodes", "graph_edges")}, _ip(request))
    db.commit()
    res["engine"] = engine.sync()
    hub.publish(engine.snapshot_message())
    res["building"] = building_dict(db, b)
    return res


# ------------------------------------------------------------------ evacuation
@router.get("/buildings/{building_id}/evacuation", tags=["evacuation"])
def evacuation_overview(building_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    b = _building(db, building_id)
    if not gen.is_routable(b):
        return {"building": building_dict(db, b), "available": False,
                "message": "Evacuation routing is available only for an approved, published building model.",
                "nodes": [], "edges": [], "exits": [], "danger_rooms": [], "caution_rooms": []}
    plan = evac.evacuation_plan(db, b.id)
    return {"building": building_dict(db, b), "available": True, **plan,
            "legend": {"OPEN": "approved passage, no known hazard (not a safety certification)",
                       "CAUTION": "unconfirmed warning nearby - use only if no alternative",
                       "BLOCKED": "confirmed hazard or closed by an operator - do not use"}}


@router.get("/buildings/{building_id}/evacuation/route", tags=["evacuation"])
def evacuation_route(building_id: int, room_id: int, algorithm: Literal["astar", "dijkstra"] = "astar",
                     accessible: bool = False, compare: bool = False, db: Session = Depends(get_db),
                     _=Depends(read_access)):
    _building(db, building_id)
    room = db.get(Room, room_id)
    if room is None or room.floor.building_id != building_id:
        raise HTTPException(404, "Room not found in this building")
    res = evac.plan_route(db, building_id, room_id, algorithm, accessible)
    if compare and res.get("status") == "OK":
        other = "dijkstra" if algorithm == "astar" else "astar"
        o = evac.plan_route(db, building_id, room_id, other, accessible)
        if o.get("status") == "OK":
            res["comparison"] = {algorithm: {"distance_m": res["primary"]["distance_m"],
                                             "expanded_nodes": res["primary"]["expanded_nodes"]},
                                 other: {"distance_m": o["primary"]["distance_m"],
                                         "expanded_nodes": o["primary"]["expanded_nodes"]}}
    return res


class SpaceStatus(BaseModel):
    object_id: int
    status: Literal["OPEN", "CAUTION", "BLOCKED"]
    reason: str = Field("", max_length=200)


@router.post("/buildings/{building_id}/evacuation/space-status", tags=["evacuation"])
def set_space_status(building_id: int, body: SpaceStatus, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(require_role("OPERATOR"))):
    _building(db, building_id)
    o = db.get(BuildingObject, body.object_id)
    if o is None or db.get(Floor, o.floor_id).building_id != building_id:
        raise HTTPException(404, "Space not found in this building")
    if o.object_type not in ("room", "corridor", "stairs"):
        raise HTTPException(422, "Only rooms, corridors and stairs can be blocked")
    reason = body.reason.strip() or ("Closed by operator" if body.status == "BLOCKED" else "")
    evac.set_space_status(db, building_id, o.id, body.status, f"{reason} ({user.username})" if reason else "",
                          user.username)
    name = (o.properties or {}).get("name", o.object_type)
    ob = isvc.Outbox()
    isvc.log_event(db, ob, "evacuation_route_change",
                   f"{name} marked {body.status} by {user.username}" + (f": {body.reason}" if body.reason else "")
                   + " - evacuation routes recalculated.", "WARNING" if body.status != "OPEN" else "INFO",
                   o.room_id, is_simulated=False)
    audit(db, user, "evacuation.space_status", "building_object", o.id, body.model_dump(), _ip(request))
    db.commit()
    for m in ob.messages({}):
        hub.publish(m)
    hub.publish({"type": "evacuation_changed", "building_id": building_id})
    return {"object_id": o.id, "status": body.status}


@router.post("/buildings/{building_id}/evacuation/rebuild", tags=["evacuation"])
def rebuild(building_id: int, db: Session = Depends(get_db), user: User = Depends(require_role("ADMIN"))):
    b = _building(db, building_id)
    if b.processing_status != "PUBLISHED":
        raise HTTPException(409, "Only a published model without pending changes can be rebuilt - publish first.")
    g = evac.rebuild_graph(db, b.id)
    audit(db, user, "evacuation.rebuild", "building", b.id, {"nodes": len(g.nodes), "edges": len(g.edges)})
    db.commit()
    return {"nodes": len(g.nodes), "edges": len(g.edges), "issues": g.issues}


# ------------------------------------------------------------------ incident verification + audit
@router.post("/incidents/{incident_id}/verify", tags=["incidents"])
def verify_incident(incident_id: int, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_role("OPERATOR"))):
    inc, ob = isvc.verify(db, incident_id, user)
    audit(db, user, "incident.verify", "incident", inc.id, {}, _ip(request))
    db.commit()
    for m in ob.messages({inc.room_id: inc.room.name}):
        hub.publish(m)
    return incident_dict(inc)


@router.get("/audit", tags=["settings"])
def audit_log(limit: int = Query(200, ge=1, le=2000), action: str | None = None, db: Session = Depends(get_db),
              _: User = Depends(require_role("ADMIN"))):
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if action:
        q = q.where(AuditLog.action.like(f"{action}%"))
    return [audit_dict(a) for a in db.scalars(q)]
