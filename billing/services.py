"""Business logic that sits between the views and the models."""
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction

from . import gst
from .models import CompanyProfile, Invoice, InvoiceItem, Product


# --------------------------------------------------------------- numbering
def next_invoice_number(prefix, on_date):
    """PREFIX/<financial year>/<running number>, e.g. INV/26-27/13.

    Uses the highest existing number (not a count), so deleting an invoice can
    never cause a duplicate number."""
    stem = f"{prefix}/{gst.financial_year_label(on_date)}/"
    highest = 0
    for num in Invoice.objects.filter(invoice_num__startswith=stem).values_list(
            "invoice_num", flat=True):
        tail = num[len(stem):]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{stem}{highest + 1}"


# ------------------------------------------------------------ line items
class ItemError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def _dec(text):
    try:
        value = Decimal(str(text).strip())
    except (InvalidOperation, ValueError):
        return None
    return value if value.is_finite() else None


def parse_items(post, invoice_type, existing_items=()):
    """Read the item rows from request.POST and calculate them.

    Item tax rates come from the product (never from the browser). When an invoice
    is being edited and a row still uses the same product, the rates stored on the
    invoice are kept, so editing an old invoice doesn't silently re-price it."""
    ids = post.getlist("item_product")
    qtys = post.getlist("item_quantity")
    rates = post.getlist("item_rate")
    products = {str(p.pk): p for p in Product.objects.filter(
        pk__in=[i for i in ids if i.isdigit()])}
    snapshots = {}
    for it in existing_items:
        snapshots.setdefault(str(it.product_id), it)

    rows, errors = [], []
    for n, (pid, qty_text, rate_text) in enumerate(zip(ids, qtys, rates), 1):
        if not pid and not qty_text.strip():
            continue                                  # completely empty row
        product = products.get(pid)
        if product is None:
            errors.append(f"Row {n}: please choose a product.")
            continue
        snap = snapshots.get(pid)
        if not product.is_active and snap is None:
            errors.append(f"Row {n}: '{product.name}' is inactive.")
            continue
        qty, rate = _dec(qty_text), _dec(rate_text)
        if qty is None or qty <= 0:
            errors.append(f"Row {n}: quantity must be greater than 0.")
            continue
        if rate is None or rate < 0:
            errors.append(f"Row {n}: enter a valid rate.")
            continue
        src = snap if snap is not None else product
        row = {
            "product": product,
            "description": snap.description if snap else product.name,
            "hsn": snap.hsn if snap else product.hsn,
            "unit": snap.unit if snap else product.unit,
            "quantity": qty.quantize(Decimal("0.001")),
            "rate": gst.q2(rate),
            "cgst_rate": src.cgst_rate if snap else product.cgst,
            "sgst_rate": src.sgst_rate if snap else product.sgst,
            "igst_rate": src.igst_rate if snap else product.igst,
        }
        rows.append(row)
    if not rows and not errors:
        errors.append("Add at least one item to the invoice.")
    if errors:
        raise ItemError(errors)

    for row in rows:
        row.update(gst.calc_line(row["quantity"], row["rate"], row["cgst_rate"],
                                 row["sgst_rate"], row["igst_rate"], invoice_type))
    return rows


# ------------------------------------------------------------ saving
def _apply_totals(invoice, rows):
    calc = gst.calc_invoice(rows, invoice.freight_charges, invoice.invoice_type)
    invoice.taxable_amount = calc["taxable"]
    invoice.cgst_total = calc["cgst"]
    invoice.sgst_total = calc["sgst"]
    invoice.igst_total = calc["igst"]
    invoice.total_tax = calc["total_tax"]
    invoice.grand_total = calc["grand_total"]


def _write_items(invoice, rows):
    invoice.items.all().delete()
    InvoiceItem.objects.bulk_create([
        InvoiceItem(
            invoice=invoice, position=pos, product=r["product"],
            description=r["description"], hsn=r["hsn"], unit=r["unit"],
            quantity=r["quantity"], rate=r["rate"],
            cgst_rate=r["cgst_rate"], sgst_rate=r["sgst_rate"], igst_rate=r["igst_rate"],
            taxable_value=r["taxable_value"], cgst_amount=r["cgst_amount"],
            sgst_amount=r["sgst_amount"], igst_amount=r["igst_amount"], total=r["total"])
        for pos, r in enumerate(rows, 1)])


@transaction.atomic
def create_invoice(header_form, rows, user=None):
    company = CompanyProfile.load()
    invoice = header_form.save(commit=False)
    if not invoice.place_of_supply:
        invoice.place_of_supply = company.state_label
    invoice.created_by = user
    _apply_totals(invoice, rows)
    for _ in range(5):                      # retry if two people save at once
        invoice.invoice_num = next_invoice_number(company.invoice_prefix, invoice.date)
        try:
            with transaction.atomic():
                invoice.save()
            break
        except IntegrityError:
            continue
    else:
        raise RuntimeError("Could not allocate a unique invoice number, please retry.")
    _write_items(invoice, rows)
    return invoice


@transaction.atomic
def update_invoice(header_form, rows):
    invoice = header_form.save(commit=False)
    if not invoice.place_of_supply:
        invoice.place_of_supply = CompanyProfile.load().state_label
    _apply_totals(invoice, rows)
    invoice.save()
    _write_items(invoice, rows)
    return invoice

