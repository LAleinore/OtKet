"""Checks a building model must pass before it can be published as an approved evacuation model."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.building_ai.geometry_builder import validate_polygon
from app.evacuation.graph import build_graph, connected_floors
from app.evacuation.routing import dijkstra
from app.evacuation.service import floor_geoms
from app.models import (APPROVED, Building, BuildingObject, Floor, SensorPlacementRecommendation)

EVAC_TYPES = ("room", "corridor", "stairs", "door", "exit", "elevator")


def validate_building(db: Session, building: Building) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    floors = db.scalars(select(Floor).where(Floor.building_id == building.id).order_by(Floor.floor_number)).all()
    if not floors:
        return {"ok": False, "errors": ["The building has no floors."], "warnings": [], "stats": {}}
    nums = [f.floor_number for f in floors]
    if len(set(nums)) != len(nums):
        errors.append("Duplicate floor numbers - correct the floor numbering.")

    unverified = 0
    stats = {"rooms": 0, "exits": 0, "doors": 0, "stairs": 0}
    for fl in floors:
        objs = db.scalars(select(BuildingObject).where(BuildingObject.floor_id == fl.id)).all()
        rooms = [o for o in objs if o.object_type == "room"]
        if not rooms:
            errors.append(f"Floor {fl.floor_number} has no rooms.")
        for o in objs:
            if o.object_type in EVAC_TYPES and o.verification_status != APPROVED:
                unverified += 1
            if o.object_type in ("room", "corridor", "stairs", "elevator"):
                ok, why = validate_polygon(o.geometry.get("coordinates"))
                if not ok:
                    errors.append(f"Floor {fl.floor_number}: {o.properties.get('name', o.object_type)} - {why}.")
            if o.object_type == "room" and (o.properties or {}).get("label_missing") and \
                    (o.properties or {}).get("name", "").startswith("Room "):
                warnings.append(f"Floor {fl.floor_number}: '{o.properties['name']}' still has a generic name.")
        stats["doors"] += sum(1 for o in objs if o.object_type == "door")
        stats["stairs"] += sum(1 for o in objs if o.object_type == "stairs")
        stats["rooms"] += len(rooms)
        if fl.scale_source == "assumed":
            warnings.append(f"Floor {fl.floor_number}: drawing scale was assumed - route distances are approximate.")
    if unverified:
        errors.append(f"{unverified} architectural object(s) are not approved yet. Review and approve every "
                      "room, corridor, door, stair and exit before publishing.")

    # evacuation graph on approved geometry
    g = build_graph(floor_geoms(db, building.id, approved_only=True))
    warnings += g.issues[:20]
    exits = set(g.exits)
    if not exits:
        errors.append("No approved emergency exit - at least one exit is required.")
    pairs = connected_floors(g)
    for a, b in zip(sorted(set(nums)), sorted(set(nums))[1:]):
        if (a, b) not in pairs:
            errors.append(f"Floor {b} has no approved stair connection to floor {a} "
                          "(stairs must share the same stair group on both floors).")
    unreachable = []
    if exits:
        for k, n in g.nodes.items():
            if n.node_type == "room" and not dijkstra(g, k, exits, lambda ek: g.edges[ek].distance).found:
                unreachable.append(f"{n.label} (floor {n.floor_number})")
    if unreachable:
        errors.append("No route to an exit from: " + ", ".join(unreachable[:12]) +
                      (" ..." if len(unreachable) > 12 else "") + ". Add/approve doors or mark non-occupiable spaces.")

    pending = db.scalar(select(SensorPlacementRecommendation.id).join(Floor)
                        .where(Floor.building_id == building.id,
                               SensorPlacementRecommendation.approval_status.in_(("PROPOSED", "MODIFIED"))).limit(1))
    if pending:
        warnings.append("Some sensor placement suggestions are still pending review.")
    room_objs = db.scalars(select(BuildingObject).join(Floor).where(Floor.building_id == building.id,
                                                                     BuildingObject.object_type == "room")).all()
    approved = db.execute(select(SensorPlacementRecommendation.room_object_id, SensorPlacementRecommendation.sensor_type)
                          .join(Floor).where(Floor.building_id == building.id,
                                             SensorPlacementRecommendation.approval_status == "APPROVED")).all()
    have = {(r, t) for r, t in approved}
    unmonitored = [o.properties.get("name") for o in room_objs if (o.properties or {}).get("occupiable", True)
                   and not ((o.id, "smoke") in have and (o.id, "temperature") in have)]
    if unmonitored:
        warnings.append(f"{len(unmonitored)} room(s) have no approved smoke + temperature sensor and will show "
                        "as not monitored: " + ", ".join(map(str, unmonitored[:8])))
    stats.update({"graph_nodes": len(g.nodes), "graph_edges": len(g.edges), "unverified": unverified,
                  "exits": len(exits)})
    return {"ok": not errors, "errors": errors, "warnings": warnings, "stats": stats}
