"""Single source of truth for the invoice layout.

The original invoice is a fixed 60-column grid (every <td> has a colspan that adds
up to 60). `build_sheet()` produces that grid as plain data. The HTML preview
(`_sheet.html`) and the PDF (`pdf.py`) both render *this* structure, so the two can
never drift apart.

This module has no Django imports; it works on duck-typed objects.
"""
from dataclasses import dataclass, field
from typing import List, Optional

from . import gst

GRID = 60
RUPEE = "\u20b9"
ROW_PX = 18                # nominal height of one single-line row
MIN_ITEMS_AREA_PX = 150    # items area never gets shorter than this

# column widths (out of 60) of the items table, per tax type
CGST_COLS = dict(sn=3, name=13, hsn=4, qty=4, unit=4, price=6, pct=4, amt=5, total=8)
IGST_COLS = dict(sn=3, name=15, hsn=4, qty=4, unit=4, price=7, pct=6, amt=8, total=9)


@dataclass
class Cell:
    colspan: int
    # lines -> runs -> (text, bold)
    lines: List[List[tuple]] = field(default_factory=list)
    align: str = "left"           # left | center | right
    valign: str = "middle"        # top | middle | bottom
    top: bool = True              # draw borders?
    bottom: bool = True
    left: bool = True
    right: bool = True
    kind: str = "text"            # text | company
    logo_path: Optional[str] = None
    logo_url: Optional[str] = None
    header: bool = False          # small grey column-header cell

    @property
    def style(self):
        """Inline CSS for the HTML renderer."""
        parts = [f"text-align:{self.align}", f"vertical-align:{self.valign}"]
        for edge in ("top", "bottom", "left", "right"):
            if not getattr(self, edge):
                parts.append(f"border-{edge}:none")
        return ";".join(parts)


@dataclass
class Row:
    cells: List[Cell]
    height: Optional[int] = None          # px (min height)
    css: str = ""


@dataclass
class Section:
    rows: List[Row]
    css: str = ""


@dataclass
class Sheet:
    sections: List[Section]
    invoice_type: str
    copy_label: str

    @property
    def rows(self):
        return [r for s in self.sections for r in s.rows]

    @property
    def grid_range(self):
        return range(GRID)


def summary_cols(is_igst):
    """Column spans of the tax-summary block."""
    money_w = 8 if is_igst else 7
    used = 5 + 7 + (money_w if is_igst else 2 * money_w) + money_w
    return dict(rate=5, taxable=7, amt=money_w, tax=money_w, total=10,
                label=GRID - used - 10, spacer=GRID - used)


def layout_for_js():
    """Column spans per tax type; the invoice entry form uses the same numbers."""
    return {
        gst.CGST_SGST: {"items": CGST_COLS, "summary": summary_cols(False)},
        gst.IGST: {"items": IGST_COLS, "summary": summary_cols(True)},
    }


def _t(text, bold=False):
    return [[(str(text), bold)]]


def _cap(text):
    """CSS 'capitalize' equivalent: upper-case the first letter of each word."""
    return " ".join(w[:1].upper() + w[1:] for w in str(text or "").split(" "))


def money(value):
    return f"{RUPEE} {gst.fmt_money(value)}"


def build_sheet(invoice, items, company, copy_label="Original Copy"):
    """Build the invoice grid.

    invoice  - cust_name, cust_add, cust_place, cust_gstin, invoice_num, date,
               invoice_type, place_of_supply, freight_charges, grand_total
    items    - iterable with description, hsn, quantity, unit, rate, cgst_rate,
               sgst_rate, igst_rate, taxable_value, cgst_amount, sgst_amount,
               igst_amount, total
    company  - name, gstin, address, phone, logo_file_path, logo_url
    """
    items = list(items)
    is_igst = invoice.invoice_type == gst.IGST
    sections = []

    # ---- top bar: GSTIN | TAX INVOICE | copy label ------------------------
    sections.append(Section([Row([
        Cell(20, _t(f"GSTIN : {company.gstin}"), right=False),
        Cell(20, _t("TAX INVOICE", True), align="center", left=False, right=False),
        Cell(20, _t(copy_label), align="right", left=False),
    ], height=18)]))

    # ---- company block | customer block ----------------------------------
    company_lines = [[(f"{company.name}".upper(), True)]]
    for line in (company.address or "").splitlines():
        if line.strip():
            company_lines.append([(line.strip().upper(), False)])
    if company.phone:
        company_lines.append([(f"Mob. - {company.phone}", False)])
    customer_lines = [
        [("Billed to : ", True), (_cap(invoice.cust_name), True)],
        [("Address : ", True), (str(invoice.cust_add or "").upper(), False)],
        [("Place : ", True), (str(invoice.cust_place or "").upper(), False)],
        [("GSTIN : ", True), (str(invoice.cust_gstin or "").upper(), False)],
    ]
    sections.append(Section([Row([
        Cell(30, company_lines, kind="company", valign="top",
             logo_path=company.logo_file_path, logo_url=company.logo_url),
        Cell(30, customer_lines, valign="top"),
    ], height=18)]))

    # ---- invoice no. | date | place of supply ------------------------------
    sections.append(Section([Row([
        Cell(20, _t(f"Invoice No. : {invoice.invoice_num}", True)),
        Cell(20, _t(f"Dated : {gst.fmt_date(invoice.date)}", True)),
        Cell(20, _t(f"Place of supply : {invoice.place_of_supply}", True)),
    ], height=18)]))

    # ---- column headers -----------------------------------------------------
    # (column widths are tuned so that amounts up to a few lakh never wrap)
    w = IGST_COLS if is_igst else CGST_COLS
    head = [Cell(w["sn"], _t("S.N."), header=True),
            Cell(w["name"], _t("Goods / Services supplied"), header=True),
            Cell(w["hsn"], _t("HSN/SAC"), header=True),
            Cell(w["qty"], _t("Qty"), header=True),
            Cell(w["unit"], _t("Unit"), header=True),
            Cell(w["price"], _t("List Price"), header=True)]
    if is_igst:
        head += [Cell(w["pct"], _t("IGST (%)"), header=True),
                 Cell(w["amt"], _t("IGST Amt."), header=True)]
    else:
        head += [Cell(w["pct"], _t("CGST (%)"), header=True),
                 Cell(w["amt"], _t("CGST Amt."), header=True),
                 Cell(w["pct"], _t("SGST (%)"), header=True),
                 Cell(w["amt"], _t("SGST Amt."), header=True)]
    head.append(Cell(w["total"], _t(f"Amount({RUPEE})"), header=True))
    sections.append(Section([Row(head, height=18)]))

    # ---- item rows ------------------------------------------------------------
    body = []
    for n, it in enumerate(items, 1):
        row = [Cell(w["sn"], _t(n)),
               Cell(w["name"], _t(it.description)),
               Cell(w["hsn"], _t(it.hsn)),
               Cell(w["qty"], _t(gst.fmt_qty(it.quantity))),
               Cell(w["unit"], _t(it.unit)),
               Cell(w["price"], _t(money(it.rate)))]
        if is_igst:
            row += [Cell(w["pct"], _t(f"{gst.fmt_rate(it.igst_rate)} %")),
                    Cell(w["amt"], _t(money(it.igst_amount)))]
        else:
            row += [Cell(w["pct"], _t(f"{gst.fmt_rate(it.cgst_rate)} %")),
                    Cell(w["amt"], _t(money(it.cgst_amount))),
                    Cell(w["pct"], _t(f"{gst.fmt_rate(it.sgst_rate)} %")),
                    Cell(w["amt"], _t(money(it.sgst_amount)))]
        row.append(Cell(w["total"], _t(money(it.total))))
        body.append(Row(row))
    # Keep the items area a constant minimum height (like the original sheet) by
    # adding one empty filler row with the same column spans.
    filler_px = MIN_ITEMS_AREA_PX - ROW_PX * len(items)
    if filler_px > 0:
        spans = [c.colspan for c in head]
        body.append(Row([Cell(sp, _t("\u00a0")) for sp in spans], height=filler_px,
                        css="filler"))
    sections.append(Section(body, css="inventory"))

    # ---- freight ----------------------------------------------------------------
    sections.append(Section([Row([
        Cell(GRID - 19, _t("\u00a0")),
        Cell(9, _t("Freight Charges")),
        Cell(10, _t(money(invoice.freight_charges))),
    ])]))

    # ---- tax summary ---------------------------------------------------------------
    lines = [{
        "taxable_value": it.taxable_value, "cgst_amount": it.cgst_amount,
        "sgst_amount": it.sgst_amount, "igst_amount": it.igst_amount,
        "cgst_rate": it.cgst_rate, "sgst_rate": it.sgst_rate, "igst_rate": it.igst_rate,
        "total": it.total} for it in items]
    calc = gst.calc_invoice(lines, invoice.freight_charges, invoice.invoice_type)
    slabs = calc["slabs"]

    sc = summary_cols(is_igst)
    b = sc["amt"]
    bal_head = [Cell(sc["rate"], _t("Tax Rate", True), header=True),
                Cell(sc["taxable"], _t("Taxable Amt.", True), header=True)]
    if is_igst:
        bal_head.append(Cell(b, _t("IGST Amt.", True), header=True))
    else:
        bal_head += [Cell(b, _t("CGST Amt.", True), header=True),
                     Cell(b, _t("SGST Amt.", True), header=True)]
    bal_head.append(Cell(b, _t("Total Tax", True), header=True))
    bal_head.append(Cell(sc["label"], _t("Grand Total", True), align="right",
                         bottom=False))
    bal_head.append(Cell(sc["total"],
                         _t(f"{RUPEE} {gst.fmt_money(invoice.grand_total)}", True)))
    summary_rows = [Row(bal_head, height=18)]

    def slab_row(label, s):
        cells = [Cell(sc["rate"], _t(label)), Cell(sc["taxable"], _t(money(s["taxable"])))]
        if is_igst:
            cells.append(Cell(b, _t(money(s["igst"]))))
        else:
            cells += [Cell(b, _t(money(s["cgst"]))), Cell(b, _t(money(s["sgst"])))]
        cells.append(Cell(b, _t(money(s["tax"]))))
        cells.append(Cell(sc["spacer"], _t("\u00a0"), top=False, bottom=False))
        return Row(cells, height=18)

    for s in slabs:
        summary_rows.append(slab_row(f"{gst.fmt_rate(s['rate']).rstrip('0').rstrip('.')}%", s))
    if len(slabs) > 1:
        summary_rows.append(slab_row("Total", {
            "taxable": calc["taxable"], "cgst": calc["cgst"], "sgst": calc["sgst"],
            "igst": calc["igst"], "tax": calc["total_tax"]}))
    if not slabs:   # invoice without items: keep the grid shape
        summary_rows.append(slab_row("-", {k: gst.ZERO for k in
                                           ("taxable", "cgst", "sgst", "igst", "tax")}))

    summary_rows.append(Row([Cell(60, _t("\u00a0"), top=False, bottom=False)]))
    summary_rows.append(Row([Cell(60, [[("Total amount (in words) : ", False),
                                        (gst.amount_in_words(invoice.grand_total), True)]],
                                  top=False)]))
    summary_rows.append(Row([
        Cell(30, [[("", False)], [("Receiver's Signature", False)]], valign="bottom"),
        Cell(30, [[("", False)], [("Authorised Signatory", False)]],
             valign="bottom", align="right"),
    ], height=50))
    sections.append(Section(summary_rows, css="balance"))

    return Sheet(sections=sections, invoice_type=invoice.invoice_type,
                 copy_label=copy_label)
