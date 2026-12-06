from django.conf import settings
from django.db import models
from django.db.models import Q


class Route(models.Model):
    origin_location = models.ForeignKey(
        "partners.Location", on_delete=models.PROTECT, related_name="origin_routes"
    )
    destination_location = models.ForeignKey(
        "partners.Location", on_delete=models.PROTECT, related_name="destination_routes"
    )
    distance_km = models.IntegerField()
    toll_cost_vnd = models.BigIntegerField()
    base_rate_per_ton_vnd = models.BigIntegerField()

    class Meta:
        db_table = "routes"
        constraints = [
            models.CheckConstraint(condition=Q(distance_km__gt=0), name="route_distance_positive"),
        ]

    def __str__(self):
        return f"{self.origin_location_id}→{self.destination_location_id}"


class Order(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Bản nháp"
        CONFIRMED = "confirmed", "Đã xác nhận"
        ASSIGNED = "assigned", "Đã điều phối"
        IN_TRANSIT = "in_transit", "Đang vận chuyển"
        DELIVERED = "delivered", "Đã giao"
        CANCELLED = "cancelled", "Đã hủy"

    order_code = models.CharField(max_length=30, unique=True)
    customer = models.ForeignKey("partners.Customer", on_delete=models.PROTECT)
    pickup_location = models.ForeignKey(
        "partners.Location", on_delete=models.PROTECT, related_name="pickup_orders"
    )
    delivery_location = models.ForeignKey(
        "partners.Location", on_delete=models.PROTECT, related_name="delivery_orders"
    )
    cargo_description = models.CharField(max_length=255)
    weight_kg = models.IntegerField()
    volume_m3 = models.FloatField()
    requested_pickup_at = models.DateTimeField()
    requested_delivery_at = models.DateTimeField()
    actual_delivery_at = models.DateTimeField(null=True, blank=True)
    revenue_vnd = models.BigIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices)
    trip = models.ForeignKey("dispatch.Trip", on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_orders",
    )

    class Meta:
        db_table = "orders"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(weight_kg__gt=0), name="order_weight_positive"),
            models.CheckConstraint(
                condition=Q(revenue_vnd__gte=0), name="order_revenue_nonnegative"
            ),
        ]

    def __str__(self):
        return self.order_code
