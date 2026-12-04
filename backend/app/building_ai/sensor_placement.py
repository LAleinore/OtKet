"""Preliminary sensor / device placement suggestions.

Planning heuristics only (coverage per area, spacing along corridors, call points at exits).
They are NOT a compliance check against fire-safety standards (e.g. SP RK / EN 54 / NFPA 72);
a qualified engineer must review and approve every device location.
"""
from __future__ import annotations

import math

SMOKE_COVERAGE_M2 = 60.0      # one point smoke detector per this area (planning heuristic)
CORRIDOR_SPACING_M = 10.0     # smoke detectors along corridors
WALL_CLEARANCE_M = 0.5
HEAT_PREFERRED = {"kitchen": "steam/cooking may cause false smoke alarms - heat detection preferred",
                  "mechanical": "dust/exhaust - heat detection recommended",
                  "electrical": "high fire load - add heat detection",
                  "server": "high-value equipment - add heat detection",
                  "technical": "equipment room - add heat detection"}


def _inside_points(poly_pts, n: int) -> list[tuple[float, float]]:
    """n points spread along the long axis of the polygon, kept away from the walls."""
    from shapely.geometry import LineString, Point, Polygon

    poly = Polygon(poly_pts)
    inner = poly.buffer(-WALL_CLEARANCE_M)
    if inner.is_empty:
        inner = poly
    minx, miny, maxx, maxy = poly.bounds
    horizontal = (maxx - minx) >= (maxy - miny)
    pts = []
    for i in range(n):
        f = (i + 0.5) / n
        p = Point(minx + f * (maxx - minx), (miny + maxy) / 2) if horizontal else \
            Point((minx + maxx) / 2, miny + f * (maxy - miny))
        if not inner.contains(p):
            p = inner.exterior.interpolate(inner.exterior.project(p)) if hasattr(inner, "exterior") else inner.representative_point()
            # pull slightly inside
            c = inner.representative_point()
            p = LineString([p, c]).interpolate(0.15, normalized=True)
        pts.append((round(p.x, 2), round(p.y, 2)))
    return pts


def recommend(spaces: list[dict], exits: list[dict], scale_assumed: bool) -> list[dict]:
    """spaces: [{"object_id", "kind", "polygon", "name", "room_type", "confidence", "occupiable"}]
    exits: [{"xy", "name"}]. Returns recommendation dicts."""
    from app.building_ai.geometry_builder import polygon_area

    recs: list[dict] = []
    damp = 0.7 if scale_assumed else 1.0
    scale_note = " Scale was assumed - verify spacing on site." if scale_assumed else ""
    for sp in spaces:
        if not sp.get("occupiable", True) or sp["kind"] == "elevator":
            continue
        area = polygon_area(sp["polygon"])
        base_conf = round(min(0.9, (sp.get("confidence") or 0.7) * 0.9) * damp, 2)
        if sp["kind"] == "room":
            n = max(1, math.ceil(area / SMOKE_COVERAGE_M2))
            for p in _inside_points(sp["polygon"], n):
                recs.append({"object_id": sp["object_id"], "sensor_type": "smoke", "coordinates": list(p),
                             "confidence": base_conf,
                             "reason": f"{sp['name']}: {area:.0f} m² -> {n} smoke detector(s) "
                                       f"(planning heuristic: 1 per ≤{SMOKE_COVERAGE_M2:.0f} m², "
                                       f"≥{WALL_CLEARANCE_M} m from walls).{scale_note}"})
            c = _inside_points(sp["polygon"], 3)[-1] if area > 8 else _inside_points(sp["polygon"], 1)[0]
            why = HEAT_PREFERRED.get(sp.get("room_type") or "", "temperature monitoring for AI rate-of-rise analysis")
            recs.append({"object_id": sp["object_id"], "sensor_type": "temperature", "coordinates": list(c),
                         "confidence": base_conf, "reason": f"{sp['name']}: {why}.{scale_note}"})
        elif sp["kind"] == "corridor":
            from shapely.geometry import Polygon

            minx, miny, maxx, maxy = Polygon(sp["polygon"]).bounds
            length = max(maxx - minx, maxy - miny)
            n = max(1, math.ceil(length / CORRIDOR_SPACING_M))
            for p in _inside_points(sp["polygon"], n):
                recs.append({"object_id": sp["object_id"], "sensor_type": "smoke", "coordinates": list(p),
                             "confidence": base_conf,
                             "reason": f"{sp['name']}: escape route, {length:.0f} m long -> smoke detector every "
                                       f"≈{CORRIDOR_SPACING_M:.0f} m (heuristic).{scale_note}"})
            mid = _inside_points(sp["polygon"], 1)[0]
            recs.append({"object_id": sp["object_id"], "sensor_type": "sounder", "coordinates": list(mid),
                         "confidence": base_conf, "reason": f"{sp['name']}: alarm sounder on the escape route."})
        elif sp["kind"] == "stairs":
            p = _inside_points(sp["polygon"], 1)[0]
            recs.append({"object_id": sp["object_id"], "sensor_type": "smoke", "coordinates": list(p),
                         "confidence": base_conf, "reason": f"{sp['name']}: protected escape stair - smoke detection."})
    for ex in exits:
        recs.append({"object_id": None, "sensor_type": "manual_call_point", "coordinates": list(ex["xy"]),
                     "confidence": round(0.8 * damp, 2),
                     "reason": f"Manual call point next to '{ex['name']}' (on the escape route at the exit)."})
    return recs
