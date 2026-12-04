"""Synthetic sample blueprints (2-floor office, 30 m x 14 m) used by the demo and the tests.

The same metric layout is exported as a vector PDF (1:100, with text), a raster PNG "scan"
(slightly rotated, no text layer), a DXF (layers per floor, metres) and an SVG.
These are generated drawings for demonstration - not a real building.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

W, H = 30.0, 14.0          # outline, metres
EXT_T, INT_T = 0.30, 0.15  # wall thickness
DOOR = 0.9
CORR_Y0, CORR_Y1 = 6.0, 8.0


@dataclass
class Space:
    name: str
    x0: float
    y0: float
    x1: float
    y1: float
    kind: str = "room"            # room | corridor | stairs | elevator
    door: tuple | None = None     # (x, y, orientation 'h'|'v') door centre on a wall


@dataclass
class FloorSpec:
    number: int
    title: str
    spaces: list[Space] = field(default_factory=list)
    exits: list[tuple[float, float, str, str]] = field(default_factory=list)  # (x, y, 'h'|'v', label)


def _row(top: bool, items: list[tuple[str, float, float, str]]) -> list[Space]:
    out = []
    for name, x0, x1, kind in items:
        y0, y1 = (0.0, CORR_Y0) if top else (CORR_Y1, H)
        if kind == "elevator":
            y1 = CORR_Y1 + 2.5
        door_y = CORR_Y0 if top else CORR_Y1
        out.append(Space(name, x0, y0, x1, y1, kind, ((x0 + x1) / 2, door_y, "h")))
    return out


def _store_below_lift() -> Space:
    """Small store room under the lift shaft, entered from the neighbouring office (door in the x=25 wall).
    Without a door it would be a sealed room with no evacuation route."""
    return Space("STORE", 25.0, CORR_Y1 + 2.5, 27.5, H, "room", (25.0, (CORR_Y1 + 2.5 + H) / 2, "v"))


def floor_specs() -> list[FloorSpec]:
    bottom = [("STAIR A", 0, 4, "stairs"), ("KITCHEN", 4, 10, "room"), ("STORAGE", 10, 15, "room"),
              ("ELECTRICAL ROOM", 15, 20, "room"), ("OFFICE 103", 20, 25, "room"), ("LIFT", 25, 27.5, "elevator"),
              ("STAIR B", 27.5, 30, "stairs")]
    f1 = FloorSpec(1, "FLOOR 1 PLAN")
    f1.spaces = _row(True, [("RECEPTION", 0, 8, "room"), ("OFFICE 101", 8, 14, "room"), ("OFFICE 102", 14, 20, "room"),
                            ("SERVER ROOM", 20, 25, "room"), ("MEETING ROOM", 25, 30, "room")])
    f1.spaces += _row(False, bottom)
    f1.spaces.append(_store_below_lift())
    f1.spaces.append(Space("CORRIDOR", 0, CORR_Y0, W, CORR_Y1, "corridor"))
    f1.exits = [(0.0, 7.0, "v", "EXIT"), (W, 7.0, "v", "EXIT"), (3.0, 0.0, "h", "MAIN ENTRANCE")]

    bottom2 = [(n.replace("KITCHEN", "ARCHIVE").replace("OFFICE 103", "OFFICE 203").replace("STORAGE", "PRINT ROOM")
                .replace("ELECTRICAL ROOM", "TECHNICAL ROOM"), a, b, k) for n, a, b, k in bottom]
    f2 = FloorSpec(2, "FLOOR 2 PLAN")
    f2.spaces = _row(True, [("OFFICE 201", 0, 8, "room"), ("OFFICE 202", 8, 14, "room"),
                            ("OPEN WORKSPACE", 14, 25, "room"), ("CONFERENCE ROOM", 25, 30, "room")])
    f2.spaces += _row(False, bottom2)
    f2.spaces.append(_store_below_lift())
    f2.spaces.append(Space("CORRIDOR", 0, CORR_Y0, W, CORR_Y1, "corridor"))
    f2.exits = []
    return [f1, f2]


# ----------------------------------------------------------------------------- wall geometry
def _wall_rects(fl: FloorSpec) -> list[tuple[float, float, float, float]]:
    """Wall rectangles (x0, y0, x1, y1) with door/exit gaps cut out."""
    gaps_h: list[tuple[float, float, float]] = []  # (y, xa, xb)
    gaps_v: list[tuple[float, float, float]] = []  # (x, ya, yb)
    for s in fl.spaces:
        if s.door:
            x, y, o = s.door
            (gaps_h if o == "h" else gaps_v).append((y, x - DOOR / 2, x + DOOR / 2) if o == "h" else (x, y - DOOR / 2, y + DOOR / 2))
    for x, y, o, _ in fl.exits:
        if o == "h":
            gaps_h.append((y, x - 0.6, x + 0.6))
        else:
            gaps_v.append((x, y - 0.6, y + 0.6))

    segs_h: list[tuple[float, float, float, float]] = []  # (y, x0, x1, t)
    segs_v: list[tuple[float, float, float, float]] = []
    segs_h += [(0, 0, W, EXT_T), (H, 0, W, EXT_T)]
    segs_v += [(0, 0, H, EXT_T), (W, 0, H, EXT_T)]
    segs_h += [(CORR_Y0, 0, W, INT_T), (CORR_Y1, 0, W, INT_T)]
    xs_top = sorted({s.x1 for s in fl.spaces if s.y0 == 0 and s.x1 < W})
    xs_bot = sorted({s.x1 for s in fl.spaces if s.y0 == CORR_Y1 and s.x1 < W})
    segs_v += [(x, 0, CORR_Y0, INT_T) for x in xs_top]
    segs_v += [(x, CORR_Y1, H, INT_T) for x in xs_bot]
    for s in fl.spaces:  # elevator shaft bottom wall and the small room below it
        if s.kind == "elevator":
            segs_h.append((s.y1, s.x0, s.x1, INT_T))

    rects = []
    for y, a, b, t in segs_h:
        cuts = sorted((ga, gb) for gy, ga, gb in gaps_h if abs(gy - y) < 1e-6 and gb > a and ga < b)
        cur = a
        for ga, gb in cuts:
            if ga > cur:
                rects.append((cur, y - t / 2, ga, y + t / 2))
            cur = max(cur, gb)
        if cur < b:
            rects.append((cur, y - t / 2, b, y + t / 2))
    for x, a, b, t in segs_v:
        cuts = sorted((ga, gb) for gx, ga, gb in gaps_v if abs(gx - x) < 1e-6 and gb > a and ga < b)
        cur = a
        for ga, gb in cuts:
            if ga > cur:
                rects.append((x - t / 2, cur, x + t / 2, ga))
            cur = max(cur, gb)
        if cur < b:
            rects.append((x - t / 2, cur, x + t / 2, b))
    return rects


def _thin_lines(fl: FloorSpec) -> list[tuple[float, float, float, float]]:
    """Stair treads, lift cross and door swing chords (thin annotation lines)."""
    lines = []
    for s in fl.spaces:
        if s.kind == "stairs":
            y = s.y0 + 1.2
            while y < s.y1 - 0.6:
                lines.append((s.x0 + 0.4, y, s.x1 - 0.4, y))
                y += 0.35
        elif s.kind == "elevator":
            lines += [(s.x0 + 0.3, s.y0 + 0.3, s.x1 - 0.3, s.y1 - 0.3), (s.x1 - 0.3, s.y0 + 0.3, s.x0 + 0.3, s.y1 - 0.3)]
        if s.door and s.kind != "corridor":
            x, y, o = s.door
            if o == "h":
                d = -1 if s.y0 >= CORR_Y1 else 1
                lines.append((x - DOOR / 2, y, x - DOOR / 2, y - d * DOOR))  # door leaf
            else:
                d = 1 if x <= s.x0 else -1  # leaf swings into the space
                lines.append((x, y - DOOR / 2, x + d * DOOR, y - DOOR / 2))
    return lines


def _texts(fl: FloorSpec) -> list[tuple[str, float, float, float]]:
    out = [(s.name, (s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2, 0.45 if s.kind != "elevator" else 0.3)
           for s in fl.spaces]
    for x, y, o, label in fl.exits:
        tx = x + (1.2 if x <= 0 else -1.2 if x >= W else 0)
        ty = y + (0.9 if y <= 0 else 0)
        out.append((label, tx, ty, 0.35))
    return out


# ----------------------------------------------------------------------------- exporters
def make_pdf() -> bytes:
    import fitz  # PyMuPDF

    k = 72 / 25.4 * 10  # 1:100 -> 1 m = 10 mm = 28.35 pt
    doc = fitz.open()
    for fl in floor_specs():
        page = doc.new_page(width=1191, height=842)  # A3 landscape
        ox, oy = 90, 160
        page.insert_text((ox, 70), f"{fl.title}", fontsize=22)
        page.insert_text((ox, 100), "SAMPLE OFFICE BUILDING - SCALE 1:100 - GENERATED DEMO DRAWING", fontsize=10)
        for x0, y0, x1, y1 in _wall_rects(fl):
            page.draw_rect(fitz.Rect(ox + x0 * k, oy + y0 * k, ox + x1 * k, oy + y1 * k), color=(0, 0, 0),
                           fill=(0, 0, 0), width=0)
        for x0, y0, x1, y1 in _thin_lines(fl):
            page.draw_line((ox + x0 * k, oy + y0 * k), (ox + x1 * k, oy + y1 * k), color=(0.2, 0.2, 0.2), width=0.6)
        for text, x, y, size in _texts(fl):
            fs = size * k * 0.55
            tw = fitz.get_text_length(text, fontsize=fs)
            page.insert_text((ox + x * k - tw / 2, oy + y * k + fs / 3), text, fontsize=fs, color=(0.1, 0.1, 0.1))
    data = doc.tobytes()
    doc.close()
    return data


def make_png(floor: int = 1, rotate_deg: float = 1.5, noise: bool = True) -> bytes:
    """Raster 'scan' of one floor: no text layer, slight rotation and noise."""
    import cv2
    import fitz
    import numpy as np

    doc = fitz.open(stream=make_pdf(), filetype="pdf")
    pix = doc[floor - 1].get_pixmap(dpi=110, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()
    doc.close()
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    if rotate_deg:
        h, w = gray.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rotate_deg, 1.0)
        gray = cv2.warpAffine(gray, m, (w, h), borderValue=255)
    if noise:
        rng = np.random.default_rng(7)
        gray = np.clip(gray.astype(np.int16) + rng.normal(0, 9, gray.shape), 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".png", gray)
    return buf.tobytes()


def make_dxf() -> bytes:
    import ezdxf

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6  # metres
    msp = doc.modelspace()
    for fl in floor_specs():
        p = f"FLOOR{fl.number}_"
        for layer in ("A-WALL", "A-ANNO", "A-STAIR"):
            if p + layer not in doc.layers:
                doc.layers.add(p + layer)
        for x0, y0, x1, y1 in _wall_rects(fl):  # DXF y axis points up -> mirror
            msp.add_lwpolyline([(x0, -y0), (x1, -y0), (x1, -y1), (x0, -y1)], close=True,
                               dxfattribs={"layer": p + "A-WALL"})
        for x0, y0, x1, y1 in _thin_lines(fl):
            msp.add_line((x0, -y0), (x1, -y1), dxfattribs={"layer": p + "A-STAIR"})
        for text, x, y, size in _texts(fl):
            t = msp.add_text(text, height=size * 0.6, dxfattribs={"layer": p + "A-ANNO"})
            t.set_placement((x, -y), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
    s = io.StringIO()
    doc.write(s)
    return s.getvalue().encode("utf-8")


def make_svg(floor: int = 1) -> bytes:
    fl = floor_specs()[floor - 1]
    k = 20
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W * k + 80}" height="{H * k + 80}" '
             f'data-metres-per-unit="{1 / k}">', '<rect width="100%" height="100%" fill="white"/>',
             '<g transform="translate(40,40)">']
    for x0, y0, x1, y1 in _wall_rects(fl):
        parts.append(f'<rect x="{x0 * k:.1f}" y="{y0 * k:.1f}" width="{(x1 - x0) * k:.1f}" '
                     f'height="{(y1 - y0) * k:.1f}" fill="black"/>')
    for x0, y0, x1, y1 in _thin_lines(fl):
        parts.append(f'<line x1="{x0 * k:.1f}" y1="{y0 * k:.1f}" x2="{x1 * k:.1f}" y2="{y1 * k:.1f}" '
                     'stroke="#333" stroke-width="1"/>')
    for text, x, y, size in _texts(fl):
        parts.append(f'<text x="{x * k:.1f}" y="{y * k:.1f}" font-size="{size * k * 0.6:.1f}" '
                     f'text-anchor="middle">{text}</text>')
    parts.append(f'<text x="0" y="-12" font-size="16">{fl.title}</text></g></svg>')
    return "\n".join(parts).encode("utf-8")


SAMPLE_FILES = {
    "pdf": ("sample_office_2floors.pdf", make_pdf),
    "png": ("sample_office_floor1_scan.png", make_png),
    "dxf": ("sample_office_2floors.dxf", make_dxf),
    "svg": ("sample_office_floor1.svg", make_svg),
}


def expected_rooms(floor: int) -> set[str]:
    return {s.name for s in floor_specs()[floor - 1].spaces}


if __name__ == "__main__":  # pragma: no cover - writes sample files for manual testing
    import pathlib
    import sys

    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for kind, (name, fn) in SAMPLE_FILES.items():
        (out / name).write_bytes(fn())
        print("wrote", out / name)
