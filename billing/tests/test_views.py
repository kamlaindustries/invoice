"""End-to-end tests: python manage.py test"""
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from billing.models import CompanyProfile, Customer, Invoice, Product


class InvoiceFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("owner", password="pw12345!")
        CompanyProfile.load()      # defaults: state 22, prefix INV
        cls.brick = Product.objects.create(name="Brick", hsn="6815", rate="2.80", unit="Pcs",
                                           cgst="6", sgst="6", igst="12")
        cls.cement = Product.objects.create(name="Cement", hsn="2523", rate="410", unit="Bag",
                                            cgst="9", sgst="9", igst="18")

    def setUp(self):
        self.client.login(username="owner", password="pw12345!")

    def payload(self, invoice_type="CGST/SGST", **extra):
        data = {
            "cust_name": "Rajesh Traders", "cust_add": "Main road", "cust_place": "Bilaspur",
            "cust_gstin": "", "invoice_type": invoice_type, "date": "2026-12-06",
            "place_of_supply": "Chhattisgarh (22)", "freight_charges": "900",
            "item_product": [str(self.brick.pk)], "item_quantity": ["2000"],
            "item_rate": ["2.80"],
        }
        data.update(extra)
        return data

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("invoices")).status_code, 302)

    def test_create_cgst_sgst_invoice_is_calculated_on_server(self):
        resp = self.client.post(reverse("home"), self.payload())
        inv = Invoice.objects.get()
        self.assertRedirects(resp, inv.get_absolute_url())
        self.assertEqual(inv.invoice_num, "INV/26-27/1")
        self.assertEqual((inv.taxable_amount, inv.cgst_total, inv.sgst_total, inv.igst_total),
                         (D("5600.00"), D("336.00"), D("336.00"), D("0.00")))
        self.assertEqual(inv.grand_total, D("7172.00"))
        self.assertEqual(inv.items.get().total, D("6272.00"))

    def test_igst_switch(self):
        self.client.post(reverse("home"), self.payload("IGST"))
        inv = Invoice.objects.get()
        self.assertEqual((inv.cgst_total, inv.sgst_total, inv.igst_total),
                         (D("0.00"), D("0.00"), D("672.00")))
        self.assertEqual(inv.grand_total, D("7172.00"))

    def test_browser_cannot_dictate_tax_rates_or_totals(self):
        self.client.post(reverse("home"), self.payload(item_cgst=["50"], grand_total="1"))
        self.assertEqual(Invoice.objects.get().grand_total, D("7172.00"))

    def test_numbers_continue_after_a_delete(self):
        for _ in range(3):
            self.client.post(reverse("home"), self.payload())
        first = Invoice.objects.get(invoice_num="INV/26-27/1")
        self.client.post(reverse("invoice-delete", args=[first.pk]))
        self.client.post(reverse("home"), self.payload())
        self.assertEqual(sorted(Invoice.objects.values_list("invoice_num", flat=True)),
                         ["INV/26-27/2", "INV/26-27/3", "INV/26-27/4"])

    def test_financial_year_rolls_over_in_april(self):
        self.client.post(reverse("home"), self.payload(date="2027-03-31"))
        self.client.post(reverse("home"), self.payload(date="2027-04-01"))
        self.assertEqual(sorted(Invoice.objects.values_list("invoice_num", flat=True)),
                         ["INV/26-27/1", "INV/27-28/1"])

    def test_invoice_needs_an_item(self):
        resp = self.client.post(reverse("home"), self.payload(
            item_product=[""], item_quantity=[""], item_rate=[""]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Invoice.objects.count(), 0)

    def test_old_invoice_keeps_its_gst_rate_when_product_changes(self):
        self.client.post(reverse("home"), self.payload())
        inv = Invoice.objects.get()
        self.brick.cgst = self.brick.sgst = D("9"); self.brick.igst = D("18"); self.brick.save()
        # editing the invoice (same product) must not silently re-price it
        self.client.post(reverse("invoice-update", args=[inv.pk]), self.payload())
        inv.refresh_from_db()
        self.assertEqual(inv.grand_total, D("7172.00"))
        # a brand-new invoice uses the new rate
        self.client.post(reverse("home"), self.payload())
        new = Invoice.objects.exclude(pk=inv.pk).get()
        self.assertEqual(new.cgst_total, D("504.00"))

    def test_invoiced_product_cannot_be_deleted(self):
        self.client.post(reverse("home"), self.payload())
        self.client.post(reverse("product-delete", args=[self.brick.pk]))
        self.assertTrue(Product.objects.filter(pk=self.brick.pk).exists())

    def test_invoice_keeps_customer_details_after_customer_is_deleted(self):
        cust = Customer.objects.create(name="Acme", address="x", place="y")
        self.client.post(reverse("home"), self.payload(customer=str(cust.pk), cust_name="Acme"))
        self.client.post(reverse("customer-delete", args=[cust.pk]))
        self.assertEqual(Invoice.objects.get().cust_name, "Acme")

    def test_preview_and_pdf(self):
        self.client.post(reverse("home"), self.payload())
        inv = Invoice.objects.get()
        page = self.client.get(inv.get_absolute_url())
        self.assertContains(page, "TAX INVOICE")
        self.assertContains(page, "CGST Amt.")
        for q in ("", "?copies=2"):
            pdf = self.client.get(reverse("invoice-pdf", args=[inv.pk]) + q)
            self.assertEqual(pdf["Content-Type"], "application/pdf")
            self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_invalid_gstin_is_rejected(self):
        self.client.post(reverse("home"), self.payload(cust_gstin="22AEJFS4748E1Z1"))
        self.assertEqual(Invoice.objects.count(), 0)

    def test_product_gst_split_must_add_up(self):
        resp = self.client.post(reverse("product-create"), {
            "name": "Bad", "hsn": "1", "rate": "1", "unit": "Pcs", "cgst": "6", "sgst": "6",
            "igst": "10", "is_active": "on"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Product.objects.filter(name="Bad").exists())

    def test_list_filter_and_csv(self):
        self.client.post(reverse("home"), self.payload())
        self.client.post(reverse("home"), self.payload("IGST", cust_name="Other Co"))
        resp = self.client.get(reverse("invoices"), {"q": "Other"})
        self.assertContains(resp, "Other Co")
        self.assertNotContains(resp, "Rajesh Traders")
        csv_resp = self.client.get(reverse("invoices-csv"))
        self.assertEqual(len(csv_resp.content.decode().strip().splitlines()), 3)
