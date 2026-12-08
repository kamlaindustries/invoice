"""Pure-Python GST helpers (no Django imports, so they are easy to unit-test).

Everything money-related goes through Decimal and is rounded half-up to 2 places,
which is what the invoice sheet, the PDF and the stored totals all rely on.
"""
import re
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

TWOPLACES = Decimal("0.01")
ZERO = Decimal("0.00")

CGST_SGST = "CGST/SGST"
IGST = "IGST"
INVOICE_TYPES = (CGST_SGST, IGST)

# GST state / UT codes (first two digits of a GSTIN)
GST_STATES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab",
    "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana", "07": "Delhi",
    "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram",
    "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra & Nagar Haveli and Daman & Diu",
    "27": "Maharashtra", "29": "Karnataka", "30": "Goa", "31": "Lakshadweep",
    "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman & Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh",
    "38": "Ladakh", "97": "Other Territory",
}

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def to_decimal(value, default=ZERO):
    """Forgiving Decimal conversion for form input."""
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        return default


def q2(value):
    return to_decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


# ----------------------------------------------------------------- GSTIN
def gstin_checksum_ok(gstin):
    """Validate the 15th (check) character of a GSTIN."""
    gstin = (gstin or "").upper()
    if len(gstin) != 15:
        return False
    total = 0
    for i, ch in enumerate(gstin[:14]):
        if ch not in _GSTIN_CHARS:
            return False
        product = _GSTIN_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    check = _GSTIN_CHARS[(36 - total % 36) % 36]
    return gstin[14] == check


def is_valid_gstin(gstin):
    gstin = (gstin or "").strip().upper()
    return bool(GSTIN_RE.match(gstin)) and gstin_checksum_ok(gstin)


def gstin_state_code(gstin):
    """Two-digit state code of a GSTIN, or '' if it does not look like one."""
    gstin = (gstin or "").strip()
    code = gstin[:2]
    return code if len(gstin) >= 2 and code in GST_STATES else ""


def state_label(code):
    name = GST_STATES.get(code, "")
    return f"{name} ({code})" if name else ""


def suggest_invoice_type(company_state_code, customer_gstin):
    """Intra-state sale -> CGST/SGST, inter-state -> IGST.

    Returns None when it cannot be decided (e.g. unregistered customer)."""
    cust = gstin_state_code(customer_gstin)
    if not cust or not company_state_code:
        return None
    return CGST_SGST if cust == company_state_code else IGST


# ------------------------------------------------------------ calculations
def calc_line(quantity, rate, cgst_rate, sgst_rate, igst_rate, invoice_type):
    """Tax split for one invoice line. Only the taxes that apply to the invoice
    type are charged; the others are 0."""
    quantity, rate = to_decimal(quantity), to_decimal(rate)
    taxable = q2(quantity * rate)
    cgst = sgst = igst = ZERO
    if invoice_type == IGST:
        igst = q2(taxable * to_decimal(igst_rate) / 100)
    else:
        cgst = q2(taxable * to_decimal(cgst_rate) / 100)
        sgst = q2(taxable * to_decimal(sgst_rate) / 100)
    return {
        "taxable_value": taxable,
        "cgst_amount": cgst,
        "sgst_amount": sgst,
        "igst_amount": igst,
        "total": taxable + cgst + sgst + igst,
    }


def calc_invoice(lines, freight, invoice_type):
    """Totals + tax-rate summary for already-calculated lines.

    `lines` are dicts holding the calc_line() output plus the three rates.
    The summary groups by effective tax rate (IGST rate, or CGST+SGST)."""
    freight = q2(freight)
    totals = {k: ZERO for k in ("taxable", "cgst", "sgst", "igst")}
    slabs = {}
    for ln in lines:
        totals["taxable"] += ln["taxable_value"]
        totals["cgst"] += ln["cgst_amount"]
        totals["sgst"] += ln["sgst_amount"]
        totals["igst"] += ln["igst_amount"]
        if invoice_type == IGST:
            rate = to_decimal(ln["igst_rate"])
        else:
            rate = to_decimal(ln["cgst_rate"]) + to_decimal(ln["sgst_rate"])
        s = slabs.setdefault(rate, {"rate": rate, "taxable": ZERO, "cgst": ZERO,
                                    "sgst": ZERO, "igst": ZERO})
        s["taxable"] += ln["taxable_value"]
        s["cgst"] += ln["cgst_amount"]
        s["sgst"] += ln["sgst_amount"]
        s["igst"] += ln["igst_amount"]
    for s in slabs.values():
        s["tax"] = s["cgst"] + s["sgst"] + s["igst"]
    total_tax = totals["cgst"] + totals["sgst"] + totals["igst"]
    return {
        "taxable": totals["taxable"],
        "cgst": totals["cgst"],
        "sgst": totals["sgst"],
        "igst": totals["igst"],
        "total_tax": total_tax,
        "freight": freight,
        "grand_total": totals["taxable"] + total_tax + freight,
        "slabs": [slabs[k] for k in sorted(slabs)],
    }


# ------------------------------------------------------- amount in words
_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
         "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
         "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty",
         "Ninety"]


def _words_below_1000(n):
    parts = []
    if n >= 100:
        parts.append(_ONES[n // 100] + " Hundred")
        n %= 100
    if n >= 20:
        parts.append(_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))
    elif n > 0:
        parts.append(_ONES[n])
    return " ".join(parts)


def int_to_words(n):
    """Indian numbering: Thousand, Lakh(s), Crore(s)."""
    if n == 0:
        return "Zero"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(int_to_words(crore) + (" Crore" if crore == 1 else " Crores"))
    if lakh:
        parts.append(_words_below_1000(lakh) + (" Lakh" if lakh == 1 else " Lakhs"))
    if thousand:
        parts.append(_words_below_1000(thousand) + " Thousand")
    if n:
        parts.append(_words_below_1000(n))
    return " ".join(parts)


def amount_in_words(amount):
    """e.g. 18672.50 -> 'Eighteen Thousand Six Hundred Seventy Two Rupees and
    Fifty Paise' (same wording style as the original invoice)."""
    amount = q2(amount)
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    text = int_to_words(rupees) + " Rupees"
    if paise:
        text += " and " + int_to_words(paise) + " Paise"
    return text


# ---------------------------------------------------------- financial year
def financial_year_label(on_date):
    """Indian FY runs April-March: 2026-05-01 -> '26-27', 2027-02-10 -> '26-27'."""
    start = on_date.year if on_date.month >= 4 else on_date.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


# ------------------------------------------------------------- formatting
def fmt_money(value):
    return f"{q2(value):.2f}"


def fmt_qty(value):
    """2000.000 -> '2000', 12.500 -> '12.5'."""
    d = to_decimal(value)
    text = f"{d:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def fmt_rate(value):
    return f"{to_decimal(value):.2f}"


def fmt_date(d):
    """dd/Mon/yyyy, e.g. 11/Aug/2023 (the format used on the original invoice)."""
    return d.strftime("%d/%b/%Y") if d else ""
