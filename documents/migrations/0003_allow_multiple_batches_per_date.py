from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("documents", "0002_pendingimport")]

    operations = [
        migrations.RemoveConstraint(
            model_name="importbatch",
            name="one_active_batch_per_date",
        ),
    ]
