from django.db import migrations
from django.utils import timezone


def backfill(apps, schema_editor):
    Batch = apps.get_model("documents", "ImportBatch")
    Sheet = apps.get_model("documents", "ImportSheet")
    Line = apps.get_model("documents", "ShipmentLine")
    for batch in Batch.objects.all().iterator():
        names = list(Line.objects.filter(shipment__batch_id=batch.pk).values_list("source_sheet", flat=True).distinct().order_by("source_sheet"))
        for position, name in enumerate(names):
            lines = Line.objects.filter(shipment__batch_id=batch.pk, source_sheet=name)
            Sheet.objects.create(batch_id=batch.pk, name=name, position=position, line_count=lines.count(), shipment_count=lines.values("shipment_id").distinct().count())
    seen = set()
    for batch in Batch.objects.filter(is_active=True).order_by("statement_date", "source_filename", "-imported_at", "-pk").iterator():
        key = (batch.statement_date, batch.source_filename)
        if key in seen:
            batch.is_active = False
            batch.deactivated_at = timezone.now()
            batch.deactivated_by = None
            batch.save(update_fields=("is_active", "deactivated_at", "deactivated_by"))
        else:
            seen.add(key)


class Migration(migrations.Migration):
    dependencies = [("documents", "0005_importsheet")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
