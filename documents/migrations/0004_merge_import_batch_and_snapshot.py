from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0003_allow_multiple_batches_per_date"),
        ("documents", "0003_pendingimport_result_snapshot_and_more"),
    ]

    operations = []
