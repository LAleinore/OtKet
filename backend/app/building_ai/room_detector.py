"""Room / space detection: connected free-space regions enclosed by (gap-closed) walls."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class SpaceRegion:
    label: int
    area_px: float
    contour: np.ndarray            # (N, 2) px
    bbox: tuple[int, int, int, int]
    rect_long: float
    rect_short: float
    rectangularity: float          # area / min-area-rect area
    centroid: tuple[float, float]
    kind: str = "room"
    confidence: float = 0.6
    name: str | None = None
    room_type: str | None = None
    doors: int = 0
    notes: list[str] = field(default_factory=list)


def detect_spaces(closed: np.ndarray, min_area_px: float, min_width_px: float
                  ) -> tuple[np.ndarray, list[SpaceRegion], set[int]]:
    """Returns (label image, interior spaces, exterior labels)."""
    import cv2

    free = cv2.bitwise_not(closed)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(free, 4)
    h, w = labels.shape
    border = set(np.unique(np.concatenate([labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]])).tolist())
    exterior = {lab for lab in border if lab != 0 or free[0, 0]}
    spaces: list[SpaceRegion] = []
    for i in range(1, n):
        if i in exterior:
            continue
        x, y, bw, bh, area = stats[i]
        if area < min_area_px:
            continue
        mask = (labels[y:y + bh, x:x + bw] == i).astype(np.uint8)
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        c = max(cnts, key=cv2.contourArea)
        (_, _), (rw, rh), _ = cv2.minAreaRect(c)
        long, short = max(rw, rh), min(rw, rh)
        if short < min_width_px:
            continue
        eps = max(2.0, 0.006 * cv2.arcLength(c, True))
        poly = cv2.approxPolyDP(c, eps, True)[:, 0, :] + np.array([x, y])
        spaces.append(SpaceRegion(
            label=i, area_px=float(area), contour=poly.astype(float), bbox=(int(x), int(y), int(bw), int(bh)),
            rect_long=float(long), rect_short=float(short),
            rectangularity=float(area / max(1.0, rw * rh)), centroid=(float(cents[i][0]), float(cents[i][1]))))
    return labels, spaces, exterior
