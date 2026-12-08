"""Pure-Python tests (no Django needed): python -m unittest billing.tests.test_gst"""
import datetime
import unittest
from decimal import Decimal as D

from billing import gst


class CalcTests(unittest.TestCase):
    def test_original_sample_invoice(self):
        # INV/23-24/1 from the old app: 2000 pcs @ 2.80, 12% GST, freight 900 -> 7172
        line = gst.calc_line(2000, D("2.80"), 6, 6, 12, gst.CGST_SGST)
        self.assertEqual(line["taxable_value"], D("5600.00"))
        self.assertEqual((line["cgst_amount"], line["sgst_amount"]), (D("336.00"), D("336.00")))
        line.update(cgst_rate=6, sgst_rate=6, igst_rate=12)
        self.assertEqual(gst.calc_invoice([line], 900, gst.CGST_SGST)["grand_total"], D("7172.00"))

    def test_igst_charges_only_igst(self):
        line = gst.calc_line(2000, D("2.80"), 6, 6, 12, gst.IGST)
        self.assertEqual((line["cgst_amount"], line["sgst_amount"]), (0, 0))
        self.assertEqual(line["igst_amount"], D("672.00"))
        self.assertEqual(line["total"], D("6272.00"))

    def test_modes_differ_by_at_most_one_paisa(self):
        # CGST and SGST are each rounded, IGST once, so e.g. 18% of 139.93 gives
        # 25.19 as IGST but 12.59 + 12.59 = 25.18 as CGST+SGST.
        a = gst.calc_line(7, D("19.99"), 9, 9, 18, gst.CGST_SGST)
        b = gst.calc_line(7, D("19.99"), 9, 9, 18, gst.IGST)
        self.assertEqual((a["cgst_amount"], a["sgst_amount"], b["igst_amount"]),
                         (D("12.59"), D("12.59"), D("25.19")))
        self.assertLessEqual(abs(a["total"] - b["total"]), D("0.01"))
        # when the split is exact both modes agree
        c = gst.calc_line(2000, D("2.80"), 6, 6, 12, gst.CGST_SGST)
        d = gst.calc_line(2000, D("2.80"), 6, 6, 12, gst.IGST)
        self.assertEqual(c["total"], d["total"])

    def test_rounding_is_half_up(self):
        self.assertEqual(gst.q2("0.005"), D("0.01"))
        self.assertEqual(gst.q2("2.675"), D("2.68"))

    def test_slabs_group_by_rate(self):
        lines = []
        for qty, rate, cg in ((1, 100, 6), (1, 200, 6), (1, 100, 9)):
            l = gst.calc_line(qty, rate, cg, cg, cg * 2, gst.CGST_SGST)
            l.update(cgst_rate=cg, sgst_rate=cg, igst_rate=cg * 2)
            lines.append(l)
        calc = gst.calc_invoice(lines, 0, gst.CGST_SGST)
        self.assertEqual([(s["rate"], s["taxable"]) for s in calc["slabs"]],
                         [(D(12), D("300.00")), (D(18), D("100.00"))])


class WordsTests(unittest.TestCase):
    def test_words(self):
        self.assertEqual(gst.amount_in_words(D("0")), "Zero Rupees")
        self.assertEqual(gst.amount_in_words(D("115")), "One Hundred Fifteen Rupees")
        self.assertEqual(gst.amount_in_words(D("100000")), "One Lakh Rupees")
        self.assertEqual(gst.amount_in_words(D("18672.50")),
                         "Eighteen Thousand Six Hundred Seventy Two Rupees and Fifty Paise")
        self.assertEqual(gst.amount_in_words(D("10000000")), "One Crore Rupees")


class GstinTests(unittest.TestCase):
    def test_checksum(self):
        self.assertTrue(gst.is_valid_gstin("22AEJFS4748E1Z0"))
        self.assertFalse(gst.is_valid_gstin("22AEJFS4748E1Z1"))
        self.assertFalse(gst.is_valid_gstin("not-a-gstin"))

    def test_tax_type_suggestion(self):
        self.assertEqual(gst.suggest_invoice_type("22", "22AEJFS4748E1Z0"), gst.CGST_SGST)
        self.assertEqual(gst.suggest_invoice_type("22", "27AEJFS4748E1Z0"), gst.IGST)
        self.assertIsNone(gst.suggest_invoice_type("22", ""))


class FinancialYearTests(unittest.TestCase):
    def test_april_to_march(self):
        self.assertEqual(gst.financial_year_label(datetime.date(2026, 3, 31)), "25-26")
        self.assertEqual(gst.financial_year_label(datetime.date(2026, 4, 1)), "26-27")
        self.assertEqual(gst.financial_year_label(datetime.date(2027, 1, 15)), "26-27")


if __name__ == "__main__":
    unittest.main()
