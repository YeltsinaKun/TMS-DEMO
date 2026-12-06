from datetime import UTC, datetime

from django.db import IntegrityError, transaction
from django.test import TestCase

from orders.models import Order, Route
from partners.models import Customer, Location


class OrderConstraintTests(TestCase):
    def setUp(self):
        self.location = Location.objects.create(
            code="LOC-ORDER-01",
            name="Kho đơn hàng",
            address="Địa chỉ kiểm thử",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        self.customer = Customer.objects.create(
            code="KH-ORDER-01",
            name="Khách hàng kiểm thử",
            tax_code="0312456789",
            phone="0901234567",
            email="customer@example.vn",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )

    def make_order(self, **overrides):
        fields = {
            "order_code": "DH-TEST-000001",
            "customer": self.customer,
            "pickup_location": self.location,
            "delivery_location": self.location,
            "cargo_description": "Hàng kiểm thử",
            "weight_kg": 1,
            "volume_m3": 0.1,
            "requested_pickup_at": datetime(2026, 1, 1, tzinfo=UTC),
            "requested_delivery_at": datetime(2026, 1, 2, tzinfo=UTC),
            "revenue_vnd": 1000,
            "status": Order.Status.CONFIRMED,
        }
        fields.update(overrides)
        return Order.objects.create(**fields)

    def test_nonpositive_weight_is_rejected(self):
        for weight in (0, -1):
            with self.subTest(weight=weight):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self.make_order(weight_kg=weight)

    def test_duplicate_order_code_is_rejected(self):
        self.make_order()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_order()

    def test_customer_with_orders_cannot_be_deleted(self):
        self.make_order()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.customer.delete()

    def test_route_with_trips_cannot_be_deleted(self):
        from dispatch.models import Trip
        from fleet.models import Driver, Vehicle, VehicleType

        vehicle_type = VehicleType.objects.create(
            name="Xe tuyến thử",
            payload_kg=1000,
            fuel_l_per_100km_loaded=10.0,
            fuel_l_per_100km_empty=8.0,
        )
        vehicle = Vehicle.objects.create(
            plate_number="51C-888.88",
            vehicle_type=vehicle_type,
            year=2024,
            status=Vehicle.Status.ACTIVE,
            home_location=self.location,
        )
        driver = Driver.objects.create(
            code="TX-ROUTE-01",
            full_name="Tài xế kiểm thử",
            phone="0901234568",
            license_class=Driver.LicenseClass.C,
            status=Driver.Status.ACTIVE,
            hired_date="2020-01-01",
        )
        route = Route.objects.create(
            origin_location=self.location,
            destination_location=self.location,
            distance_km=10,
            toll_cost_vnd=0,
            base_rate_per_ton_vnd=1000,
        )
        Trip.objects.create(
            trip_code="CH-TEST-00001",
            vehicle=vehicle,
            driver=driver,
            route=route,
            planned_start_at=datetime(2026, 1, 1, tzinfo=UTC),
            planned_end_at=datetime(2026, 1, 1, 2, tzinfo=UTC),
            distance_km_actual=10,
            is_empty_return=False,
            status=Trip.Status.PLANNED,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            route.delete()
