"""Navigable evacuation graph built from *approved* building geometry.

Nodes: room interiors, doors, stairs landings, exits. Edges: straight walks inside one space
(room / corridor / stair hall) between its portals, plus stair flights between floors.
Lifts are never part of evacuation routes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

STAIR_FLIGHT_FACTOR = 2.5   # walking-metre equivalent per metre of storey height
DOOR_SNAP_M = 0.8           # a door belongs to spaces within this distance
EXIT_SNAP_M = 1.2


@dataclass
class Node:
    key: str
    floor_id: int
    floor_number: int
    node_type: str                 # room | door | stairs | exit
    xy: tuple[float, float]
    label: str = ""
    object_id: int | None = None
    room_id: int | None = None
    db_id: int | None = None


@dataclass
class Edge:
    key: str
    a: str
    b: str
    distance: float
    accessible: bool = True
    floor_connection: bool = False
    space_object_id: int | None = None
    room_id: int | None = None
    base_status: str = "OPEN"      # persisted plan/operator status: OPEN | CAUTION | BLOCKED
    reason: str = ""
    db_id: int | None = None


@dataclass
class Graph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: dict[str, Edge] = field(default_factory=dict)
    adj: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)

    def add_node(self, n: Node) -> None:
        self.nodes[n.key] = n
        self.adj.setdefault(n.key, [])

    def add_edge(self, e: Edge) -> None:
        self.edges[e.key] = e
        self.adj.setdefault(e.a, []).append((e.b, e.key))
        self.adj.setdefault(e.b, []).append((e.a, e.key))

    @property
    def exits(self) -> list[str]:
        return [k for k, n in self.nodes.items() if n.node_type == "exit"]

    def room_node(self, room_id: int) -> str | None:
        return next((k for k, n in self.nodes.items() if n.node_type == "room" and n.room_id == room_id), None)


@dataclass
class FloorGeom:
    floor_id: int
    floor_number: int
    height_m: float
    spaces: list[dict]   # {"id", "kind", "polygon", "name", "room_id", "stair_group", "occupiable"}
    doors: list[dict]    # {"id", "xy"}
    exits: list[dict]    # {"id", "xy", "name"}


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def build_graph(floors: list[FloorGeom]) -> Graph:
    from shapely.geometry import Point, Polygon

    g = Graph()
    stair_nodes: dict[str, list[tuple[int, str, float]]] = {}
    for fl in floors:
        polys = []
        for sp in fl.spaces:
            try:
                poly = Polygon(sp["polygon"])
                if not poly.is_valid:
                    poly = poly.buffer(0)
            except Exception:  # noqa: BLE001
                g.issues.append(f"Floor {fl.floor_number}: invalid polygon for {sp['name']}")
                continue
            polys.append((sp, poly))
        portals: dict[int, list[str]] = {sp["id"]: [] for sp, _ in polys}

        for sp, poly in polys:
            if sp["kind"] == "room" and sp.get("occupiable", True):
                p = poly.representative_point()
                k = f"r{sp['id']}"
                g.add_node(Node(k, fl.floor_id, fl.floor_number, "room", (p.x, p.y), sp["name"], sp["id"], sp.get("room_id")))
                portals[sp["id"]].append(k)
            elif sp["kind"] == "stairs":
                p = poly.representative_point()
                k = f"s{sp['id']}"
                g.add_node(Node(k, fl.floor_id, fl.floor_number, "stairs", (p.x, p.y), sp["name"], sp["id"]))
                portals[sp["id"]].append(k)
                if sp.get("stair_group"):
                    stair_nodes.setdefault(sp["stair_group"], []).append((fl.floor_number, k, fl.height_m))

        for d in fl.doors:
            pt = Point(d["xy"])
            near = sorted(((poly.exterior.distance(pt) if not poly.contains(pt) else 0.0, sp) for sp, poly in polys),
                          key=lambda t: t[0])
            near = [sp for dist, sp in near if dist <= DOOR_SNAP_M][:2]
            if len(near) < 2:
                g.issues.append(f"Floor {fl.floor_number}: door #{d['id']} does not connect two spaces")
                continue
            k = f"d{d['id']}"
            g.add_node(Node(k, fl.floor_id, fl.floor_number, "door", tuple(d["xy"]), "door", d["id"]))
            for sp in near:
                portals[sp["id"]].append(k)

        for ex in fl.exits:
            pt = Point(ex["xy"])
            best = min(((poly.exterior.distance(pt) if not poly.contains(pt) else 0.0, sp) for sp, poly in polys),
                       key=lambda t: t[0], default=(1e9, None))
            if best[1] is None or best[0] > EXIT_SNAP_M:
                g.issues.append(f"Floor {fl.floor_number}: exit '{ex['name']}' is not attached to any space")
                continue
            k = f"x{ex['id']}"
            g.add_node(Node(k, fl.floor_id, fl.floor_number, "exit", tuple(ex["xy"]), ex["name"], ex["id"]))
            portals[best[1]["id"]].append(k)

        for sp, _ in polys:
            ps = portals[sp["id"]]
            for i in range(len(ps)):
                for j in range(i + 1, len(ps)):
                    a, b = g.nodes[ps[i]], g.nodes[ps[j]]
                    g.add_edge(Edge(f"e{sp['id']}_{ps[i]}_{ps[j]}", a.key, b.key, round(_dist(a.xy, b.xy), 2),
                                    accessible=sp["kind"] != "stairs", space_object_id=sp["id"],
                                    room_id=sp.get("room_id")))

    for group, items in stair_nodes.items():
        items.sort()
        for (f1, k1, h1), (f2, k2, _) in zip(items, items[1:]):
            if f2 - f1 == 1:
                g.add_edge(Edge(f"f{k1}_{k2}", k1, k2, round(h1 * STAIR_FLIGHT_FACTOR, 2), accessible=False,
                                floor_connection=True))
    return g


def connected_floors(g: Graph) -> set[tuple[int, int]]:
    pairs = set()
    for e in g.edges.values():
        if e.floor_connection:
            a, b = g.nodes[e.a].floor_number, g.nodes[e.b].floor_number
            pairs.add((min(a, b), max(a, b)))
    return pairs
