from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("documents", "0006_backfill_importsheet")]
    operations = [
        migrations.AddConstraint(
            model_name="importbatch",
            constraint=models.UniqueConstraint(fields=("statement_date", "source_filename"), condition=Q(is_active=True), name="one_active_batch_per_date_and_file"),
        ),
    ]
