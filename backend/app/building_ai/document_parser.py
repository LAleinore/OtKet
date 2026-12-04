"""Entry point: turn an uploaded drawing (PDF / PNG / JPG / SVG / DXF) into raster floor drawings
plus any text that the document carries. IFC has a prepared extension point."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import numpy as np

MAX_PIXELS = 40_000_000  # refuse absurd images (decompression bombs)


@dataclass
class TextSpan:
    text: str
    x: float  # centre, image pixels
    y: float
    h: float = 10.0


@dataclass
class FloorDrawing:
    image: np.ndarray                 # grayscale uint8, white background
    texts: list[TextSpan] = field(default_factory=list)
    m_per_px: float | None = None     # metres per pixel if the document states its scale
    scale_source: str = "assumed"     # drawing | assumed
    floor_hint: int | None = None
    title: str = ""
    source: str = ""                  # e.g. "page 1", "layers FLOOR2_*"
    notes: list[str] = field(default_factory=list)


class UnsupportedFormat(ValueError):
    pass


class InvalidDocument(ValueError):
    pass


SUPPORTED_TYPES = ("pdf", "png", "jpg", "svg", "dxf")
PREPARED_TYPES = ("ifc",)


def detect_type(filename: str, data: bytes) -> str:
    """Identify the format from magic bytes first, the extension second."""
    head = data[:2048]
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if b"ISO-10303-21" in head:
        return "ifc"
    text = head.decode("utf-8", "ignore").lstrip()
    if "<svg" in text[:1024] or (text.startswith("<?xml") and ext == "svg"):
        return "svg"
    if ext == "dxf" and re.search(r"^\s*0\s*$", text, re.M) and "SECTION" in text:
        return "dxf"
    if ext in ("dwg",):
        raise UnsupportedFormat("DWG is a proprietary format - export the drawing as DXF or PDF and upload that.")
    raise InvalidDocument(f"Unrecognised or corrupted file '{filename}'. Supported: PDF, PNG, JPG, SVG, DXF.")


def parse_document(filename: str, data: bytes) -> tuple[str, list[FloorDrawing]]:
    kind = detect_type(filename, data)
    if kind == "pdf":
        from app.building_ai.pdf_processor import process_pdf
        drawings = process_pdf(data)
    elif kind in ("png", "jpg"):
        drawings = _process_image(data)
    elif kind == "svg":
        drawings = [_process_svg(data)]
    elif kind == "dxf":
        from app.building_ai.dxf_parser import process_dxf
        drawings = process_dxf(data)
    else:  # ifc
        raise UnsupportedFormat(
            "IFC import is prepared but not enabled in this build: install IfcOpenShell and implement "
            "app/building_ai/ifc_parser.py (IfcSpace -> rooms, IfcDoor -> doors, IfcStair -> stairs). "
            "Export plans as PDF or DXF meanwhile.")
    if not drawings:
        raise InvalidDocument("The document contains no drawable pages or entities.")
    return kind, drawings


def _process_image(data: bytes) -> list[FloorDrawing]:
    import cv2

    from app.building_ai.floor_detector import split_drawings
    from app.building_ai.text_recognition import ocr_spans

    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise InvalidDocument("The image could not be decoded (corrupted or unsupported encoding).")
    if img.shape[0] * img.shape[1] > MAX_PIXELS:
        raise InvalidDocument("Image is too large (max 40 megapixels).")
    if img.ndim == 3 and img.shape[2] == 4:  # transparent background -> white
        alpha = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3] * alpha + 255 * (1 - alpha)).astype(np.uint8)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    texts, ocr_note = ocr_spans(gray)
    out = []
    for i, (crop, (ox, oy)) in enumerate(split_drawings(gray), start=1):
        spans = [TextSpan(t.text, t.x - ox, t.y - oy, t.h) for t in texts
                 if 0 <= t.x - ox < crop.shape[1] and 0 <= t.y - oy < crop.shape[0]]
        d = FloorDrawing(image=crop, texts=spans, source=f"image region {i}")
        if ocr_note:
            d.notes.append(ocr_note)
        out.append(d)
    return out


_NUM = r"-?\d+(?:\.\d+)?"


def _process_svg(data: bytes) -> FloorDrawing:
    """Rasterise basic SVG geometry (rect, line, polyline, polygon, simple paths, text)."""
    import cv2

    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise InvalidDocument(f"Invalid SVG: {e}") from None
    ns = "{http://www.w3.org/2000/svg}"

    def f(v, d=0.0):
        try:
            return float(re.findall(_NUM, str(v))[0])
        except (IndexError, ValueError):
            return d

    width, height = f(root.get("width"), 1000), f(root.get("height"), 800)
    scale = min(4.0, 2400 / max(width, height))
    img = np.full((int(height * scale) + 2, int(width * scale) + 2), 255, np.uint8)
    texts: list[TextSpan] = []

    def walk(el, tx=0.0, ty=0.0):
        tr = el.get("transform", "")
        m = re.search(r"translate\(\s*(" + _NUM + r")[ ,]+(" + _NUM + r")", tr)
        if m:
            tx, ty = tx + float(m.group(1)), ty + float(m.group(2))
        tag = el.tag.replace(ns, "")

        def P(x, y):
            return int(round((x + tx) * scale)), int(round((y + ty) * scale))

        fill = el.get("fill", "black" if tag in ("rect", "polygon", "path") else "none")
        stroke = el.get("stroke", "none")
        dark = lambda c: c not in ("none", "white", "#fff", "#ffffff", "transparent")  # noqa: E731
        # strokes are rasterised as hairlines (CAD exports use them for annotations); filled shapes carry walls
        sw = max(1, int(round(f(el.get("stroke-width"), 1))))
        if tag == "rect" and el is not root and el.get("width") != "100%":
            x, y, w, h = f(el.get("x")), f(el.get("y")), f(el.get("width")), f(el.get("height"))
            if dark(fill):
                cv2.rectangle(img, P(x, y), P(x + w, y + h), 0, -1)
            elif dark(stroke):
                cv2.rectangle(img, P(x, y), P(x + w, y + h), 0, sw)
        elif tag == "line":
            cv2.line(img, P(f(el.get("x1")), f(el.get("y1"))), P(f(el.get("x2")), f(el.get("y2"))), 0, sw)
        elif tag in ("polyline", "polygon", "path"):
            if tag == "path":
                pts = _path_points(el.get("d", ""))
            else:
                nums = [float(v) for v in re.findall(_NUM, el.get("points", ""))]
                pts = list(zip(nums[0::2], nums[1::2]))
            if len(pts) >= 2:
                arr = np.array([P(x, y) for x, y in pts], np.int32)
                if tag != "polyline" and dark(fill):
                    cv2.fillPoly(img, [arr], 0)
                else:
                    cv2.polylines(img, [arr], tag == "polygon", 0, sw)
        elif tag == "text":
            txt = "".join(el.itertext()).strip()
            if txt:
                x, y = P(f(el.get("x")), f(el.get("y")))
                texts.append(TextSpan(txt, x, y - f(el.get("font-size"), 12) * scale / 3, f(el.get("font-size"), 12) * scale))
        for ch in el:
            walk(ch, tx, ty)

    walk(root)
    mpu = root.get("data-metres-per-unit")
    d = FloorDrawing(image=img, texts=texts, source="svg")
    if mpu:
        d.m_per_px, d.scale_source = f(mpu) / scale, "drawing"
    return d


def _path_points(d: str) -> list[tuple[float, float]]:
    """Absolute/relative M, L, H, V, Z commands (curves are approximated by their end points)."""
    pts: list[tuple[float, float]] = []
    x = y = 0.0
    for cmd, args in re.findall(r"([MLHVZCSQTAmlhvzcsqta])([^MLHVZCSQTAmlhvzcsqta]*)", d):
        nums = [float(v) for v in re.findall(_NUM, args)]
        rel = cmd.islower()
        c = cmd.upper()
        if c in ("M", "L", "T"):
            for i in range(0, len(nums) - 1, 2):
                x, y = (x + nums[i], y + nums[i + 1]) if rel else (nums[i], nums[i + 1])
                pts.append((x, y))
        elif c == "H":
            for v in nums:
                x = x + v if rel else v
                pts.append((x, y))
        elif c == "V":
            for v in nums:
                y = y + v if rel else v
                pts.append((x, y))
        elif c in ("C", "S", "Q", "A") and len(nums) >= 2:
            x, y = (x + nums[-2], y + nums[-1]) if rel else (nums[-2], nums[-1])
            pts.append((x, y))
    return pts
