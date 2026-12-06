from django.db import IntegrityError, transaction
from django.test import TestCase

from fleet.models import Vehicle, VehicleType
from partners.models import Location


class FleetConstraintTests(TestCase):
    def test_duplicate_vehicle_plate_is_rejected(self):
        location = Location.objects.create(
            code="LOC-TEST-DUP-01",
            name="Kho kiểm thử",
            address="Địa chỉ kiểm thử",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        vehicle_type = VehicleType.objects.create(
            name="Xe kiểm thử",
            payload_kg=1000,
            fuel_l_per_100km_loaded=10.0,
            fuel_l_per_100km_empty=8.0,
        )
        fields = {
            "plate_number": "51C-123.45",
            "vehicle_type": vehicle_type,
            "year": 2024,
            "status": Vehicle.Status.ACTIVE,
            "home_location": location,
        }
        Vehicle.objects.create(**fields)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Vehicle.objects.create(**fields)

    def test_vehicle_type_with_vehicles_cannot_be_deleted(self):
        location = Location.objects.create(
            code="LOC-TEST-01",
            name="Kho kiểm thử",
            address="Địa chỉ kiểm thử",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        vehicle_type = VehicleType.objects.create(
            name="Xe thử nghiệm",
            payload_kg=1000,
            fuel_l_per_100km_loaded=10.5,
            fuel_l_per_100km_empty=8.0,
        )
        Vehicle.objects.create(
            plate_number="51C-123.45",
            vehicle_type=vehicle_type,
            year=2024,
            status=Vehicle.Status.ACTIVE,
            home_location=location,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            vehicle_type.delete()
