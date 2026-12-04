"""Classify spaces (room / corridor / stairs / elevator) from shape, inner line patterns and labels."""
from __future__ import annotations

import math

import numpy as np

from app.building_ai.room_detector import SpaceRegion
from app.building_ai.text_recognition import classify_label


def _inner_lines(ink: np.ndarray, walls: np.ndarray, labels: np.ndarray, sp: SpaceRegion) -> list[tuple]:
    import cv2

    x, y, w, h = sp.bbox
    region = (labels[y:y + h, x:x + w] == sp.label).astype(np.uint8)
    region = cv2.erode(region, np.ones((5, 5), np.uint8))
    thin = cv2.bitwise_and(ink[y:y + h, x:x + w], cv2.bitwise_not(cv2.dilate(walls[y:y + h, x:x + w], np.ones((5, 5), np.uint8))))
    thin = cv2.bitwise_and(thin, thin, mask=region)
    min_len = max(12, int(sp.rect_short * 0.35))
    lines = cv2.HoughLinesP(thin, 1, np.pi / 180, threshold=max(12, min_len // 2), minLineLength=min_len, maxLineGap=3)
    return [] if lines is None else [tuple(ln) for ln in np.asarray(lines).reshape(-1, 4)]


def _angle(seg) -> float:
    x1, y1, x2, y2 = seg
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180


def classify_spaces(spaces: list[SpaceRegion], ink: np.ndarray, walls: np.ndarray, labels: np.ndarray,
                    m_per_px: float) -> None:
    for sp in spaces:
        area_m2 = sp.area_px * m_per_px ** 2
        aspect = sp.rect_long / max(1.0, sp.rect_short)
        lines = _inner_lines(ink, walls, labels, sp)
        angles = [_angle(s) for s in lines]
        parallel = 0
        if angles:
            hist = np.histogram(angles, bins=18, range=(0, 180))[0]
            parallel = int(hist.max())
        diagonals = sum(1 for a in angles if 25 < a < 65 or 115 < a < 155)

        kind, conf, why = "room", 0.6, "enclosed region"
        if parallel >= 6 and parallel >= 0.6 * len(lines) and aspect < 3.5:
            kind, conf, why = "stairs", 0.75, f"{parallel} parallel tread lines"
        elif diagonals >= 2 and area_m2 < 9 and aspect < 1.8:
            kind, conf, why = "elevator", 0.7, "small shaft with crossed diagonals"
        elif (aspect >= 3.2 and sp.rect_short * m_per_px <= 3.5) or aspect >= 5:
            kind, conf, why = "corridor", 0.7, f"elongated space (aspect {aspect:.1f})"

        if sp.name:
            lk, rtype = classify_label(sp.name)
            if lk and lk != kind:
                why = f"label '{sp.name}' (shape suggested {kind})"
                kind = lk
            if lk:
                conf += 0.15
            sp.room_type = rtype or ("office" if kind == "room" else kind)
        else:
            sp.room_type = "office" if kind == "room" else kind
            conf -= 0.1
            sp.notes.append("no label found")
        conf += 0.15 * min(1.0, max(0.0, (sp.rectangularity - 0.75) / 0.25))
        if sp.doors == 0 and kind in ("room", "corridor"):
            conf -= 0.1
            sp.notes.append("no door detected")
        sp.kind, sp.confidence = kind, round(float(min(0.97, max(0.2, conf))), 2)
        sp.notes.insert(0, why)
