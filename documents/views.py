from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from documents.services.shipment_import import (
    ShipmentWorkbookError,
    parse_shipment_workbook,
)
from documents.upload_handlers import MAX_UPLOAD_SIZE


@login_required
@require_http_methods(["GET", "POST"])
def shipment_import(request):
    if request.method == "GET":
        return render(request, "documents/import.html")

    files = request.FILES
    upload = files.get("workbook")
    error_message = None
    result = None

    if upload is None and any(
        getattr(handler, "oversized", False) for handler in request.upload_handlers
    ):
        error_message = "The file is larger than the 10 MB limit."
    elif upload is None:
        error_message = "Choose an .xlsx file to validate."
    elif not upload.name.lower().endswith(".xlsx"):
        error_message = "The selected file must use the .xlsx extension."
    elif upload.size > MAX_UPLOAD_SIZE:
        error_message = "The file is larger than the 10 MB limit."
    else:
        try:
            result = parse_shipment_workbook(upload)
        except ShipmentWorkbookError as error:
            error_message = str(error)

    return render(
        request,
        "documents/partials/import_result.html",
        {
            "error_message": error_message,
            "filename": upload.name if upload else None,
            "result": result,
        },
        status=400 if error_message else 200,
    )


@login_required
def shipment_statement(request):
    return render(request, "documents/placeholder.html", {"page_title": "Statement"})
