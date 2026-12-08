from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from . import gst

STATE_CHOICES = [(code, f"{name} ({code})") for code, name in sorted(gst.GST_STATES.items())]
TAX_TYPE_CHOICES = [(gst.CGST_SGST, "CGST/SGST"), (gst.IGST, "IGST")]
NON_NEGATIVE = [MinValueValidator(Decimal("0"))]


class CompanyProfile(models.Model):
    """Single row holding the details printed on every invoice (edit in Settings)."""

    name = models.CharField(max_length=255, default="Kamla Industries")
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    address = models.TextField(
        blank=True,
        help_text="One line per row, e.g. SITE - ... on the first line and "
                  "OFFICE - ... on the second. Printed under the company name.")
    phone = models.CharField("Mobile / phone", max_length=100, blank=True,
                             help_text="Printed as 'Mob. - ...'")
    email = models.EmailField(blank=True)
    state_code = models.CharField("State", max_length=2, choices=STATE_CHOICES, default="22",
                                  help_text="Used as default place of supply and to suggest "
                                            "CGST/SGST vs IGST for a customer.")
    logo = models.ImageField(upload_to="company/", blank=True)
    invoice_prefix = models.CharField(max_length=10, default="INV",
                                      help_text="Invoice numbers look like PREFIX/26-27/1")
    default_invoice_type = models.CharField(max_length=20, choices=TAX_TYPE_CHOICES,
                                            default=gst.CGST_SGST)

    class Meta:
        verbose_name = "company profile"
        verbose_name_plural = "company profile"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1           # singleton
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def state_label(self):
        return gst.state_label(self.state_code)

    @property
    def logo_url(self):
        return self.logo.url if self.logo else None

    @property
    def logo_file_path(self):
        try:
            return self.logo.path if self.logo else None
        except (ValueError, NotImplementedError):
            return None


class Customer(models.Model):
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    place = models.CharField(max_length=255)
    gstin = models.CharField("GSTIN", max_length=15, blank=True,
                             help_text="Leave blank for an unregistered customer.")
    phone = models.CharField(max_length=15, blank=True)
    email = models.EmailField(max_length=100, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} - {self.address}"

    @property
    def state_code(self):
        return gst.gstin_state_code(self.gstin)


class Product(models.Model):
    name = models.CharField(max_length=255)
    hsn = models.CharField("HSN/SAC", max_length=20)
    rate = models.DecimalField(max_digits=12, decimal_places=2, validators=NON_NEGATIVE)
    unit = models.CharField(max_length=20, help_text="e.g. Pcs, Kg, Bag")
    cgst = models.DecimalField("CGST %", max_digits=5, decimal_places=2, validators=NON_NEGATIVE)
    sgst = models.DecimalField("SGST %", max_digits=5, decimal_places=2, validators=NON_NEGATIVE)
    igst = models.DecimalField("IGST %", max_digits=5, decimal_places=2, validators=NON_NEGATIVE)
    is_active = models.BooleanField(
        default=True, help_text="Untick to hide from new invoices without deleting it.")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if None not in (self.cgst, self.sgst, self.igst) and self.igst != self.cgst + self.sgst:
            raise ValidationError(
                "IGST % must equal CGST % + SGST % (e.g. 6 + 6 = 12).")


class Invoice(models.Model):
    STATUS_UNPAID, STATUS_PAID, STATUS_CANCELLED = "UNPAID", "PAID", "CANCELLED"
    STATUS_CHOICES = [(STATUS_UNPAID, "Unpaid"), (STATUS_PAID, "Paid"),
                      (STATUS_CANCELLED, "Cancelled")]

    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="invoices")
    # Customer details are copied onto the invoice so later edits to the customer
    # never change an invoice that has already been issued.
    cust_name = models.CharField(max_length=255)
    cust_add = models.CharField(max_length=255, blank=True)
    cust_place = models.CharField(max_length=255, blank=True)
    cust_gstin = models.CharField(max_length=15, blank=True)

    invoice_num = models.CharField(max_length=30, unique=True)
    invoice_type = models.CharField(max_length=20, choices=TAX_TYPE_CHOICES,
                                    default=gst.CGST_SGST)
    date = models.DateField(default=timezone.localdate)
    place_of_supply = models.CharField(max_length=100, blank=True)

    freight_charges = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                          validators=NON_NEGATIVE)
    taxable_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cgst_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sgst_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    igst_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    grand_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_UNPAID)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["date"]), models.Index(fields=["status"])]

    def __str__(self):
        return self.invoice_num

    def get_absolute_url(self):
        return reverse("invoice-detail", kwargs={"pk": self.pk})

    @property
    def is_igst(self):
        return self.invoice_type == gst.IGST

    @property
    def pdf_filename(self):
        return self.invoice_num.replace("/", "-") + ".pdf"


class InvoiceItem(models.Model):
    """One invoice line. Description, HSN, unit and the tax rates are copied from the
    product when the line is saved, so changing a product later (new GST rate, new
    name) never alters invoices that were already issued."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    # PROTECT: a product that has been invoiced can't be deleted by accident
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="invoice_items")
    position = models.PositiveIntegerField(default=0)

    description = models.CharField(max_length=255)
    hsn = models.CharField(max_length=20, blank=True)
    unit = models.CharField(max_length=20, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=3,
                                   validators=[MinValueValidator(Decimal("0.001"))])
    rate = models.DecimalField(max_digits=12, decimal_places=2, validators=NON_NEGATIVE)

    cgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    sgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    igst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    taxable_value = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    igst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.invoice.invoice_num} - {self.description}"

