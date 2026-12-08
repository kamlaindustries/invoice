from decimal import Decimal

from django import forms
from django.utils import timezone

from . import gst
from .models import CompanyProfile, Customer, Invoice, Product


class BootstrapFormMixin:
    """Adds Bootstrap 5 CSS classes to every widget."""

    def _style_widgets(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.HiddenInput):
                continue
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = (widget.attrs.get("class", "") + " " + css).strip()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


def _clean_gstin(value):
    value = (value or "").strip().upper()
    if value and not gst.is_valid_gstin(value):
        raise forms.ValidationError(
            "This doesn't look like a valid GSTIN (15 characters, e.g. 22AAAAA0000A1Z5). "
            "Please check it.")
    return value


DATE_WIDGET = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


class CustomerForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["name", "address", "place", "gstin", "phone", "email"]

    def clean_gstin(self):
        return _clean_gstin(self.cleaned_data.get("gstin"))


class ProductForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = ["name", "hsn", "rate", "unit", "cgst", "sgst", "igst", "is_active"]


class CompanyProfileForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = CompanyProfile
        fields = ["name", "gstin", "address", "phone", "email", "state_code", "logo",
                  "invoice_prefix", "default_invoice_type"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

    def clean_gstin(self):
        return _clean_gstin(self.cleaned_data.get("gstin"))

    def clean_invoice_prefix(self):
        prefix = (self.cleaned_data.get("invoice_prefix") or "").strip().upper()
        if "/" in prefix:
            raise forms.ValidationError("The prefix can't contain '/'.")
        return prefix or "INV"


class InvoiceHeaderForm(BootstrapFormMixin, forms.ModelForm):
    """Everything on the invoice except the line items and the invoice number
    (the number is generated on save; totals are always calculated on the server)."""

    customer = forms.ModelChoiceField(queryset=Customer.objects.all(), required=False,
                                      widget=forms.HiddenInput)

    class Meta:
        model = Invoice
        fields = ["customer", "cust_name", "cust_add", "cust_place", "cust_gstin",
                  "invoice_type", "date", "place_of_supply", "freight_charges"]
        widgets = {"date": DATE_WIDGET}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["freight_charges"].required = False
        self.fields["date"].initial = timezone.localdate

    def clean_cust_gstin(self):
        return _clean_gstin(self.cleaned_data.get("cust_gstin"))

    def clean_freight_charges(self):
        value = self.cleaned_data.get("freight_charges")
        return Decimal("0.00") if value in (None, "") else value

