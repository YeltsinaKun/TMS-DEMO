from django.conf import settings
from django.db import models
from django.db.models import Q


class ImportBatch(models.Model):
    statement_date = models.DateField()
    source_filename = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64)
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="shipment_import_batches",
    )
    imported_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    deactivated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="deactivated_shipment_import_batches",
    )
    sheet_count = models.PositiveIntegerField()
    line_count = models.PositiveIntegerField()
    shipment_count = models.PositiveIntegerField()

    class Meta:
        ordering = ("statement_date", "imported_at")
        indexes = [models.Index(fields=("statement_date",), name="doc_batch_date_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=("imported_by", "statement_date", "source_filename"),
                condition=Q(is_active=True),
                name="one_active_batch_per_date_and_file",
            ),
        ]

    def __str__(self):
        return f"{self.statement_date:%Y-%m-%d} import #{self.pk or 'new'}"


class ImportSheet(models.Model):
    batch = models.ForeignKey(ImportBatch, on_delete=models.PROTECT, related_name="sheets")
    name = models.CharField(max_length=64)
    position = models.PositiveSmallIntegerField()
    line_count = models.PositiveIntegerField()
    shipment_count = models.PositiveIntegerField()

    class Meta:
        ordering = ("position",)
        constraints = [
            models.UniqueConstraint(
                fields=("batch", "position"), name="unique_batch_sheet_position"
            ),
            models.UniqueConstraint(fields=("batch", "name"), name="unique_batch_sheet_name"),
        ]

    def __str__(self):
        return self.name


class PendingImport(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="pending_shipment_import",
    )
    source_filename = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64)
    file_data = models.BinaryField(max_length=10 * 1024 * 1024)
    statement_date = models.DateField(null=True, blank=True)
    filename_date = models.DateField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now=True)
    result_snapshot = models.JSONField(null=True, blank=True)
    snapshot_version = models.PositiveSmallIntegerField(default=0)

    def __str__(self):
        return f"{self.source_filename} draft for {self.user}"


class Shipment(models.Model):
    batch = models.ForeignKey(ImportBatch, on_delete=models.PROTECT, related_name="shipments")
    shipment_no = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("shipment_no",)
        constraints = [
            models.UniqueConstraint(
                fields=("batch", "shipment_no"),
                name="unique_shipment_no_per_batch",
            ),
            models.CheckConstraint(
                condition=Q(shipment_no__gt=0),
                name="shipment_no_positive",
            ),
        ]

    def __str__(self):
        return str(self.shipment_no)


class ShipmentLine(models.Model):
    shipment = models.ForeignKey(Shipment, on_delete=models.PROTECT, related_name="lines")
    source_sheet = models.CharField(max_length=64)
    source_row = models.PositiveIntegerField()
    truck_code = models.CharField(max_length=32)
    delivery_no = models.PositiveBigIntegerField()
    order_no = models.CharField(max_length=64, blank=True)
    ship_to = models.CharField(max_length=32, blank=True)
    customer_name = models.CharField(max_length=255)
    district = models.CharField(max_length=128, blank=True)
    material_code = models.CharField(max_length=20)
    description = models.CharField(max_length=255, blank=True)
    pc = models.PositiveIntegerField()

    class Meta:
        ordering = ("shipment__shipment_no", "pk")
        indexes = [
            models.Index(fields=("shipment", "material_code"), name="doc_line_ship_material_idx"),
            models.Index(fields=("shipment", "delivery_no"), name="doc_line_ship_delivery_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(source_row__gt=0),
                name="shipment_line_source_row_positive",
            ),
        ]

    def __str__(self):
        return f"{self.shipment.shipment_no} row {self.source_row}"
