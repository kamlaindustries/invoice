import csv
from datetime import date as date_cls

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from . import gst, services
from .forms import CompanyProfileForm, CustomerForm, InvoiceHeaderForm, ProductForm
from .models import CompanyProfile, Customer, Invoice, Product
from .pdf import render_pdf
from .sheet import MIN_ITEMS_AREA_PX, ROW_PX, build_sheet, layout_for_js

# for emailing invoices
import re
import smtplib
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.core.validators import validate_email

# ================================================================= invoices
def _form_context(request, form, mode, invoice=None, items=None, error_rows=None):
    """Context for the invoice entry page (create + edit share one template)."""
    company = CompanyProfile.load()
    products = [{
        "id": p.pk, "name": p.name, "hsn": p.hsn, "unit": p.unit, "rate": str(p.rate),
        "cgst": str(p.cgst), "sgst": str(p.sgst), "igst": str(p.igst)}
        for p in Product.objects.filter(is_active=True)]
    if items:                       # make sure inactive products already on the invoice show up
        known = {p["id"] for p in products}
        for it in items:
            if it["product_id"] is not None and it["product_id"] not in known:
                p = Product.objects.get(pk=it["product_id"])
                products.append({"id": p.pk, "name": p.name, "hsn": p.hsn, "unit": p.unit,
                                 "rate": str(p.rate), "cgst": str(p.cgst),
                                 "sgst": str(p.sgst), "igst": str(p.igst)})
                known.add(p.pk)
    customers = [{"id": c.pk, "name": c.name, "address": c.address, "place": c.place,
                  "gstin": c.gstin} for c in Customer.objects.all()]
    data = {
        "mode": mode,
        "products": products,
        "customers": customers,
        "items": items or [],
        "layout": layout_for_js(),
        "min_items_area_px": MIN_ITEMS_AREA_PX,
        "item_row_px": ROW_PX,
        "company_state_code": company.state_code,
        "states": gst.GST_STATES,
        "next_number_url": reverse("invoice-next-number"),
    }
    return {
        "form": form, "mode": mode, "invoice": invoice, "company": company,
        "data": data, "invoice_num": (invoice.invoice_num if invoice else
                                      services.next_invoice_number(
                                          company.invoice_prefix, timezone.localdate())),
        "item_errors": error_rows or [],
    }


def _items_to_json(items):
    return [{"product_id": i.product_id, "quantity": f"{gst.fmt_qty(i.quantity)}",
             "rate": f"{i.rate:.2f}", "hsn": i.hsn, "unit": i.unit,
             "cgst": str(i.cgst_rate), "sgst": str(i.sgst_rate), "igst": str(i.igst_rate)}
            for i in items]


@login_required
def invoice_create(request):
    company = CompanyProfile.load()
    if request.method == "POST":
        form = InvoiceHeaderForm(request.POST)
        item_errors = []
        rows = []
        form_ok = form.is_valid()
        try:
            rows = services.parse_items(request.POST, request.POST.get("invoice_type"))
        except services.ItemError as exc:
            item_errors = exc.errors
        if form_ok and not item_errors:
            invoice = services.create_invoice(form, rows, user=request.user)
            messages.success(request, f"Invoice {invoice.invoice_num} saved.")
            return redirect(invoice)
        # redisplay what was typed
        posted = _items_from_post(request.POST)
        return render(request, "billing/invoice_form.html", _form_context(
            request, form, "create", items=posted, error_rows=item_errors))

    initial = {"invoice_type": company.default_invoice_type,
               "date": timezone.localdate(), "place_of_supply": company.state_label,
               "freight_charges": 0}
    items = []
    copy_id = request.GET.get("copy")
    if copy_id and copy_id.isdigit():                      # "Duplicate invoice"
        src = get_object_or_404(Invoice, pk=copy_id)
        initial.update({
            "customer": src.customer_id, "cust_name": src.cust_name,
            "cust_add": src.cust_add, "cust_place": src.cust_place,
            "cust_gstin": src.cust_gstin, "invoice_type": src.invoice_type,
            "place_of_supply": src.place_of_supply, "freight_charges": src.freight_charges})
        items = _items_to_json(src.items.all())
    form = InvoiceHeaderForm(initial=initial)
    return render(request, "billing/invoice_form.html",
                  _form_context(request, form, "create", items=items))


def _items_from_post(post):
    """Rebuild item rows from a failed POST so nothing the user typed is lost."""
    out = []
    for pid, qty, rate in zip(post.getlist("item_product"), post.getlist("item_quantity"),
                              post.getlist("item_rate")):
        if not pid and not qty.strip():
            continue
        p = Product.objects.filter(pk=pid).first() if pid.isdigit() else None
        out.append({"product_id": p.pk if p else None, "quantity": qty, "rate": rate,
                    "hsn": p.hsn if p else "", "unit": p.unit if p else "",
                    "cgst": str(p.cgst) if p else "0", "sgst": str(p.sgst) if p else "0",
                    "igst": str(p.igst) if p else "0"})
    return out


@login_required
def invoice_update(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    existing = list(invoice.items.all())
    if request.method == "POST":
        form = InvoiceHeaderForm(request.POST, instance=invoice)
        item_errors = []
        rows = []
        form_ok = form.is_valid()
        try:
            rows = services.parse_items(request.POST, request.POST.get("invoice_type"),
                                        existing_items=existing)
        except services.ItemError as exc:
            item_errors = exc.errors
        if form_ok and not item_errors:
            services.update_invoice(form, rows)
            messages.success(request, f"Invoice {invoice.invoice_num} updated.")
            return redirect(invoice)
        return render(request, "billing/invoice_form.html", _form_context(
            request, form, "edit", invoice=invoice, items=_items_from_post(request.POST),
            error_rows=item_errors))
    form = InvoiceHeaderForm(instance=invoice)
    return render(request, "billing/invoice_form.html", _form_context(
        request, form, "edit", invoice=invoice, items=_items_to_json(existing)))


@login_required
@require_GET
def next_number(request):
    """JSON: the number the next invoice will get for a given date (used by the form)."""
    try:
        on = date_cls.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        on = timezone.localdate()
    return JsonResponse({"number": services.next_invoice_number(
        CompanyProfile.load().invoice_prefix, on)})


def _sheets_for(invoice, copies):
    company = CompanyProfile.load()
    items = list(invoice.items.all())
    labels = ["Original Copy", "Duplicate Copy"][:copies]
    return [build_sheet(invoice, items, company, label) for label in labels]


@login_required
def invoice_detail(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    original, duplicate = _sheets_for(invoice, 2)
    company = CompanyProfile.load()
    return render(request, "billing/invoice_detail.html", {
        "invoice": invoice, "original": original, "duplicate": duplicate,
        "email_to": invoice.customer.email if invoice.customer_id else "",
        "email_subject": f"Invoice {invoice.invoice_num} from {company.name}",
        "email_body": (f"Dear {invoice.cust_name},\n\nPlease find attached invoice "
                       f"{invoice.invoice_num} dated {gst.fmt_date(invoice.date)} for "
                       f"Rs. {gst.fmt_money(invoice.grand_total)}.\n\n"
                       f"Thank you for your business.\n\n{company.name}"
                       + (f"\n{company.phone}" if company.phone else "")),
        "email_configured": settings.EMAIL_CONFIGURED})


@login_required
def invoice_pdf(request, pk):
    """Same layout as the preview. ?copies=2 puts Original + Duplicate on the page
    (as the old 'Print' button did); ?inline=1 opens in the browser instead of downloading."""
    invoice = get_object_or_404(Invoice, pk=pk)
    copies = 2 if request.GET.get("copies") == "2" else 1
    pdf_bytes = render_pdf(_sheets_for(invoice, copies), title=invoice.invoice_num)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    disposition = "inline" if request.GET.get("inline") == "1" else "attachment"
    response["Content-Disposition"] = f'{disposition}; filename="{invoice.pdf_filename}"'
    return response

@login_required
@require_POST
def invoice_email(request, pk):
    """Email the invoice PDF to the customer."""
    invoice = get_object_or_404(Invoice, pk=pk)
    recipients = [e.strip() for e in re.split(r"[;,\s]+", request.POST.get("to", "")) if e.strip()]
    try:
        if not recipients:
            raise ValidationError("Enter at least one email address.")
        for address in recipients:
            validate_email(address)
    except ValidationError as exc:
        messages.error(request, f"Email not sent: {exc.messages[0]}")
        return redirect(invoice)
    company = CompanyProfile.load()
    copies = 2 if request.POST.get("copies") == "2" else 1
    message = EmailMessage(
        subject=(request.POST.get("subject") or f"Invoice {invoice.invoice_num}").strip(),
        body=request.POST.get("message", ""),
        from_email=settings.DEFAULT_FROM_EMAIL, to=recipients,
        reply_to=[company.email] if company.email else None)
    message.attach(invoice.pdf_filename,
                   render_pdf(_sheets_for(invoice, copies), title=invoice.invoice_num),
                   "application/pdf")
    try:
        message.send()
    except (smtplib.SMTPException, OSError) as exc:
        messages.error(request, f"Email could not be sent: {exc}")
    else:
        if settings.EMAIL_CONFIGURED:
            messages.success(request, f"Invoice emailed to {', '.join(recipients)}.")
        else:
            messages.warning(request, "Email is not configured yet, so nothing was really sent "
                                      "(it was printed in the server console).")
    return redirect(invoice)

@login_required
@require_POST
def invoice_status(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    status = request.POST.get("status")
    if status in dict(Invoice.STATUS_CHOICES):
        invoice.status = status
        invoice.save(update_fields=["status", "updated_at"])
        messages.success(request, f"{invoice.invoice_num} marked as {invoice.get_status_display()}.")
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect(invoice)


@login_required
@require_POST
def invoice_delete(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    number = invoice.invoice_num
    invoice.delete()
    messages.success(request, f"Invoice {number} deleted. "
                              "(Tip: use 'Cancelled' instead if the number was already issued.)")
    return redirect("invoices")


def _filtered_invoices(request):
    qs = Invoice.objects.all()
    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(invoice_num__icontains=q) | Q(cust_name__icontains=q)
                       | Q(cust_gstin__icontains=q) | Q(cust_place__icontains=q))
    status = request.GET.get("status")
    if status in dict(Invoice.STATUS_CHOICES):
        qs = qs.filter(status=status)
    itype = request.GET.get("type")
    if itype in gst.INVOICE_TYPES:
        qs = qs.filter(invoice_type=itype)
    for param, lookup in (("from", "date__gte"), ("to", "date__lte")):
        try:
            qs = qs.filter(**{lookup: date_cls.fromisoformat(request.GET.get(param, ""))})
        except ValueError:
            pass
    return qs


@login_required
def invoice_list(request):
    qs = _filtered_invoices(request)
    totals = qs.exclude(status=Invoice.STATUS_CANCELLED).aggregate(
        count=Count("id"), taxable=Sum("taxable_amount"), tax=Sum("total_tax"),
        grand=Sum("grand_total"))
    unpaid = qs.filter(status=Invoice.STATUS_UNPAID).aggregate(s=Sum("grand_total"))["s"] or 0
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "billing/invoice_list.html", {
        "page": page, "totals": totals, "unpaid": unpaid,
        "querystring": params.urlencode(), "filters": request.GET,
        "status_choices": Invoice.STATUS_CHOICES})


@login_required
def invoice_export_csv(request):
    """GST-register style export of the currently filtered invoices."""
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="invoices.csv"'
    w = csv.writer(response)
    w.writerow(["Invoice No", "Date", "Customer", "GSTIN", "Place of supply", "Tax type",
                "Taxable", "CGST", "SGST", "IGST", "Total tax", "Freight", "Grand total",
                "Status"])
    for i in _filtered_invoices(request).order_by("date", "id"):
        w.writerow([i.invoice_num, i.date.isoformat(), i.cust_name, i.cust_gstin,
                    i.place_of_supply, i.invoice_type, i.taxable_amount, i.cgst_total,
                    i.sgst_total, i.igst_total, i.total_tax, i.freight_charges,
                    i.grand_total, i.get_status_display()])
    return response


@login_required
def search(request):
    """Kept for old links: /search/?p=... -> invoice list."""
    return redirect(f"/invoices/?q={request.GET.get('p', '')}")


# =========================================================== products/customers
@login_required
def products(request):
    q = (request.GET.get("p") or "").strip()
    product_qs = Product.objects.all()
    if q:
        product_qs = product_qs.filter(Q(name__icontains=q) | Q(hsn__icontains=q))
    return render(request, "billing/products.html", {
        "products": product_qs, "customers": Customer.objects.all(), "q": q})


def _simple_form_view(request, form_class, instance, template, title, success_msg,
                      redirect_to):
    if request.method == "POST":
        form = form_class(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, success_msg)
            return redirect(redirect_to)
    else:
        form = form_class(instance=instance)
    return render(request, template, {"form": form, "title": title})


@login_required
def product_create(request):
    return _simple_form_view(request, ProductForm, None, "billing/simple_form.html",
                             "New product", "Product added.", "products")


@login_required
def product_update(request, pk):
    obj = get_object_or_404(Product, pk=pk)
    return _simple_form_view(request, ProductForm, obj, "billing/simple_form.html",
                             f"Edit product - {obj.name}", "Product updated.", "products")


@login_required
@require_POST
def product_delete(request, pk):
    obj = get_object_or_404(Product, pk=pk)
    try:
        obj.delete()
        messages.success(request, f"Product '{obj.name}' deleted.")
    except ProtectedError:
        messages.error(request, f"'{obj.name}' is used on existing invoices so it can't be "
                                "deleted. Edit it and untick 'Is active' to hide it instead.")
    return redirect("products")


@login_required
def customer_create(request):
    return _simple_form_view(request, CustomerForm, None, "billing/simple_form.html",
                             "New customer", "Customer added.", "products")


@login_required
def customer_update(request, pk):
    obj = get_object_or_404(Customer, pk=pk)
    return _simple_form_view(request, CustomerForm, obj, "billing/simple_form.html",
                             f"Edit customer - {obj.name}", "Customer updated.", "products")


@login_required
@require_POST
def customer_delete(request, pk):
    obj = get_object_or_404(Customer, pk=pk)
    obj.delete()      # invoices keep their own copy of the customer details
    messages.success(request, f"Customer '{obj.name}' deleted (existing invoices are unchanged).")
    return redirect("products")


# ================================================================ settings
@login_required
def settings_page(request):
    company = CompanyProfile.load()
    if request.method == "POST":
        form = CompanyProfileForm(request.POST, request.FILES, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, "Settings saved.")
            return redirect("settings")
    else:
        form = CompanyProfileForm(instance=company)
    return render(request, "billing/settings.html", {"form": form})
