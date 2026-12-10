import hashlib
from datetime import date

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotFound
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from documents.models import ImportBatch, ShipmentLine
from documents.services.shipment_import import (
    ShipmentWorkbookError,
    parse_shipment_workbook,
)
from documents.services.shipment_statement import build_shipment_statement
from documents.services.shipment_statement_export import build_statement_workbook
from documents.services.shipment_store import store_shipment_import
from documents.upload_handlers import MAX_UPLOAD_SIZE


@login_required
@require_http_methods(["GET", "POST"])
def shipment_import(request):
    if request.method == "GET":
        return render(
            request,
            "documents/import.html",
            {"today": timezone.localdate().isoformat()},
        )

    action = request.POST.get("action", "validate")
    if action not in {"validate", "save", "confirm"}:
        return _render_import_result(request, error_message="Choose Validate or Save.", status=400)

    raw_statement_date = request.POST.get("statement_date", "").strip()
    statement_date = None
    if raw_statement_date:
        try:
            statement_date = date.fromisoformat(raw_statement_date)
        except ValueError:
            return _render_import_result(
                request,
                error_message="Choose a valid statement date.",
                status=400,
            )
    elif action in {"save", "confirm"}:
        return _render_import_result(
            request,
            error_message="Choose a statement date before saving.",
            status=400,
        )

    files = request.FILES
    upload = files.get("workbook")
    error_message = None
    result = None
    file_sha256 = None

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
        file_sha256 = hashlib.sha256(upload.read()).hexdigest()
        upload.seek(0)
        try:
            result = parse_shipment_workbook(upload)
        except ShipmentWorkbookError as error:
            error_message = str(error)

    if error_message:
        return _render_import_result(
            request,
            error_message=error_message,
            filename=upload.name if upload else None,
            result=result,
            statement_date=statement_date,
            status=400,
        )

    context = {
        "filename": upload.name,
        "file_sha256": file_sha256,
        "result": result,
        "statement_date": statement_date,
        "can_save": result.is_valid and statement_date is not None,
    }
    if not result.is_valid or action == "validate":
        return _render_import_result(request, **context)

    active_batch = ImportBatch.objects.filter(
        statement_date=statement_date,
        is_active=True,
    ).first()
    confirmed_batch_id = request.POST.get("confirm_batch_id", "")
    confirmed_active = (
        action == "confirm"
        and active_batch
        and str(active_batch.pk) == str(confirmed_batch_id)
        and request.POST.get("confirm_statement_date") == raw_statement_date
        and request.POST.get("confirm_file_sha256") == file_sha256
    )

    if active_batch and not confirmed_active:
        context.update(
            {
                "active_batch": active_batch,
                "active_import_number": ImportBatch.objects.filter(
                    statement_date=statement_date
                ).count(),
                "duplicate_file": active_batch.file_sha256 == file_sha256,
                "confirmation_required": True,
                "active_batch_changed": action == "confirm",
            }
        )
        return _render_import_result(request, **context)

    batch, import_number = store_shipment_import(
        result=result,
        statement_date=statement_date,
        source_filename=upload.name,
        file_sha256=file_sha256,
        user=request.user,
    )
    context.update({"saved_batch": batch, "import_number": import_number})
    return _render_import_result(request, **context)


def _render_import_result(
    request,
    *,
    error_message=None,
    filename=None,
    result=None,
    statement_date=None,
    status=200,
    **context,
):
    return render(
        request,
        "documents/partials/import_result.html",
        {
            "error_message": error_message,
            "filename": filename,
            "result": result,
            "statement_date": statement_date,
            "can_save": bool(result and result.is_valid and statement_date),
            **context,
        },
        status=status,
    )


@login_required
@require_GET
def shipment_statement(request):
    raw_date = request.GET.get("date", timezone.localdate().isoformat())
    sort_order = _statement_sort_order(request)
    is_htmx = request.headers.get("HX-Request") == "true"
    try:
        statement_date = date.fromisoformat(raw_date)
    except ValueError:
        template_name = _statement_template(request)
        return render(
            request,
            template_name,
            {
                "error_message": "Choose a valid date.",
                "sort_order": sort_order,
                "is_htmx": is_htmx,
                "can_export": False,
            },
            status=400,
        )

    batch, statement = _get_statement_data(statement_date, sort_order)
    can_export = bool(batch and statement and statement.rows)

    return render(
        request,
        _statement_template(request),
        {
            "selected_date": statement_date,
            "sort_order": sort_order,
            "batch": batch,
            "statement": statement,
            "is_htmx": is_htmx,
            "can_export": can_export,
        },
    )


@login_required
@require_GET
def shipment_statement_export(request):
    raw_date = request.GET.get("date", timezone.localdate().isoformat())
    try:
        statement_date = date.fromisoformat(raw_date)
    except ValueError:
        return HttpResponseBadRequest("Choose a valid date.")

    sort_order = _statement_sort_order(request)
    batch, statement = _get_statement_data(statement_date, sort_order)
    if batch is None or statement is None or not statement.rows:
        return HttpResponseNotFound("No shipment statement data for this date.")

    response = HttpResponse(
        build_statement_workbook(statement, statement_date),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="BANG_KE_{statement_date:%d-%m-%Y}.xlsx"'
    )
    return response


def _statement_sort_order(request):
    sort_order = request.GET.get("sort", "asc")
    return sort_order if sort_order in {"asc", "desc"} else "asc"


def _get_statement_data(statement_date, sort_order):
    batch = ImportBatch.objects.filter(statement_date=statement_date, is_active=True).first()
    if batch is None:
        return None, None
    lines = ShipmentLine.objects.filter(shipment__batch=batch).select_related("shipment")
    return batch, build_shipment_statement(lines, sort_order=sort_order)


def _statement_template(request):
    if request.headers.get("HX-Request") == "true":
        return "documents/partials/statement_table.html"
    return "documents/statement.html"
