"""Door / opening detection: bridge collinear wall gaps, then treat each bridge as an opening."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Opening:
    cx: float
    cy: float
    width: float          # px, along the wall
    horizontal: bool      # True = opening in a horizontal wall
    sides: tuple[int, int] = (0, 0)  # space labels on both sides (0 = wall/unknown, -1 = exterior)


def close_gaps(walls: np.ndarray, gap_px: int) -> np.ndarray:
    """Close openings up to gap_px wide. Kernels are 1-D so parallel walls (corridors) never merge."""
    import cv2

    gap_px = max(5, int(gap_px))
    h = cv2.morphologyEx(walls, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (gap_px, 1)))
    v = cv2.morphologyEx(walls, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, gap_px)))
    return cv2.bitwise_or(walls, cv2.bitwise_or(h, v))


def detect_openings(walls: np.ndarray, closed: np.ndarray, thickness: float, gap_px: int) -> list[Opening]:
    import cv2

    bridges = cv2.bitwise_and(closed, cv2.bitwise_not(walls))
    bridges = cv2.morphologyEx(bridges, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, _, stats, cents = cv2.connectedComponentsWithStats(bridges, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        long, short = max(w, h), min(w, h)
        if long < 0.3 * gap_px or long > 1.15 * gap_px or short > 3.5 * thickness + 3 or area < 0.3 * long * max(2, short * 0.5):
            continue
        out.append(Opening(float(cents[i][0]), float(cents[i][1]), float(long), horizontal=w >= h))
    return out


def assign_sides(openings: list[Opening], labels: np.ndarray, exterior: set[int], valid: set[int],
                 thickness: float) -> list[Opening]:
    """Probe perpendicular to each opening to find the spaces it connects."""
    h, w = labels.shape
    res = []
    for o in openings:
        sides = []
        for sign in (-1, 1):
            found = 0
            for d in np.linspace(thickness * 0.8 + 2, thickness * 3 + 8, 8):
                x = int(round(o.cx + (0 if o.horizontal else sign * d)))
                y = int(round(o.cy + (sign * d if o.horizontal else 0)))
                if not (0 <= x < w and 0 <= y < h):
                    found = -1
                    break
                lab = int(labels[y, x])
                if lab in exterior:
                    found = -1
                    break
                if lab in valid:
                    found = lab
                    break
            sides.append(found)
        o.sides = (sides[0], sides[1])
        if o.sides[0] != o.sides[1] and (o.sides[0] > 0 or o.sides[1] > 0):
            res.append(o)
    return res
