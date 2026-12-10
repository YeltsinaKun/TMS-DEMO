from django.urls import path

from documents import views

app_name = "documents"

urlpatterns = [
    path("shipment/import/", views.shipment_import, name="shipment_import"),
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
