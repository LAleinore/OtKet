"""Image normalisation (resize, deskew, binarise) and wall extraction."""
from __future__ import annotations

import math

import numpy as np

WORK_MAX = 2000   # working resolution (longest side, px)
WORK_MIN = 900
PAD = 24          # white border so the exterior always touches the image edge


def normalise(gray: np.ndarray) -> tuple[np.ndarray, float]:
    """Resize to a working resolution; return (image, factor new/old)."""
    import cv2

    h, w = gray.shape
    longest = max(h, w)
    f = 1.0
    if longest > WORK_MAX:
        f = WORK_MAX / longest
    elif longest < WORK_MIN:
        f = WORK_MIN / longest
    if f != 1.0:
        gray = cv2.resize(gray, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    return gray, f


def binarise(gray: np.ndarray) -> np.ndarray:
    """Ink mask (255 = drawing). Otsu after light denoising handles scans and noise."""
    import cv2

    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, ink = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    # ignore very light backgrounds when Otsu picks an extreme threshold on a clean drawing
    ink[blur > 200] = 0
    return ink


def estimate_skew(ink: np.ndarray) -> float:
    """Dominant drawing angle in degrees (rotation needed to align walls with the axes)."""
    import cv2

    h, w = ink.shape
    lines = cv2.HoughLinesP(ink, 1, np.pi / 720, threshold=120, minLineLength=max(h, w) // 8, maxLineGap=6)
    if lines is None:
        return 0.0
    angles, weights = [], []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        a = math.degrees(math.atan2(y2 - y1, x2 - x1))
        a = ((a + 45) % 90) - 45  # fold to (-45, 45]
        angles.append(a)
        weights.append(math.hypot(x2 - x1, y2 - y1))
    order = np.argsort(angles)
    cum = np.cumsum(np.array(weights)[order])
    return float(np.array(angles)[order][np.searchsorted(cum, cum[-1] / 2)])


def rotate(gray: np.ndarray, deg: float) -> tuple[np.ndarray, np.ndarray]:
    import cv2

    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(gray, m, (nw, nh), borderValue=255, flags=cv2.INTER_LINEAR), m


def estimate_wall_thickness(ink: np.ndarray) -> float:
    """Typical wall thickness in px from the distance transform of large ink components."""
    import cv2

    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    if n <= 1:
        return 0.0
    h, w = ink.shape
    keep = np.zeros(n, bool)
    keep[1:] = np.maximum(stats[1:, 2], stats[1:, 3]) > max(h, w) * 0.05
    big = np.where(keep[lab], 255, 0).astype(np.uint8)
    if not big.any():
        return 0.0
    dt = cv2.distanceTransform(big, cv2.DIST_L2, 3)
    ridge = (dt >= cv2.dilate(dt, np.ones((3, 3), np.uint8))) & (dt >= 1.5)
    vals = dt[ridge]
    if vals.size == 0:
        return 0.0
    # Lower quartile: interior partitions are thinner than exterior walls and must survive.
    return float(2 * np.percentile(vals, 25))


def fine_ink(gray: np.ndarray) -> np.ndarray:
    """Locally-adaptive ink mask that keeps faint thin lines (stair treads, lift crosses) in scans."""
    import cv2

    return cv2.adaptiveThreshold(cv2.medianBlur(gray, 3), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 18)


def wall_mask(ink: np.ndarray, thickness: float) -> np.ndarray:
    """Keep strokes at least ~60 % of the wall thickness: removes text, hatching, door swings."""
    import cv2

    k = max(3, int(round(thickness * 0.6)))
    walls = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(walls, 8)
    min_len = max(10, thickness * 4)
    keep = np.zeros(n, bool)
    keep[1:] = np.maximum(stats[1:, 2], stats[1:, 3]) >= min_len
    return np.where(keep[lab], 255, 0).astype(np.uint8)


def wall_segments(walls: np.ndarray, min_len: float) -> list[tuple[int, int, int, int]]:
    import cv2

    lines = cv2.HoughLinesP(walls, 1, np.pi / 180, threshold=40, minLineLength=int(min_len), maxLineGap=4)
    if lines is None:
        return []
    segs = [tuple(int(v) for v in ln) for ln in np.asarray(lines).reshape(-1, 4)]
    segs.sort(key=lambda s: -math.hypot(s[2] - s[0], s[3] - s[1]))
    return segs[:400]
