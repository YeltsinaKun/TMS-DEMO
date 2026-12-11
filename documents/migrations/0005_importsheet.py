from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("documents", "0004_merge_import_batch_and_snapshot")]

    operations = [
        migrations.CreateModel(
            name="ImportSheet",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=64)),
                ("position", models.PositiveSmallIntegerField()),
                ("line_count", models.PositiveIntegerField()),
                ("shipment_count", models.PositiveIntegerField()),
                ("batch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="sheets", to="documents.importbatch")),
            ],
            options={"ordering": ("position",)},
        ),
        migrations.AddConstraint(model_name="importsheet", constraint=models.UniqueConstraint(fields=("batch", "position"), name="unique_batch_sheet_position")),
        migrations.AddConstraint(model_name="importsheet", constraint=models.UniqueConstraint(fields=("batch", "name"), name="unique_batch_sheet_name")),
    ]
