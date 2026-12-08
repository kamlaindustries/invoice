"""Layout/PDF tests (no Django needed)."""
import datetime
import unittest
from decimal import Decimal as D
from types import SimpleNamespace as NS

from billing import gst, sheet
from billing.pdf import render_pdf

COMPANY = NS(name="KAMLA INDUSTRIES", gstin="22AEJFS4748E1Z0", address="Line 1\nLine 2",
             phone="99999", logo_file_path=None, logo_url=None)


def build(itype, n_items=2):
    items = []
    for i in range(n_items):
        c = gst.calc_line(10 + i, D("5.5"), 6, 6, 12, itype)
        items.append(NS(description=f"Item {i}", hsn="6815", quantity=D(10 + i), unit="Pcs",
                        rate=D("5.5"), cgst_rate=D(6), sgst_rate=D(6), igst_rate=D(12), **c))
    calc = gst.calc_invoice([dict(i.__dict__) for i in items], 100, itype)
    inv = NS(cust_name="x co", cust_add="road", cust_place="city", cust_gstin="",
             invoice_num="INV/26-27/1", date=datetime.date(2026, 12, 6), invoice_type=itype,
             place_of_supply="Chhattisgarh (22)", freight_charges=D(100),
             grand_total=calc["grand_total"])
    return sheet.build_sheet(inv, items, COMPANY), inv


class SheetTests(unittest.TestCase):
    def test_every_row_spans_60_columns(self):
        for itype in gst.INVOICE_TYPES:
            for n in (0, 1, 5, 20):
                s, _ = build(itype, n)
                for row in s.rows:
                    self.assertEqual(sum(c.colspan for c in row.cells), sheet.GRID,
                                     (itype, n))

    def test_columns_follow_tax_type(self):
        s, _ = build(gst.IGST)
        text = " ".join(t for r in s.rows for c in r.cells for line in c.lines for t, _ in line)
        self.assertIn("IGST Amt.", text)
        self.assertNotIn("CGST Amt.", text)
        s, _ = build(gst.CGST_SGST)
        text = " ".join(t for r in s.rows for c in r.cells for line in c.lines for t, _ in line)
        self.assertIn("CGST Amt.", text)
        self.assertIn("SGST Amt.", text)
        self.assertNotIn("IGST Amt.", text)


class PdfTests(unittest.TestCase):
    def test_pdf_is_produced(self):
        for itype in gst.INVOICE_TYPES:
            s, _ = build(itype)
            data = render_pdf([s, s])
            self.assertTrue(data.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
