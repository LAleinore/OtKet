"""Per-floor recognition pipeline and geometry utilities (pixels -> floor-plan metres)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from app.building_ai import door_detector, room_detector, wall_detector
from app.building_ai.document_parser import FloorDrawing, TextSpan
from app.building_ai.floor_detector import detect_floor_number
from app.building_ai.object_detector import classify_spaces
from app.building_ai.text_recognition import EXIT_RE, is_noise

DOOR_GAP_M = 1.3


@dataclass
class FloorResult:
    floor_number: int | None
    source: str
    status: str = "OK"                 # OK | FAILED
    plan_width: float = 0.0
    plan_height: float = 0.0
    m_per_px: float | None = None      # metres per pixel of the stored plan image
    scale_source: str = "assumed"
    image_png: bytes | None = None
    objects: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


# ------------------------------------------------------------------ geometry helpers (metres)
def polygon_area(pts: list[list[float]]) -> float:
    a = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def validate_polygon(pts) -> tuple[bool, str]:
    from shapely.geometry import Polygon

    if not isinstance(pts, list) or len(pts) < 3:
        return False, "a polygon needs at least 3 points"
    try:
        coords = [(float(x), float(y)) for x, y in pts]
    except (TypeError, ValueError):
        return False, "polygon points must be [x, y] numbers"
    if any(not math.isfinite(v) for p in coords for v in p):
        return False, "polygon contains non-finite coordinates"
    poly = Polygon(coords)
    if not poly.is_valid:
        return False, "polygon is self-intersecting"
    if poly.area < 0.5:
        return False, "polygon area is below 0.5 m²"
    return True, ""


def centroid(pts) -> tuple[float, float]:
    from shapely.geometry import Polygon

    p = Polygon(pts)
    c = p.representative_point() if not p.contains(p.centroid) else p.centroid
    return float(c.x), float(c.y)


def rect_polygon(x: float, y: float, w: float, h: float) -> list[list[float]]:
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


# ------------------------------------------------------------------ pipeline
def _transform_texts(texts: list[TextSpan], f: float, m: np.ndarray | None, pad: int) -> list[TextSpan]:
    out = []
    for t in texts:
        x, y = t.x * f, t.y * f
        if m is not None:
            x, y = m[0, 0] * x + m[0, 1] * y + m[0, 2], m[1, 0] * x + m[1, 1] * y + m[1, 2]
        out.append(TextSpan(t.text, x + pad, y + pad, t.h * f))
    return out


def analyze_drawing(d: FloorDrawing, assumed_width_m: float = 30.0) -> FloorResult:
    import cv2

    res = FloorResult(floor_number=d.floor_hint or detect_floor_number(d.texts), source=d.source)
    res.warnings += d.notes
    gray, f = wall_detector.normalise(d.image)
    ink0 = wall_detector.binarise(gray)
    skew = wall_detector.estimate_skew(ink0)
    m = None
    if 0.2 < abs(skew) < 15:
        gray, m = wall_detector.rotate(gray, skew)
        res.warnings.append(f"Drawing rotated by {skew:.1f}° to align walls.")
    pad = wall_detector.PAD
    gray = cv2.copyMakeBorder(gray, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
    texts = _transform_texts(d.texts, f, m, pad)
    ink = wall_detector.binarise(gray)

    t = wall_detector.estimate_wall_thickness(ink)
    if t < 2:
        return _fail(res, "No wall-like strokes found. Check the file or draw the floor manually.")
    walls = wall_detector.wall_mask(ink, t)
    if (walls > 0).mean() < 0.002:
        return _fail(res, "Walls could not be separated from annotations (low-quality scan?).")
    ys, xs = np.nonzero(walls)
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())

    if d.m_per_px:
        mpp, res.scale_source = d.m_per_px / f, d.scale_source
    else:
        mpp, res.scale_source = assumed_width_m / max(1, x1 - x0), "assumed"
        res.warnings.append(f"Drawing scale unknown: assumed the building is {assumed_width_m:.0f} m wide. "
                            "Set the real scale before relying on distances.")
    gap_px = float(np.clip(DOOR_GAP_M / mpp, 3 * t, 14 * t))
    closed = door_detector.close_gaps(walls, int(round(gap_px)))
    labels, spaces, exterior = room_detector.detect_spaces(closed, min_area_px=1.2 / mpp ** 2,
                                                          min_width_px=max(3.0, 0.7 / mpp))
    if not spaces:
        return _fail(res, "No enclosed rooms detected. The plan may have open walls or an unusual style - "
                          "add rooms manually in the editor.")
    by_label = {s.label: s for s in spaces}
    valid = set(by_label)
    openings = door_detector.assign_sides(door_detector.detect_openings(walls, closed, t, int(gap_px)),
                                          labels, exterior, valid, t)
    for o in openings:
        for side in o.sides:
            if side in by_label:
                by_label[side].doors += 1

    # labels: text inside a space names it; EXIT-like text is kept for exits
    exit_texts: list[TextSpan] = []
    names: dict[int, list[TextSpan]] = {}
    h, w = labels.shape
    for tx in texts:
        if is_noise(tx.text) or detect_floor_number([tx]) is not None:
            continue
        if EXIT_RE.search(tx.text.upper()):
            exit_texts.append(tx)
            continue
        xi, yi = int(round(tx.x)), int(round(tx.y))
        if 0 <= xi < w and 0 <= yi < h and int(labels[yi, xi]) in by_label:
            names.setdefault(int(labels[yi, xi]), []).append(tx)
    for lab, spans in names.items():
        spans.sort(key=lambda s: (round(s.y / max(s.h, 1)), s.x))
        by_label[lab].name = " ".join(s.text for s in spans)[:64]

    classify_spaces(spaces, cv2.bitwise_or(ink, wall_detector.fine_ink(gray)), walls, labels, mpp)

    def to_m(px: float, py: float) -> list[float]:
        return [round((px - x0) * mpp, 3), round((py - y0) * mpp, 3)]

    counters: dict[str, int] = {}
    for sp in sorted(spaces, key=lambda s: (s.centroid[1] > (y0 + y1) / 2, s.centroid[0])):
        counters[sp.kind] = counters.get(sp.kind, 0) + 1
        default = {"room": "Room", "corridor": "Corridor", "stairs": "Stairs", "elevator": "Elevator"}[sp.kind]
        name = (sp.name or f"{default} {counters[sp.kind]}").title() if sp.name else f"{default} {counters[sp.kind]}"
        poly = [to_m(px, py) for px, py in sp.contour]
        props = {"name": name, "room_type": sp.room_type, "label_missing": sp.name is None,
                 "recognition_notes": sp.notes}
        if sp.room_type in ("shaft",) or sp.kind == "elevator":
            props["occupiable"] = False
        res.objects.append({"object_type": sp.kind, "geometry": {"type": "Polygon", "coordinates": poly},
                            "properties": props, "confidence": sp.confidence})

    n_ex = 0
    for o in openings:
        p = to_m(o.cx, o.cy)
        width_m = round(o.width * mpp, 2)
        if -1 in o.sides:
            n_ex += 1
            near = [tx for tx in exit_texts if math.hypot(tx.x - o.cx, tx.y - o.cy) * mpp < 4.0]
            label = near[0].text.title() if near else f"Exit {n_ex}"
            res.objects.append({"object_type": "exit", "geometry": {"type": "Point", "coordinates": p},
                                "properties": {"name": label, "width_m": width_m,
                                               "horizontal": o.horizontal},
                                "confidence": 0.8 if near else 0.6})
        else:
            res.objects.append({"object_type": "door", "geometry": {"type": "Point", "coordinates": p},
                                "properties": {"width_m": width_m, "horizontal": o.horizontal},
                                "confidence": 0.75})
    for sx0, sy0, sx1, sy1 in wall_detector.wall_segments(walls, min_len=gap_px)[:250]:
        res.objects.append({"object_type": "wall", "geometry": {"type": "LineString",
                                                                 "coordinates": [to_m(sx0, sy0), to_m(sx1, sy1)]},
                            "properties": {}, "confidence": 0.7})

    res.plan_width = round((x1 - x0) * mpp, 2)
    res.plan_height = round((y1 - y0) * mpp, 2)
    crop = gray[y0:y1 + 1, x0:x1 + 1]
    scale_down = min(1.0, 1600 / max(crop.shape))
    if scale_down < 1:
        crop = cv2.resize(crop, (int(crop.shape[1] * scale_down), int(crop.shape[0] * scale_down)),
                          interpolation=cv2.INTER_AREA)
    res.m_per_px = mpp / scale_down
    res.image_png = cv2.imencode(".png", crop)[1].tobytes()
    kinds = [o["object_type"] for o in res.objects]
    res.stats = {k: kinds.count(k) for k in ("room", "corridor", "stairs", "elevator", "door", "exit", "wall")}
    res.stats["wall_thickness_m"] = round(float(t * mpp), 2)
    if res.stats["exit"] == 0:
        res.warnings.append("No exterior exits detected on this floor.")
    unlabeled = sum(1 for o in res.objects if o["properties"].get("label_missing"))
    if unlabeled:
        res.warnings.append(f"{unlabeled} space(s) have no readable label - rename them in the editor.")
    return res


def _fail(res: FloorResult, msg: str) -> FloorResult:
    res.status = "FAILED"
    res.warnings.append(msg)
    return res
