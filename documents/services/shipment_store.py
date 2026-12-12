from django.db import transaction
from django.utils import timezone

from documents.models import ImportBatch, ImportSheet, Shipment, ShipmentLine


@transaction.atomic
def store_shipment_import(*, result, statement_date, source_filename, file_sha256, user):
    if not result.is_valid:
        raise ValueError("Cannot store a workbook that has validation errors.")

    active_batch = (
        ImportBatch.objects.select_for_update()
        .filter(
            imported_by=user,
            statement_date=statement_date,
            source_filename=source_filename,
            is_active=True,
        )
        .first()
    )
    if active_batch:
        active_batch.is_active = False
        active_batch.deactivated_at = timezone.now()
        active_batch.deactivated_by = user
        active_batch.save(update_fields=("is_active", "deactivated_at", "deactivated_by"))

    batch_number = (
        ImportBatch.objects.filter(imported_by=user, statement_date=statement_date).count() + 1
    )
    lines = [line for shipment_group in result.shipments for line in shipment_group.lines]
    batch = ImportBatch.objects.create(
        statement_date=statement_date,
        source_filename=source_filename[:255],
        file_sha256=file_sha256,
        imported_by=user,
        sheet_count=len(result.sheets),
        line_count=len(lines),
        shipment_count=len(result.shipments),
    )

    Shipment.objects.bulk_create(
        [Shipment(batch=batch, shipment_no=group.shipment_no) for group in result.shipments],
        batch_size=1000,
    )
    shipments_by_number = dict(
        Shipment.objects.filter(batch=batch).values_list("shipment_no", "pk")
    )
    ShipmentLine.objects.bulk_create(
        [
            ShipmentLine(
                shipment_id=shipments_by_number[line.shipment_no],
                source_sheet=line.source_sheet,
                source_row=line.source_row,
                truck_code=line.truck_code,
                delivery_no=line.delivery_no,
                order_no=line.order_no,
                ship_to=line.ship_to,
                customer_name=line.customer_name,
                district=line.district,
                material_code=line.material_code,
                description=line.description[:255],
                pc=line.pc,
            )
            for line in lines
        ],
        batch_size=1000,
    )
    position = 0
    for sheet in result.sheets:
        if not sheet.import_lines:
            continue
        ImportSheet.objects.create(
            batch=batch,
            name=sheet.sheet_name,
            position=position,
            line_count=len(sheet.import_lines),
            shipment_count=len({line.shipment_no for line in sheet.import_lines}),
        )
        position += 1
    return batch, batch_number
