"""
OBSOLETE watermark for locked (superseded) revisions - decided 12 Dec 2026.

The stored PDF in data/drawings/_history is never changed: it stays the controlled record. The
watermark is put on the copy that is shown or downloaded, every time a locked revision is opened.

Every page gets a large, light red diagonal "OBSOLETE" and a line along the bottom edge:
"OBSOLETE - superseded by Rev B on 12-Dec-2026. For reference only, not for production."

Upload date (14 Dec 2026): every revision, current or old, is shown / downloaded with a small line in
the top margin: "Uploaded on 14-Dec-2026". Same rule - the stored file is not changed.
"""
from __future__ import annotations

import io
import logging
import math

log = logging.getLogger("drawing")

WORD = "OBSOLETE"
# Helvetica-Bold advance widths (1/1000 em) for the letters of WORD - to centre it without a font file.
_HB = {"O": 778, "B": 722, "S": 667, "L": 611, "E": 667, "T": 611}
_WORD_EM = sum(_HB[c] for c in WORD) / 1000.0


def _pdf_text(s: str) -> str:
    """Plain ASCII text for a PDF string literal."""
    s = s.encode("ascii", "replace").decode("ascii")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _overlay_ops(w: float, h: float, x0: float, y0: float, note: str) -> bytes:
    diag = math.hypot(w, h)
    size = max(24.0, min(220.0, diag * 0.62 / _WORD_EM))
    ang = math.atan2(h, w)
    c, s = math.cos(ang), math.sin(ang)
    half = size * _WORD_EM / 2
    cap = size * 0.36                              # half the cap height: centre the letters vertically
    cx, cy = x0 + w / 2, y0 + h / 2
    tx = cx - half * c + cap * s
    ty = cy - half * s - cap * c
    small = max(6.0, min(11.0, w / 90))
    ops = (
        "q /DCWMgs gs 0.80 0.06 0.06 rg 0.80 0.06 0.06 RG "
        f"BT /DCWMf1 {size:.2f} Tf 2 Tr {max(1.0, size / 60):.2f} w "
        f"{c:.5f} {s:.5f} {-s:.5f} {c:.5f} {tx:.2f} {ty:.2f} Tm ({WORD}) Tj ET Q\n"
        "q 0.80 0.06 0.06 rg "
        f"BT /DCWMf1 {small:.2f} Tf 1 0 0 1 {x0 + 12:.2f} {y0 + 8:.2f} Tm ({_pdf_text(note)}) Tj ET Q\n"
    )
    return ops.encode("ascii")


def _top_ops(w: float, h: float, x0: float, y0: float, text: str) -> bytes:
    """Small dark text in the top margin, left side (the drawing frame usually starts ~10 pt in)."""
    size = max(9.0, min(12.0, max(w, h) * 0.0125))   # ~10.5 pt on A4 and A3
    y = y0 + h - size - 1.0
    return ("q 0.15 0.15 0.15 rg "
            f"BT /DCWMf1 {size:.2f} Tf 1 0 0 1 {x0 + 12:.2f} {y:.2f} Tm ({_pdf_text(text)}) Tj ET Q\n").encode("ascii")


def obsolete(content: bytes, note: str, top: str | None = None) -> bytes:
    """OBSOLETE watermark on every page (plus the upload line, if given). Raises if the PDF can't be read."""
    return stamp(content, top=top, obsolete_note=note)


def stamp(content: bytes, top: str | None = None, obsolete_note: str | None = None) -> bytes:
    """Return a copy of the PDF with the top line and/or the OBSOLETE watermark on every page."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                               RectangleObject)
    from pypdf import PageObject

    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        reader.decrypt("")                          # drawings with an owner password only (no open password)
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica-Bold"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    gstate = DictionaryObject({
        NameObject("/Type"): NameObject("/ExtGState"),
        NameObject("/ca"): FloatObject(0.22), NameObject("/CA"): FloatObject(0.40),
    })
    for page in reader.pages:
        box = page.cropbox
        x0, y0 = float(box.left), float(box.bottom)
        w, h = float(box.width), float(box.height)
        rot = (page.get("/Rotate") or 0) % 360
        overlay = PageObject.create_blank_page(width=float(page.mediabox.width), height=float(page.mediabox.height))
        overlay.mediabox = RectangleObject(page.mediabox)
        overlay[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/DCWMf1"): font}),
            NameObject("/ExtGState"): DictionaryObject({NameObject("/DCWMgs"): gstate}),
        })
        def ops(ww: float, hh: float, xx: float, yy: float) -> bytes:
            out = b""
            if obsolete_note:
                out += _overlay_ops(ww, hh, xx, yy, obsolete_note)
            if top:
                out += _top_ops(ww, hh, xx, yy, top)
            return out

        stream = DecodedStreamObject()
        if rot in (90, 270):
            # Turned pages: draw in the turned frame so the text reads the right way up on screen.
            m = f"0 1 -1 0 {x0 + w:.2f} {y0:.2f} cm" if rot == 90 else f"0 -1 1 0 {x0:.2f} {y0 + h:.2f} cm"
            stream.set_data(f"q {m}\n".encode() + ops(h, w, 0, 0) + b"Q\n")
        elif rot == 180:
            stream.set_data(f"q -1 0 0 -1 {x0 + w:.2f} {y0 + h:.2f} cm\n".encode() + ops(w, h, 0, 0) + b"Q\n")
        else:
            stream.set_data(ops(w, h, x0, y0))
        overlay[NameObject("/Contents")] = writer._add_object(stream)
        page.merge_page(overlay, over=True)
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
