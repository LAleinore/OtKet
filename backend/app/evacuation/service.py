"""Evacuation service: geometry -> graph (persisted), live hazard overlay, route planning.

Safety rules:
* Only APPROVED geometry of a PUBLISHED building is routable.
* Areas become BLOCKED only for *confirmed* hazards (rule-engine-confirmed or operator-verified
  emergencies) or operator blocks. Unconfirmed AI/sensor warnings only add CAUTION.
* A passage with no known hazard is reported as OPEN - never as "certified safe".
"""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.evacuation.graph import Edge, FloorGeom, Graph, Node, build_graph
from app.evacuation.routing import PathResult, astar, dijkstra
from app.models import (APPROVED, Building, BuildingObject, EvacuationEdge, EvacuationNode, Floor, Incident,
                        Room, SystemSetting, utcnow)

WALK_SPEED_MS = 1.2
STAIR_SPEED_MS = 0.6
CAUTION_FACTOR = 3.0
OPEN_INCIDENT = ("ACTIVE", "ACKNOWLEDGED")


def _space_status_key(building_id: int) -> str:
    return f"evac_space_status:{building_id}"


def space_statuses(db: Session, building_id: int) -> dict[str, dict]:
    row = db.get(SystemSetting, _space_status_key(building_id))
    return dict(row.value) if row else {}


def set_space_status(db: Session, building_id: int, object_id: int, status: str, reason: str, user: str) -> None:
    key = _space_status_key(building_id)
    row = db.get(SystemSetting, key)
    data = dict(row.value) if row else {}
    if status == "OPEN":
        data.pop(str(object_id), None)
    else:
        data[str(object_id)] = {"status": status, "reason": reason, "by": user, "at": utcnow().isoformat()}
    if row:
        row.value = data
        row.updated_at = utcnow()
    else:
        db.add(SystemSetting(key=key, value=data))
    for e in db.scalars(select(EvacuationEdge).where(EvacuationEdge.building_id == building_id,
                                                     EvacuationEdge.space_object_id == object_id)):
        e.safety_status, e.status_reason = status, reason


# ------------------------------------------------------------------ geometry -> graph
def floor_geoms(db: Session, building_id: int, approved_only: bool = True) -> list[FloorGeom]:
    floors = db.scalars(select(Floor).where(Floor.building_id == building_id).order_by(Floor.floor_number)).all()
    out = []
    for fl in floors:
        q = select(BuildingObject).where(BuildingObject.floor_id == fl.id,
                                         BuildingObject.object_type.in_(("room", "corridor", "stairs", "door", "exit")))
        if approved_only:
            q = q.where(BuildingObject.verification_status == APPROVED)
        objs = db.scalars(q).all()
        spaces, doors, exits = [], [], []
        for o in objs:
            p = o.properties or {}
            if o.object_type in ("room", "corridor", "stairs"):
                spaces.append({"id": o.id, "kind": o.object_type, "polygon": o.geometry["coordinates"],
                               "name": p.get("name", o.object_type), "room_id": o.room_id,
                               "stair_group": p.get("stair_group"), "occupiable": p.get("occupiable", True)})
            elif o.object_type == "door":
                doors.append({"id": o.id, "xy": o.geometry["coordinates"]})
            else:
                exits.append({"id": o.id, "xy": o.geometry["coordinates"], "name": p.get("name", "Exit")})
        out.append(FloorGeom(fl.id, fl.floor_number, fl.height_m or 3.5, spaces, doors, exits))
    return out


def rebuild_graph(db: Session, building_id: int) -> Graph:
    g = build_graph(floor_geoms(db, building_id))
    db.execute(delete(EvacuationEdge).where(EvacuationEdge.building_id == building_id))
    db.execute(delete(EvacuationNode).where(EvacuationNode.building_id == building_id))
    manual = space_statuses(db, building_id)
    ids: dict[str, int] = {}
    for n in g.nodes.values():
        row = EvacuationNode(building_id=building_id, floor_id=n.floor_id, node_type=n.node_type,
                             coordinates=[round(n.xy[0], 3), round(n.xy[1], 3)], object_id=n.object_id,
                             room_id=n.room_id, label=n.label[:128])
        db.add(row)
        db.flush()
        ids[n.key] = row.id
    for e in g.edges.values():
        m = manual.get(str(e.space_object_id)) if e.space_object_id else None
        db.add(EvacuationEdge(building_id=building_id, start_node_id=ids[e.a], end_node_id=ids[e.b],
                              distance=e.distance, accessibility=e.accessible, available=True,
                              floor_connection=e.floor_connection, space_object_id=e.space_object_id,
                              room_id=e.room_id, safety_status=m["status"] if m else "OPEN",
                              status_reason=m["reason"] if m else ""))
    db.flush()
    return g


def load_graph(db: Session, building_id: int) -> Graph:
    g = Graph()
    fl_num = dict(db.execute(select(Floor.id, Floor.floor_number).where(Floor.building_id == building_id)).all())
    for n in db.scalars(select(EvacuationNode).where(EvacuationNode.building_id == building_id)):
        g.add_node(Node(str(n.id), n.floor_id, fl_num.get(n.floor_id, 0), n.node_type, tuple(n.coordinates),
                        n.label, n.object_id, n.room_id, n.id))
    for e in db.scalars(select(EvacuationEdge).where(EvacuationEdge.building_id == building_id)):
        if not e.available:
            continue
        g.add_edge(Edge(str(e.id), str(e.start_node_id), str(e.end_node_id), e.distance, e.accessibility,
                        e.floor_connection, e.space_object_id, e.room_id, e.safety_status, e.status_reason, e.id))
    return g


# ------------------------------------------------------------------ hazards
def hazards(db: Session, building_id: int) -> dict:
    from app.simulation.engine import engine

    rooms = {r.id: r for r in db.scalars(select(Room).join(Floor).where(Floor.building_id == building_id))}
    danger: dict[int, str] = {}
    caution: dict[int, str] = {}
    for inc in db.scalars(select(Incident).where(Incident.room_id.in_(rooms), Incident.status.in_(OPEN_INCIDENT))):
        code = f"INC-{inc.id:05d}"
        if inc.verified:
            danger[inc.room_id] = f"Confirmed emergency {code} ({'rule engine' if inc.verified_by == 'rule_engine' else inc.verified_by})"
        elif inc.severity in ("CRITICAL", "WARNING") and inc.event_type != "sensor_fault":
            caution.setdefault(inc.room_id, f"Unconfirmed {inc.severity.lower()} {code}")
    for rid in rooms:
        rt = engine.rooms.get(rid)
        a = (rt.last or {}) if rt else {}
        if a.get("rule_status") == "CRITICAL":
            danger.setdefault(rid, "Safety rule engine reports CRITICAL conditions")
        elif rt and rt.status in ("CRITICAL", "WARNING"):
            caution.setdefault(rid, f"Unconfirmed {rt.status.lower()} (AI/sensor)")
    for rid in danger:
        caution.pop(rid, None)
    return {"danger": danger, "caution": caution, "room_names": {k: v.name for k, v in rooms.items()}}


def effective_status(g: Graph, hz: dict, origin_room: int | None = None) -> dict[str, tuple[str, str]]:
    danger, caution = hz["danger"], hz["caution"]
    # doors of affected rooms = door nodes directly connected to the affected room's node
    danger_doors: set[str] = set()
    for k, n in g.nodes.items():
        if n.node_type == "room" and n.room_id in danger:
            danger_doors.update(nb for nb, _ in g.adj[k] if g.nodes[nb].node_type == "door")
    out = {}
    for ek, e in g.edges.items():
        status, reason = e.base_status, e.reason
        if status == "BLOCKED":
            out[ek] = (status, reason or "Blocked by operator")
            continue
        if e.room_id in danger:
            if e.room_id == origin_room:
                out[ek] = ("CAUTION", "Leaving the affected room")
            else:
                out[ek] = ("BLOCKED", danger[e.room_id])
            continue
        if e.room_id in caution:
            out[ek] = ("CAUTION", caution[e.room_id])
            continue
        if e.a in danger_doors or e.b in danger_doors:
            out[ek] = ("CAUTION", "Passes the door of an affected room")
            continue
        out[ek] = (status if status in ("CAUTION",) else "OPEN", reason)
    return out


# ------------------------------------------------------------------ routes
def _cost_fn(g: Graph, eff: dict, accessible: bool, excluded: set[str] | None = None):
    def cost(ek: str):
        e = g.edges[ek]
        status = eff[ek][0]
        if status == "BLOCKED" or (accessible and not e.accessible) or (excluded and ek in excluded):
            return None
        return e.distance * (CAUTION_FACTOR if status == "CAUTION" else 1.0)
    return cost


def _describe(g: Graph, res: PathResult, eff: dict) -> dict:
    segs: list[dict] = []
    for k in res.nodes:
        n = g.nodes[k]
        if not segs or segs[-1]["floor_id"] != n.floor_id:
            segs.append({"floor_id": n.floor_id, "floor_number": n.floor_number, "points": []})
        segs[-1]["points"].append([round(n.xy[0], 2), round(n.xy[1], 2)])
    dist = sum(g.edges[e].distance for e in res.edges)
    stairs = [e for e in res.edges if g.edges[e].floor_connection]
    t = sum(g.edges[e].distance / (STAIR_SPEED_MS if g.edges[e].floor_connection else WALK_SPEED_MS)
            for e in res.edges)
    exit_node = g.nodes[res.nodes[-1]]
    cautions = sorted({eff[e][1] for e in res.edges if eff[e][0] == "CAUTION"})
    return {
        "exit": {"node_id": exit_node.db_id, "label": exit_node.label, "floor_number": exit_node.floor_number,
                 "xy": list(exit_node.xy)},
        "distance_m": round(dist, 1), "estimated_time_s": round(t), "floors_descended": len(stairs),
        "uses_stairs": bool(stairs), "passes_caution": bool(cautions), "caution_reasons": cautions,
        "segments": segs, "edge_ids": [g.edges[e].db_id for e in res.edges],
        "algorithm": res.algorithm, "expanded_nodes": res.expanded,
    }


def plan_route(db: Session, building_id: int, room_id: int, algorithm: str = "astar",
               accessible: bool = False, g: Graph | None = None, hz: dict | None = None) -> dict:
    b = db.get(Building, building_id)
    if b is None:
        raise LookupError("Building not found")
    if b.processing_status not in ("PUBLISHED", "CHANGES_PENDING") or b.approval_status != "APPROVED":
        return {"status": "NOT_APPROVED", "message": "The building's evacuation geometry is not approved yet."}
    g = g or load_graph(db, building_id)
    hz = hz or hazards(db, building_id)
    src = g.room_node(room_id)
    if src is None:
        return {"status": "NO_ROOM_NODE",
                "message": "This room is not part of the approved evacuation graph (no approved door?)."}
    targets = set(g.exits)
    if not targets:
        return {"status": "NO_EXIT", "message": "No approved exit exists in this building."}
    eff = effective_status(g, hz, origin_room=room_id)
    search = astar if algorithm == "astar" else dijkstra
    primary = search(g, src, targets, _cost_fn(g, eff, accessible))
    if not primary.found:
        msg = ("No step-free route to an approved exit - assisted evacuation required per the building's emergency plan."
               if accessible else
               "No route to an approved exit avoids confirmed hazards. Follow the building emergency plan "
               "(e.g. shelter in a protected area) and inform the emergency coordinator.")
        return {"status": "NO_ROUTE", "message": msg, "algorithm": algorithm, "expanded_nodes": primary.expanded}
    origin_edges = {ek for ek, e in g.edges.items() if e.room_id == room_id}
    alt = search(g, src, targets, _cost_fn(g, eff, accessible, set(primary.edges) - origin_edges))
    return {
        "status": "OK", "room_id": room_id, "room_name": g.nodes[src].label, "floor_number": g.nodes[src].floor_number,
        "primary": _describe(g, primary, eff),
        "alternative": _describe(g, alt, eff) if alt.found else None,
        "accessible_only": accessible,
        "notice": "Computed from administrator-approved geometry. Follow the building's approved emergency plan "
                  "and instructions from staff and emergency services.",
    }


def evacuation_plan(db: Session, building_id: int) -> dict:
    g = load_graph(db, building_id)
    hz = hazards(db, building_id)
    eff = effective_status(g, hz)
    names = hz["room_names"]
    return {
        "building_id": building_id,
        "nodes": [{"id": n.db_id, "floor_id": n.floor_id, "floor_number": n.floor_number, "type": n.node_type,
                   "xy": list(n.xy), "label": n.label, "room_id": n.room_id} for n in g.nodes.values()],
        "edges": [{"id": e.db_id, "a": int(e.a), "b": int(e.b), "floor_connection": e.floor_connection,
                   "accessible": e.accessible, "space_object_id": e.space_object_id, "distance": e.distance,
                   "status": eff[k][0], "reason": eff[k][1]} for k, e in g.edges.items()],
        "danger_rooms": [{"room_id": r, "name": names.get(r), "reason": why} for r, why in hz["danger"].items()],
        "caution_rooms": [{"room_id": r, "name": names.get(r), "reason": why} for r, why in hz["caution"].items()],
        "manual_space_status": space_statuses(db, building_id),
        "exits": [{"id": g.nodes[k].db_id, "label": g.nodes[k].label, "floor_number": g.nodes[k].floor_number}
                  for k in g.exits],
    }
