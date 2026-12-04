"""Text: OCR for raster drawings (optional Tesseract), label assignment and keyword classification."""
from __future__ import annotations

import re
import shutil

import numpy as np

from app.building_ai.document_parser import TextSpan

# keyword -> (object kind, room_type); EN / RU / KK
KEYWORDS: list[tuple[str, str, str]] = [
    (r"STAIR|ЛЕСТН|САТЫ|БАСПАЛДАҚ", "stairs", "stairs"),
    (r"\bLIFT\b|ELEVATOR|ЛИФТ", "elevator", "elevator"),
    (r"CORRIDOR|HALLWAY|КОРИДОР|ДӘЛІЗ", "corridor", "corridor"),
    (r"SERVER|СЕРВЕР", "room", "server"),
    (r"ELECTR|ЭЛЕКТР|ЩИТОВ", "room", "electrical"),
    (r"KITCHEN|КУХН|АС ҮЙ|KITCHENETTE", "room", "kitchen"),
    (r"MEETING|CONFERENCE|ПЕРЕГОВОР|КОНФЕРЕН", "room", "meeting"),
    (r"RECEPTION|LOBBY|ХОЛЛ|РЕСЕПШ|ВЕСТИБЮЛ", "room", "reception"),
    (r"ARCHIVE|АРХИВ|МҰРАҒАТ", "room", "archive"),
    (r"STORAGE|STORE|СКЛАД|КЛАДОВ|ҚОЙМА", "room", "storage"),
    (r"TECHNICAL|ТЕХНИЧ|PRINT", "room", "technical"),
    (r"MECHANICAL|VENT|ВЕНТ", "room", "mechanical"),
    (r"WORKSPACE|OPEN SPACE|ОПЕНСПЕЙС", "room", "workspace"),
    (r"OFFICE|КАБИНЕТ|ОФИС|КЕҢСЕ", "room", "office"),
    (r"\bWC\b|TOILET|САНУЗ|ДӘРЕТХАНА", "room", "utility"),
    (r"SHAFT|ШАХТ", "room", "shaft"),
]
EXIT_RE = re.compile(r"EXIT|ENTRANCE|ВЫХОД|ВХОД|ШЫҒУ|КІРУ", re.I)
NOISE_RE = re.compile(r"PLAN\b|SCALE|МАСШТАБ|1\s*:\s*\d+|GENERATED|DRAWING|ЧЕРТЁЖ|SAMPLE", re.I)


def tesseract_available() -> bool:
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


def ocr_spans(gray: np.ndarray) -> tuple[list[TextSpan], str | None]:
    """Word boxes from Tesseract (eng+rus+kaz when installed). Returns (spans, note)."""
    if not tesseract_available():
        return [], "OCR unavailable (Tesseract not installed) - room names must be entered manually."
    import pytesseract

    langs = [lang for lang in ("eng", "rus", "kaz") if lang in pytesseract.get_languages(config="")] or ["eng"]
    try:
        data = pytesseract.image_to_data(gray, lang="+".join(langs), output_type=pytesseract.Output.DICT,
                                         config="--psm 11")
    except Exception as e:  # noqa: BLE001
        return [], f"OCR failed: {e}"
    spans = []
    for i, word in enumerate(data["text"]):
        word = (word or "").strip()
        if len(word) >= 2 and float(data["conf"][i]) >= 55:
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            spans.append(TextSpan(word, x + w / 2, y + h / 2, h))
    return _merge_words(spans), None


def _merge_words(spans: list[TextSpan]) -> list[TextSpan]:
    """Join OCR words on the same line that are close together ("SERVER" + "ROOM")."""
    spans = sorted(spans, key=lambda s: (round(s.y / max(s.h, 1)), s.x))
    out: list[TextSpan] = []
    for s in spans:
        if out and abs(out[-1].y - s.y) < 0.6 * s.h and 0 < s.x - out[-1].x < (len(out[-1].text) + len(s.text)) * s.h:
            p = out[-1]
            out[-1] = TextSpan(f"{p.text} {s.text}", (p.x + s.x) / 2, (p.y + s.y) / 2, max(p.h, s.h))
        else:
            out.append(s)
    return out


def classify_label(label: str) -> tuple[str | None, str | None]:
    up = label.upper()
    for pat, kind, rtype in KEYWORDS:
        if re.search(pat, up):
            return kind, rtype
    return None, None


def is_noise(text: str) -> bool:
    return bool(NOISE_RE.search(text))
