from django.urls import path

from documents import views

app_name = "documents"

urlpatterns = [
    path("shipment/import/", views.shipment_import, name="shipment_import"),
    path("shipment/statement/", views.shipment_statement, name="shipment_statement"),
    path(
        "shipment/statement/export/",
        views.shipment_statement_export,
        name="shipment_statement_export",
    ),
]
