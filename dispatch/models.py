from django.conf import settings
from django.db import models


class CostType(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name_vi = models.CharField(max_length=100)

    class Meta:
        db_table = "cost_types"

    def __str__(self):
        return self.code


class Trip(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Đã lên kế hoạch"
        IN_PROGRESS = "in_progress", "Đang thực hiện"
        COMPLETED = "completed", "Hoàn thành"
        CLOSED = "closed", "Đã chốt"
        CANCELLED = "cancelled", "Đã hủy"

    trip_code = models.CharField(max_length=30, unique=True)
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT)
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT)
    route = models.ForeignKey("orders.Route", on_delete=models.PROTECT)
    planned_start_at = models.DateTimeField()
    planned_end_at = models.DateTimeField()
    actual_start_at = models.DateTimeField(null=True, blank=True)
    actual_end_at = models.DateTimeField(null=True, blank=True)
    distance_km_actual = models.IntegerField()
    is_empty_return = models.BooleanField()
    status = models.CharField(max_length=20, choices=Status.choices)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_trips",
    )

    class Meta:
        db_table = "trips"
        ordering = ["-planned_start_at"]

    def __str__(self):
        return self.trip_code


class TripCost(models.Model):
    trip = models.ForeignKey("dispatch.Trip", on_delete=models.PROTECT)
    cost_type = models.ForeignKey(
        "dispatch.CostType",
        to_field="code",
        db_column="cost_type",
        on_delete=models.PROTECT,
    )
    amount_vnd = models.BigIntegerField()
    incurred_at = models.DateTimeField()
    entered_at = models.DateTimeField()
    note = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_trip_costs",
    )

    class Meta:
        db_table = "trip_costs"
        ordering = ["-incurred_at"]

    def __str__(self):
        return f"{self.trip_id}:{self.cost_type_id}"


class OrderTripAllocation(models.Model):
    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT)
    trip = models.ForeignKey("dispatch.Trip", on_delete=models.PROTECT)
    weight_kg = models.IntegerField()
    revenue_vnd_allocated = models.BigIntegerField()

    class Meta:
        db_table = "order_trip_allocations"
        constraints = [
            models.UniqueConstraint(fields=["order", "trip"], name="unique_order_trip_allocation"),
        ]

    def __str__(self):
        return f"{self.order_id}→{self.trip_id}"
