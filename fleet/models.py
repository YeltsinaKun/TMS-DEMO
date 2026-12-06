from django.db import models
from django.db.models import Q


class VehicleType(models.Model):
    name = models.CharField(max_length=100)
    payload_kg = models.IntegerField()
    fuel_l_per_100km_loaded = models.FloatField()
    fuel_l_per_100km_empty = models.FloatField()

    class Meta:
        db_table = "vehicle_types"
        constraints = [
            models.CheckConstraint(
                condition=Q(payload_kg__gt=0), name="vehicle_type_payload_positive"
            ),
        ]

    def __str__(self):
        return self.name


class Vehicle(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Đang hoạt động"
        MAINTENANCE = "maintenance", "Bảo trì"
        RETIRED = "retired", "Ngừng sử dụng"

    plate_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.ForeignKey("fleet.VehicleType", on_delete=models.PROTECT)
    year = models.IntegerField()
    status = models.CharField(max_length=20, choices=Status.choices)
    home_location = models.ForeignKey("partners.Location", on_delete=models.PROTECT)

    class Meta:
        db_table = "vehicles"

    def __str__(self):
        return self.plate_number


class Driver(models.Model):
    class LicenseClass(models.TextChoices):
        B2 = "B2", "B2"
        C = "C", "C"
        FC = "FC", "FC"

    class Status(models.TextChoices):
        ACTIVE = "active", "Đang hoạt động"
        ON_LEAVE = "on_leave", "Nghỉ phép"
        RESIGNED = "resigned", "Đã nghỉ việc"

    code = models.CharField(max_length=20, unique=True)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    license_class = models.CharField(max_length=2, choices=LicenseClass.choices)
    status = models.CharField(max_length=20, choices=Status.choices)
    hired_date = models.DateField()

    class Meta:
        db_table = "drivers"

    def __str__(self):
        return self.code
