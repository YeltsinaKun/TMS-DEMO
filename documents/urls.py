from django.urls import path
from django.views.generic import RedirectView

from documents import views

app_name = "documents"

urlpatterns = [
    path("shipment/create-statement/", views.shipment_import, name="shipment_import"),
    path(
        "shipment/import/",
        RedirectView.as_view(pattern_name="documents:shipment_import", permanent=False),
    ),
    path(
        "shipment/import/clear-history/",
        views.shipment_import_clear_history,
        name="shipment_import_clear_history",
    ),
    path("shipment/statement/", views.shipment_statement, name="shipment_statement"),
    path(
        "shipment/statement/export/",
        views.shipment_statement_export,
        name="shipment_statement_export",
    ),
]
