from django.contrib import admin

from .models import CompanyProfile, Customer, Invoice, InvoiceItem, Product


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not CompanyProfile.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "hsn", "rate", "unit", "cgst", "sgst", "igst", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "hsn")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "place", "gstin", "phone")
    search_fields = ("name", "gstin", "place")


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0
    readonly_fields = ("taxable_value", "cgst_amount", "sgst_amount", "igst_amount", "total")


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_num", "date", "cust_name", "invoice_type", "grand_total", "status")
    list_filter = ("status", "invoice_type", "date")
    search_fields = ("invoice_num", "cust_name", "cust_gstin")
    readonly_fields = ("taxable_amount", "cgst_total", "sgst_total", "igst_total",
                       "total_tax", "grand_total")
    inlines = [InvoiceItemInline]
    # Totals are calculated by the app; to change an invoice use Edit in the app.
