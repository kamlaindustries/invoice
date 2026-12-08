"""PDF renderer for the invoice sheet (ReportLab - pure pip install, no system
libraries needed, works the same on Windows / Linux / macOS).

It draws exactly the grid produced by `sheet.build_sheet()`, i.e. the same
60-column layout the HTML preview uses.
"""
import os
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from .sheet import GRID, Sheet

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
FONT = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
FONT_SIZE = 7.2
LEADING = 8.8
PAD_X = 2
PAD_Y = 2.4            # 8.8 leading + 2*2.4 padding ~= 13.6pt ~= 18px single row
LINE_WIDTH = 0.5
PX = 0.75              # 1 CSS px in points
PAGE_MARGIN = 6 * mm

_fonts_ready = False


def _register_fonts():
    global _fonts_ready
    if _fonts_ready:
        return
    pdfmetrics.registerFont(TTFont(FONT, os.path.join(FONT_DIR, "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD,
                                  italic=FONT, boldItalic=FONT_BOLD)
    _fonts_ready = True


def _style(align):
    return ParagraphStyle(
        f"cell-{align}", fontName=FONT, fontSize=FONT_SIZE, leading=LEADING,
        alignment={"left": TA_LEFT, "center": TA_CENTER, "right": TA_RIGHT}[align])


def _markup(lines):
    out = []
    for runs in lines:
        text = "".join(f"<b>{escape(t)}</b>" if bold and t else escape(t)
                       for t, bold in runs)
        out.append(text or "&nbsp;")
    return "<br/>".join(out)


def _company_flowable(cell, width):
    para = Paragraph(_markup(cell.lines), _style("left"))
    path = cell.logo_path
    if path and os.path.exists(path):
        try:
            from PIL import Image as PILImage
            with PILImage.open(path) as im:
                w, h = im.size
            max_w, max_h = 22 * mm, 15 * mm
            scale = min(max_w / w, max_h / h)
            img = Image(path, width=w * scale, height=h * scale)
            gap = 3
            inner = Table([[img, para]], colWidths=[img.drawWidth + gap,
                                                   width - img.drawWidth - gap - 2 * PAD_X])
            inner.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]))
            return inner
        except Exception:      # unreadable logo -> just skip it
            pass
    return para


def sheet_to_table(sheet: Sheet, total_width):
    """Turn a Sheet into one ReportLab Table spanning `total_width` points."""
    col_w = total_width / GRID
    data, heights, cmds = [], [], []
    r = 0
    for row in sheet.rows:
        flow_row = [""] * GRID
        col = 0
        for cell in row.cells:
            c0, c1 = col, col + cell.colspan - 1
            if cell.kind == "company":
                flow_row[c0] = _company_flowable(cell, col_w * cell.colspan)
            else:
                flow_row[c0] = Paragraph(_markup(cell.lines), _style(cell.align))
            if cell.colspan > 1:
                cmds.append(("SPAN", (c0, r), (c1, r)))
            cmds.append(("VALIGN", (c0, r), (c1, r), cell.valign.upper()))
            # a shared edge is drawn when either neighbour wants it (CSS collapse)
            if cell.top:
                cmds.append(("LINEABOVE", (c0, r), (c1, r), LINE_WIDTH, "black"))
            if cell.bottom:
                cmds.append(("LINEBELOW", (c0, r), (c1, r), LINE_WIDTH, "black"))
            if cell.left:
                cmds.append(("LINEBEFORE", (c0, r), (c0, r), LINE_WIDTH, "black"))
            if cell.right:
                cmds.append(("LINEAFTER", (c1, r), (c1, r), LINE_WIDTH, "black"))
            col += cell.colspan
        assert col == GRID, f"row {r} spans {col} columns, expected {GRID}"
        data.append(flow_row)
        # only rows that are *meant* to be tall get a fixed height; the rest
        # size themselves to their content (so wrapped text never gets clipped)
        heights.append(row.height * PX if row.height and row.height > 24 else None)
        r += 1

    table = Table(data, colWidths=[col_w] * GRID, rowHeights=heights)
    table.setStyle(TableStyle(cmds + [
        ("LEFTPADDING", (0, 0), (-1, -1), PAD_X),
        ("RIGHTPADDING", (0, 0), (-1, -1), PAD_X),
        ("TOPPADDING", (0, 0), (-1, -1), PAD_Y),
        ("BOTTOMPADDING", (0, 0), (-1, -1), PAD_Y),
    ]))
    return table


def render_pdf(sheets, title="Invoice"):
    """Render one or more sheets (e.g. Original + Duplicate copy) into PDF bytes.

    Sheets are stacked on the page; a sheet that would not fit in the remaining
    space moves to the next page as a whole."""
    _register_fonts()
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=title, author="",
                            leftMargin=PAGE_MARGIN, rightMargin=PAGE_MARGIN,
                            topMargin=PAGE_MARGIN, bottomMargin=PAGE_MARGIN)
    width = A4[0] - 2 * PAGE_MARGIN
    story = []
    for i, sheet in enumerate(sheets):
        if i:
            story.append(Spacer(1, 7 * mm))
        story.append(KeepTogether([sheet_to_table(sheet, width)]))
    doc.build(story)
    return buf.getvalue()
