"""
OBSOLETE watermark for locked (superseded) revisions - decided 12 Dec 2026.

The stored PDF in data/drawings/_history is never changed: it stays the controlled record. The
watermark is put on the copy that is shown or downloaded, every time a locked revision is opened.

Every page gets a large, light red diagonal "OBSOLETE" and a line along the bottom edge:
"OBSOLETE - superseded by Rev B on 12-Dec-2026. For reference only, not for production."

Upload date (14 Dec 2026): every revision, current or old, is shown / downloaded with a small line in
the top margin: "Uploaded on 14-Dec-2026". Same rule - the stored file is not changed.

Downloaded by (15 Dec 2026): a downloaded copy also gets, in the top-right margin,
"Downloaded by <name> on 15-Dec-2026 14:32" - so every printed / forwarded copy shows who took it and when.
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


# Helvetica (regular) widths - the upload / downloaded-by lines are plain text, not bold (15 Dec 2026).
_HW = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
       556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
       500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
       556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
       278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]

# Size of the upload / downloaded-by lines: small, ~8 pt on A4 and A3 (15 Dec 2026: "less in size, not bold").
def _line_size(w: float, h: float) -> float:
    return max(7.0, min(9.0, max(w, h) * 0.0095))


def _text_width(s: str, size: float) -> float:
    s = s.encode("ascii", "replace").decode("ascii")
    return sum(_HW[ord(c) - 32] if 32 <= ord(c) <= 126 else 556 for c in s) * size / 1000.0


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
    size = _line_size(w, h)
    y = y0 + h - size * 0.72 - 1.2          # as high as possible: above the drawing frame line
    return _label(x0 + 12, y, size, text)


def _label(x: float, y: float, size: float, text: str) -> bytes:
    """Plain (not bold) black text on a small white strip, so a drawing frame line under it does not strike it through."""
    tw = _text_width(text, size)
    return ("q 1 1 1 rg "
            f"{x - 2:.2f} {y - size * 0.22:.2f} {tw + 4:.2f} {size * 0.98:.2f} re f "
            "0 0 0 rg "
            f"BT /DCWMf2 {size:.2f} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({_pdf_text(text)}) Tj ET Q\n").encode("ascii")


def _corner_ops(w: float, h: float, x0: float, y0: float, text: str) -> bytes:
    """Same size and colour (black) as the upload line, top-right margin, right-aligned."""
    size = _line_size(w, h)
    tw = _text_width(text, size)
    if tw > w * 0.6:                                 # very long name on a small page: shrink to fit
        size = max(6.0, size * w * 0.6 / tw)
        tw = _text_width(text, size)
    x = max(x0 + 12, x0 + w - 12 - tw)
    y = y0 + h - _line_size(w, h) * 0.72 - 1.2
    return _label(x, y, size, text)


def obsolete(content: bytes, note: str, top: str | None = None, corner: str | None = None) -> bytes:
    """OBSOLETE watermark on every page (plus the upload / downloaded-by lines, if given). Raises if the PDF can't be read."""
    return stamp(content, top=top, obsolete_note=note, corner=corner)


def stamp(content: bytes, top: str | None = None, obsolete_note: str | None = None,
          corner: str | None = None) -> bytes:
    """Return a copy of the PDF with the top line, the top-right line and/or the OBSOLETE watermark on every page."""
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
    font2 = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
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
            NameObject("/Font"): DictionaryObject({NameObject("/DCWMf1"): font, NameObject("/DCWMf2"): font2}),
            NameObject("/ExtGState"): DictionaryObject({NameObject("/DCWMgs"): gstate}),
        })
        def ops(ww: float, hh: float, xx: float, yy: float) -> bytes:
            out = b""
            if obsolete_note:
                out += _overlay_ops(ww, hh, xx, yy, obsolete_note)
            if top:
                out += _top_ops(ww, hh, xx, yy, top)
            if corner:
                out += _corner_ops(ww, hh, xx, yy, corner)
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
