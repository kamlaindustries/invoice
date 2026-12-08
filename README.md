# Kamla Industries - Invoice Management (Django)

GST invoicing with the same invoice layout as the original app (preview, print and PDF),
plus customers, products and a company settings page.

## Run it (Windows / macOS / Linux)

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
Copy `.env.example` to `.env` (PowerShell: `Copy-Item .env.example .env`).

python manage.py makemigrations billing
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo       # optional: sample products & customers
python manage.py runserver
```

Open http://127.0.0.1:8000/ , log in, then go to **Settings** and fill in the company name,
GSTIN, address, mobile numbers, state, and upload the logo. Everything on the printed invoice
comes from there.

The local `.env` file is git-ignored and contains the Django secret key and environment
settings. After copying `.env.example`, generate a local key with
`python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`
and put it in `DJANGO_SECRET_KEY` in `.env`. Django refuses to start without a key.

For production, configure `DJANGO_DEBUG=0`, a new private `DJANGO_SECRET_KEY`, and
`DJANGO_ALLOWED_HOSTS` with your domain(s) in the hosting environment. Production mode
enables HTTPS redirects, HSTS, and secure session/CSRF cookies; make sure HTTPS is correctly
configured at the app server or trusted reverse proxy before deploying.

Run the tests: `python manage.py test` (the pure logic tests also run without Django:
`python -m unittest billing.tests.test_gst billing.tests.test_sheet_pdf`).

## How the invoice works

* **Item level details are fetched when you pick a product**: HSN/SAC, unit, rate and the
  CGST / SGST / IGST percentages. Rate and quantity stay editable per line.
* **Bill type switch (CGST/SGST <-> IGST)** relabels the columns and recalculates every line
  and the totals. Choosing a customer (or typing a GSTIN) suggests the right type from the
  GSTIN state code vs. your state, and fills the place of supply. You can always override it.
* The tax summary block has **one row per GST rate** (12 %, 18 % ...), with a total row when
  there is more than one.
* **Totals are always recalculated on the server** when you save; the browser numbers are only
  a live preview (they use the same integer maths, tested against the server code).
* Each line stores a **snapshot** of name, HSN, unit and tax rates, so changing a product later
  never changes an invoice that was already issued. Customer details are copied the same way.
* Invoice numbers are `PREFIX/26-27/1` (Indian financial year, April-March), based on the
  highest existing number, so deleting an invoice can't create a duplicate.
* **PDF**: "Download PDF" (single copy) or "Original + Duplicate" (both on one A4 page, like
  the old *Print* button). **Print Single / Print (2 copies)** use the browser. Preview and PDF
  are generated from one layout definition (`billing/sheet.py`), so they stay identical.

## Extra features added
Payment status (Unpaid / Paid / Cancelled), duplicate invoice, delete with confirmation,
invoice search + filters (status, tax type, date range) with totals, CSV export for your
accountant, customer edit/delete, hide a product without deleting it (`Is active`), GSTIN
validation (including the check digit), password change, editable company settings.

## Project layout
```
billing/gst.py       GST maths, amount in words, GSTIN checks, financial year
billing/sheet.py     the invoice grid (single source for preview + PDF)
billing/pdf.py       PDF renderer (ReportLab; bundled DejaVu font so the rupee sign prints)
billing/services.py  numbering and saving invoices
static/js/gst.js     browser mirror of gst.py;  static/js/invoice_form.js  the entry form
```
