"""python manage.py seed_demo  -> adds a few sample products and customers so you
can try the app straight away. Safe to run more than once."""
from django.core.management.base import BaseCommand

from billing import gst
from billing.models import CompanyProfile, Customer, Product


def make_gstin(first14):
    """Append the correct check character to a 14-character GSTIN prefix."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for i, ch in enumerate(first14):
        p = chars.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return first14 + chars[(36 - total % 36) % 36]


class Command(BaseCommand):
    help = "Create sample products and customers for trying out the app."

    def handle(self, *args, **options):
        CompanyProfile.load()
        products = [
            ("Sample Product A", "6815", "2.80", "Pcs", "6", "6", "12"),
            ("Sample Product B", "6815", "3.00", "Pcs", "6", "6", "12"),
            ("Sample Product C (18% GST)", "2523", "410.00", "Bag", "9", "9", "18"),
        ]
        for name, hsn, rate, unit, cg, sg, ig in products:
            Product.objects.get_or_create(name=name, defaults=dict(
                hsn=hsn, rate=rate, unit=unit, cgst=cg, sgst=sg, igst=ig))
        customers = [
            ("Local Traders", "Main Road", "Raipur", make_gstin("22AAAAA0000A1Z")),
            ("Mumbai Buildcon", "Andheri East", "Mumbai", make_gstin("27AAAAA0000A1Z")),
            ("Walk-in customer", "-", "Raipur", ""),
        ]
        for name, addr, place, g in customers:
            Customer.objects.get_or_create(name=name, defaults=dict(
                address=addr, place=place, gstin=g))
        for c in Customer.objects.exclude(gstin=""):
            assert gst.is_valid_gstin(c.gstin), c.gstin
        self.stdout.write(self.style.SUCCESS("Sample products and customers are ready."))
