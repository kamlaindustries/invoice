from django.urls import path

from . import views

urlpatterns = [
    # invoices ("home" is the new-invoice screen, as in the original app)
    path("", views.invoice_create, name="home"),
    path("invoice/new/", views.invoice_create, name="invoice-create"),
    path("invoice/next-number/", views.next_number, name="invoice-next-number"),
    path("invoices/", views.invoice_list, name="invoices"),
    path("invoices/export.csv", views.invoice_export_csv, name="invoices-csv"),
    path("invoice/<int:pk>/", views.invoice_detail, name="invoice-detail"),
    path("invoice/<int:pk>/update/", views.invoice_update, name="invoice-update"),
    path("invoice/<int:pk>/pdf/", views.invoice_pdf, name="invoice-pdf"),
    path("invoice/<int:pk>/status/", views.invoice_status, name="invoice-status"),
    path("invoice/<int:pk>/delete/", views.invoice_delete, name="invoice-delete"),
    path("invoice/<int:pk>/email/", views.invoice_email, name="invoice-email"),
    path("search/", views.search, name="search"),
    # products & customers
    path("products/", views.products, name="products"),
    path("product/new/", views.product_create, name="product-create"),
    path("product/<int:pk>/update/", views.product_update, name="product-update"),
    path("product/<int:pk>/delete/", views.product_delete, name="product-delete"),
    path("customer/new/", views.customer_create, name="new_customer"),
    path("customer/<int:pk>/update/", views.customer_update, name="customer-update"),
    path("customer/<int:pk>/delete/", views.customer_delete, name="customer-delete"),
    # settings
    path("settings/", views.settings_page, name="settings"),
]
