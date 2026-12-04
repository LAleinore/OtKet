"""Shortest-path search: Dijkstra and A* over the evacuation graph (multi-target: any exit)."""
from __future__ import annotations

import heapq
import math
from collections.abc import Callable
from dataclasses import dataclass, field

from app.evacuation.graph import Graph

CostFn = Callable[[str], float | None]  # edge key -> cost (None = impassable)


@dataclass
class PathResult:
    found: bool
    nodes: list[str] = field(default_factory=list)
    edges: list[str] = field(default_factory=list)
    cost: float = math.inf
    expanded: int = 0
    algorithm: str = "dijkstra"


def _reconstruct(prev: dict, end: str) -> tuple[list[str], list[str]]:
    nodes, edges = [end], []
    while end in prev:
        end, ek = prev[end]
        nodes.append(end)
        edges.append(ek)
    return nodes[::-1], edges[::-1]


def dijkstra(g: Graph, source: str, targets: set[str], cost: CostFn) -> PathResult:
    return _search(g, source, targets, cost, None, "dijkstra")


def astar(g: Graph, source: str, targets: set[str], cost: CostFn) -> PathResult:
    """A* with an admissible heuristic: straight-line distance to the nearest exit on the same floor,
    or the cheapest stair flight per storey still to descend/climb."""
    flight = min((e.distance for e in g.edges.values() if e.floor_connection), default=0.0)
    tgt = [g.nodes[t] for t in targets]

    def h(k: str) -> float:
        n = g.nodes[k]
        best = math.inf
        for t in tgt:
            if t.floor_number == n.floor_number:
                best = min(best, math.hypot(n.xy[0] - t.xy[0], n.xy[1] - t.xy[1]))
            else:
                best = min(best, abs(t.floor_number - n.floor_number) * flight)
        return 0.0 if best is math.inf else best

    return _search(g, source, targets, cost, h, "astar")


def _search(g: Graph, source: str, targets: set[str], cost: CostFn, h, name: str) -> PathResult:
    if source not in g.nodes or not targets:
        return PathResult(False, algorithm=name)
    dist = {source: 0.0}
    prev: dict[str, tuple[str, str]] = {}
    heap = [(h(source) if h else 0.0, 0.0, source)]
    done: set[str] = set()
    expanded = 0
    while heap:
        _, d, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        expanded += 1
        if u in targets:
            nodes, edges = _reconstruct(prev, u)
            return PathResult(True, nodes, edges, d, expanded, name)
        for v, ek in g.adj.get(u, []):
            c = cost(ek)
            if c is None or v in done:
                continue
            nd = d + c
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = (u, ek)
                heapq.heappush(heap, (nd + (h(v) if h else 0.0), nd, v))
    return PathResult(False, expanded=expanded, algorithm=name)
