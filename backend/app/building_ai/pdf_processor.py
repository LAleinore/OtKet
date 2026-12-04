"""PDF pages -> raster floor drawings with the vector text layer and the stated scale (e.g. 1:100)."""
from __future__ import annotations

import re

import numpy as np

from app.building_ai.document_parser import FloorDrawing, InvalidDocument, TextSpan

TARGET_PX = 2400
MAX_PAGES = 20
PT_TO_M = 0.0254 / 72  # one PDF point on paper, in metres


def process_pdf(data: bytes) -> list[FloorDrawing]:
    import fitz  # PyMuPDF

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001 - library raises many types
        raise InvalidDocument(f"Invalid PDF: {e}") from None
    if doc.needs_pass:
        raise InvalidDocument("The PDF is password protected.")
    out: list[FloorDrawing] = []
    try:
        for i, page in enumerate(doc):
            if i >= MAX_PAGES:
                break
            zoom = min(6.0, TARGET_PX / max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False, colorspace=fitz.csGRAY)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
            if (img < 128).mean() < 0.002:  # blank page
                continue
            spans: list[TextSpan] = []
            for block in page.get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for sp in line.get("spans", []):
                        t = sp.get("text", "").strip()
                        if not t:
                            continue
                        x0, y0, x1, y1 = sp["bbox"]
                        spans.append(TextSpan(t, (x0 + x1) / 2 * zoom, (y0 + y1) / 2 * zoom, (y1 - y0) * zoom))
            page_text = " ".join(s.text for s in spans)
            d = FloorDrawing(image=img, texts=spans, source=f"page {i + 1}")
            m = re.search(r"\b1\s*:\s*(\d{2,4})\b", page_text)
            if m:
                d.m_per_px = int(m.group(1)) * PT_TO_M / zoom
                d.scale_source = "drawing"
                d.notes.append(f"Scale 1:{m.group(1)} read from the drawing text.")
            if not spans:
                d.notes.append("No text layer (scanned page) - room names need OCR or manual entry.")
                from app.building_ai.text_recognition import ocr_spans

                ocr, note = ocr_spans(img)
                d.texts = ocr
                if note:
                    d.notes.append(note)
            out.append(d)
    finally:
        doc.close()
    return out
