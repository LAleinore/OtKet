"""DXF -> raster floor drawings. Entities are grouped into floors by layer name
(FLOOR1_*, LEVEL-2, ЭТАЖ_3 ...); wall layers are filled, units come from $INSUNITS."""
from __future__ import annotations

import io
import math
import re
from collections import defaultdict

import numpy as np

from app.building_ai.document_parser import FloorDrawing, InvalidDocument, TextSpan

TARGET_PX = 2200
UNITS_TO_M = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0}
FLOOR_RE = re.compile(r"(?:FLOOR|LEVEL|ЭТАЖ|ҚАБАТ|^L|^F)[ _-]?(-?\d+)", re.I)
WALL_RE = re.compile(r"WALL|СТЕН|ҚАБЫРҒ", re.I)


def _floor_of(layer: str) -> int:
    m = FLOOR_RE.search(layer)
    return int(m.group(1)) if m else 1


def _flatten(entities, depth=0):
    for e in entities:
        if e.dxftype() == "INSERT" and depth < 3:
            try:
                yield from _flatten(e.virtual_entities(), depth + 1)
            except Exception:  # noqa: BLE001 - broken block references are skipped
                continue
        else:
            yield e


def process_dxf(data: bytes) -> list[FloorDrawing]:
    import cv2
    import ezdxf

    try:
        doc = ezdxf.read(io.StringIO(data.decode("utf-8", "ignore")))
    except Exception as e:  # noqa: BLE001
        raise InvalidDocument(f"Invalid DXF: {e}") from None
    units = int(doc.header.get("$INSUNITS", 0) or 0)
    groups: dict[int, list] = defaultdict(list)
    for e in _flatten(doc.modelspace()):
        groups[_floor_of(e.dxf.layer)].append(e)
    if not groups:
        raise InvalidDocument("The DXF modelspace is empty.")

    out: list[FloorDrawing] = []
    for floor_no in sorted(groups):
        ents = groups[floor_no]
        pts = []
        for e in ents:
            t = e.dxftype()
            if t == "LINE":
                pts += [(e.dxf.start[0], e.dxf.start[1]), (e.dxf.end[0], e.dxf.end[1])]
            elif t == "LWPOLYLINE":
                pts += [(p[0], p[1]) for p in e.get_points("xy")]
            elif t in ("CIRCLE", "ARC"):
                c, r = e.dxf.center, e.dxf.radius
                pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
        if len(pts) < 2:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
        span = max(maxx - minx, maxy - miny) or 1.0
        unit_m = UNITS_TO_M.get(units)
        note = None
        if unit_m is None:  # unitless drawing: guess from magnitude
            unit_m = 0.001 if span > 500 else 1.0
            note = f"DXF has no units; assumed {'millimetres' if unit_m == 0.001 else 'metres'}."
        margin = span * 0.03
        s = TARGET_PX / (span + 2 * margin)  # px per drawing unit
        w = int((maxx - minx + 2 * margin) * s) + 1
        h = int((maxy - miny + 2 * margin) * s) + 1
        img = np.full((h, w), 255, np.uint8)

        def P(x, y):
            return int(round((x - minx + margin) * s)), int(round((maxy - y + margin) * s))  # flip y

        texts: list[TextSpan] = []
        wall_px = max(2, int(round(0.15 / unit_m * s)))
        for e in ents:
            t, is_wall = e.dxftype(), bool(WALL_RE.search(e.dxf.layer))
            if t == "LINE":
                st, en = e.dxf.start, e.dxf.end
                cv2.line(img, P(st[0], st[1]), P(en[0], en[1]), 0, wall_px if is_wall else 1)
            elif t == "LWPOLYLINE":
                arr = np.array([P(x, y) for x, y in e.get_points("xy")], np.int32)
                if is_wall and e.closed:
                    cv2.fillPoly(img, [arr], 0)
                else:
                    cv2.polylines(img, [arr], bool(e.closed), 0, wall_px if is_wall else 1)
            elif t == "CIRCLE":
                c = e.dxf.center
                cv2.circle(img, P(c[0], c[1]), int(e.dxf.radius * s), 0, 1)
            elif t == "ARC":
                c, r = e.dxf.center, e.dxf.radius
                a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
                if a1 < a0:
                    a1 += 2 * math.pi
                seg = [P(c[0] + r * math.cos(a), c[1] + r * math.sin(a)) for a in np.linspace(a0, a1, 16)]
                cv2.polylines(img, [np.array(seg, np.int32)], False, 0, 1)
            elif t == "HATCH" and getattr(e.dxf, "solid_fill", 0):
                for path in e.paths:
                    vs = getattr(path, "vertices", None)
                    if vs:
                        cv2.fillPoly(img, [np.array([P(v[0], v[1]) for v in vs], np.int32)], 0)
            elif t in ("TEXT", "MTEXT"):
                txt = e.plain_text() if t == "MTEXT" else e.dxf.text
                if t == "TEXT" and e.dxf.hasattr("align_point") and (e.dxf.halign or e.dxf.valign):
                    ip = e.dxf.align_point
                else:
                    ip = e.dxf.insert
                x, y = P(ip[0], ip[1])
                height = (e.dxf.char_height if t == "MTEXT" else e.dxf.height) * s
                if txt and txt.strip():
                    texts.append(TextSpan(txt.strip(), x, y, height))
        d = FloorDrawing(image=img, texts=texts, m_per_px=unit_m / s, scale_source="drawing",
                         floor_hint=floor_no if len(groups) > 1 else None,
                         source=f"layers for floor {floor_no}" if len(groups) > 1 else "modelspace")
        if note:
            d.notes.append(note)
            d.scale_source = "assumed"
        out.append(d)
    return out
