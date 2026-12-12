import hashlib
from datetime import date, timedelta
from hmac import compare_digest
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from documents.models import ImportBatch, ImportSheet, PendingImport, Shipment, ShipmentLine
from documents.services.shipment_import import (
    ShipmentWorkbookError,
    parse_shipment_workbook,
)
from documents.services.shipment_import_snapshot import (
    SNAPSHOT_VERSION,
    result_to_snapshot,
    snapshot_to_display_result,
)
from documents.services.shipment_store import store_shipment_import
from documents.services.statement_date import statement_date_from_filename
from documents.upload_handlers import MAX_UPLOAD_SIZE


@login_required
@require_http_methods(["GET", "POST"])
def shipment_import(request):
    if request.method == "GET":
        return _render_import_page(request)

    action = request.POST.get("action", "validate")
    if action == "validate":
        return _validate_uploaded_workbook(request)
    if action not in {"save", "confirm", "discard"}:
        return _render_import_result(request, error_message="Choose an import action.", status=400)

    return _handle_pending_import_action(request, action)


def _render_import_page(request):
    today = timezone.localdate()
    context = {
        "today": today,
        "selected_date": today.isoformat(),
        "recent_imports": _recent_imports(request.user),
    }
    pending = _get_pending_import(request.user, defer_file_data=True)
    if pending is not None:
        result = None
        if (
            pending.snapshot_version == SNAPSHOT_VERSION
            and isinstance(pending.result_snapshot, dict)
            and pending.result_snapshot.get("sheets")
        ):
            try:
                result = snapshot_to_display_result(pending.result_snapshot)
            except (KeyError, TypeError, ValueError):
                result = None

        if result is None:
            try:
                result = parse_shipment_workbook(BytesIO(bytes(pending.file_data)))
            except ShipmentWorkbookError as error:
                pending.delete()
                context["error_message"] = str(error)
            else:
                _set_message_totals(result)
                pending.result_snapshot = result_to_snapshot(result)
                pending.snapshot_version = SNAPSHOT_VERSION
                pending.save(update_fields=("result_snapshot", "snapshot_version"))

        if result is not None:
            context.update(
                {
                    "pending_import": pending,
                    "filename": pending.source_filename,
                    "draft_sha256": pending.file_sha256,
                    "statement_date": pending.statement_date,
                    "filename_date": pending.filename_date,
                    "filename_date_mismatch": (
                        pending.filename_date is not None
                        and pending.filename_date != pending.statement_date
                    ),
                    "selected_date": pending.statement_date.isoformat()
                    if pending.statement_date
                    else "",
                    "uploaded_at": pending.uploaded_at,
                    "result": result,
                    **_import_summary(result),
                    "can_import": result.is_valid and pending.statement_date is not None,
                }
            )
    return render(request, "documents/import.html", context)


def _get_pending_import(user, *, defer_file_data=False):
    pending_query = PendingImport.objects.filter(user=user)
    if defer_file_data:
        pending_query = pending_query.defer("file_data")
    pending = pending_query.first()
    if pending and pending.uploaded_at <= timezone.now() - timedelta(days=7):
        pending.delete()
        return None
    return pending


def _validate_uploaded_workbook(request):
    today = timezone.localdate()
    raw_statement_date = request.POST.get("statement_date")
    statement_date = today if raw_statement_date is None else None
    if raw_statement_date and raw_statement_date.strip():
        try:
            statement_date = date.fromisoformat(raw_statement_date.strip())
        except ValueError:
            return _render_import_result(
                request,
                error_message="Choose a valid date.",
                status=400,
            )

    upload = request.FILES.get("workbook")
    error_message = None
    filename_date = None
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
        filename_date = statement_date_from_filename(upload.name, today)
        file_data = upload.read()
        file_sha256 = hashlib.sha256(file_data).hexdigest()
        try:
            result = parse_shipment_workbook(BytesIO(file_data))
        except ShipmentWorkbookError as error:
            error_message = str(error)
        else:
            _set_message_totals(result)

    if error_message:
        return _render_import_result(
            request,
            error_message=error_message,
            filename=upload.name if upload else None,
            statement_date=statement_date,
            filename_date=filename_date,
            status=400,
        )

    pending, _ = PendingImport.objects.update_or_create(
        user=request.user,
        defaults={
            "source_filename": upload.name[:255],
            "file_sha256": file_sha256,
            "file_data": file_data,
            "statement_date": statement_date,
            "filename_date": filename_date,
            "result_snapshot": result_to_snapshot(result),
            "snapshot_version": SNAPSHOT_VERSION,
        },
    )
    return _render_import_result(
        request,
        filename=pending.source_filename,
        file_sha256=file_sha256,
        result=result,
        statement_date=statement_date,
        filename_date=filename_date,
        pending_import=pending,
        draft_sha256=pending.file_sha256,
        uploaded_at=pending.uploaded_at,
        **_import_summary(result),
    )


def _handle_pending_import_action(request, action):
    pending = _get_pending_import(request.user)
    submitted_sha256 = request.POST.get("draft_sha256", "")
    if pending is None or not compare_digest(pending.file_sha256, submitted_sha256):
        return _render_import_result(
            request,
            error_message=(
                "This draft is no longer available or has changed. "
                "Reload the Import page and validate the file again."
            ),
            status=400,
        )

    if action == "discard":
        pending.delete()
        return _render_import_result(request, discarded=True)

    raw_statement_date = request.POST.get("statement_date", "").strip()
    if not raw_statement_date:
        return _render_import_result(
            request,
            error_message="Choose a statement date before importing.",
            status=400,
        )
    try:
        statement_date = date.fromisoformat(raw_statement_date)
    except ValueError:
        return _render_import_result(
            request,
            error_message="Choose a valid statement date.",
            status=400,
        )

    try:
        result = parse_shipment_workbook(BytesIO(bytes(pending.file_data)))
    except ShipmentWorkbookError as error:
        return _render_import_result(
            request,
            error_message=str(error),
            filename=pending.source_filename,
            status=400,
        )
    _set_message_totals(result)

    context = {
        "filename": pending.source_filename,
        "file_sha256": pending.file_sha256,
        "draft_sha256": pending.file_sha256,
        "pending_import": pending,
        "uploaded_at": pending.uploaded_at,
        "result": result,
        "statement_date": statement_date,
        "filename_date": pending.filename_date,
        **_import_summary(result),
    }
    if not result.is_valid:
        return _render_import_result(request, **context)

    active_batch = ImportBatch.objects.filter(
        imported_by=request.user,
        statement_date=statement_date,
        source_filename=pending.source_filename,
        is_active=True,
    ).first()
    confirmed_batch_id = request.POST.get("confirm_batch_id", "")
    confirmed_active = (
        action == "confirm"
        and active_batch
        and str(active_batch.pk) == str(confirmed_batch_id)
        and request.POST.get("confirm_statement_date") == raw_statement_date
        and request.POST.get("confirm_file_sha256") == pending.file_sha256
    )

    if active_batch and not confirmed_active:
        context.update(
            {
                "active_batch": active_batch,
                "active_import_number": ImportBatch.objects.filter(
                    imported_by=request.user, statement_date=statement_date
                ).count(),
                "duplicate_file": active_batch.file_sha256 == pending.file_sha256,
                "confirmation_required": True,
                "active_batch_changed": action == "confirm",
            }
        )
        return _render_import_result(request, **context)

    batch, import_number = store_shipment_import(
        result=result,
        statement_date=statement_date,
        source_filename=pending.source_filename,
        file_sha256=pending.file_sha256,
        user=request.user,
    )
    pending.delete()
    context.update(
        {
            "saved_batch": batch,
            "import_number": import_number,
            "refresh_recent_imports": True,
        }
    )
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
    result_context = {
        "error_message": error_message,
        "filename": filename,
        "result": result,
        "statement_date": statement_date,
        "today": timezone.localdate(),
        "is_htmx": request.headers.get("HX-Request") == "true",
        **context,
    }
    filename_date = result_context.get("filename_date")
    result_context["filename_date_mismatch"] = (
        filename_date is not None and filename_date != statement_date
    )
    if result is not None:
        result_context.update(_import_summary(result))
    if result_context.get("refresh_recent_imports"):
        result_context["recent_imports"] = _recent_imports(request.user)
    return render(
        request,
        "documents/partials/import_result.html",
        result_context,
        status=status,
    )


def _recent_imports(user):
    return (
        ImportBatch.objects.filter(imported_by=user)
        .select_related("imported_by")
        .order_by("-imported_at")[:10]
    )


@login_required
@require_POST
def shipment_import_clear_history(request):
    with transaction.atomic():
        batch_ids = list(
            ImportBatch.objects.filter(imported_by=request.user).values_list("pk", flat=True)
        )
        ShipmentLine.objects.filter(shipment__batch_id__in=batch_ids).delete()
        Shipment.objects.filter(batch_id__in=batch_ids).delete()
        ImportSheet.objects.filter(batch_id__in=batch_ids).delete()
        ImportBatch.objects.filter(imported_by=request.user, pk__in=batch_ids).delete()

    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "documents/partials/recent_imports.html",
            {"recent_imports": _recent_imports(request.user)},
        )
    return redirect("documents:shipment_import")


def _set_message_totals(result):
    for sheet in result.sheets:
        sheet.error_total = len(sheet.errors)
        sheet.warning_total = len(sheet.warnings)


def _import_summary(result):
    sheets = result.sheets
    return {
        "import_sheet_count": len(sheets),
        "import_valid_rows": sum(sheet.valid_rows for sheet in sheets),
        "import_shipment_count": sum(sheet.unique_shipments for sheet in sheets),
    }
