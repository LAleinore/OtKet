"""Floor separation: split a sheet that holds several floor plans and read floor numbers."""
from __future__ import annotations

import re

import numpy as np

from app.building_ai.document_parser import TextSpan

_FLOOR_PATTERNS = [
    re.compile(r"(?:FLOOR|LEVEL|ЭТАЖ|ҚАБАТ|QABAT)\s*(?:NO\.?|№)?\s*(-?\d{1,2})\b", re.I),
    re.compile(r"\b(-?\d{1,2})\s*(?:-?\s*(?:ST|ND|RD|TH|Й|ИЙ|ЫЙ|ОЙ))?\s*(?:FLOOR|LEVEL|ЭТАЖ|ҚАБАТ)", re.I),
]
_GROUND = re.compile(r"GROUND FLOOR|ПЕРВЫЙ ЭТАЖ|БІРІНШІ ҚАБАТ", re.I)


def detect_floor_number(texts: list[TextSpan]) -> int | None:
    # Prefer large text (titles) first
    for t in sorted(texts, key=lambda s: -s.h):
        if _GROUND.search(t.text):
            return 1
        for p in _FLOOR_PATTERNS:
            m = p.search(t.text)
            if m:
                return int(m.group(1))
    return None


def split_drawings(gray: np.ndarray) -> list[tuple[np.ndarray, tuple[int, int]]]:
    """Return [(crop, (offset_x, offset_y))]. One crop per separate plan on the sheet."""
    import cv2

    h, w = gray.shape
    ink = (gray < 128).astype(np.uint8)
    k = max(5, int(max(h, w) * 0.03))
    blob = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(blob, 8)
    big = [stats[i] for i in range(1, n)
           if stats[i][2] * stats[i][3] > 0.06 * h * w and ink[stats[i][1]:stats[i][1] + stats[i][3],
                                                               stats[i][0]:stats[i][0] + stats[i][2]].sum() > 0.002 * h * w]
    if len(big) <= 1:
        return [(gray, (0, 0))]
    big.sort(key=lambda s: (s[1] // (h // 4 + 1), s[0]))
    out = []
    for x, y, bw, bh, _ in big:
        pad = k
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(w, x + bw + pad), min(h, y + bh + pad)
        out.append((gray[y0:y1, x0:x1].copy(), (x0, y0)))
    return out
