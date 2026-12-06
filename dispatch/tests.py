from datetime import UTC, datetime

from django.db import IntegrityError, transaction
from django.test import TestCase

from dispatch.models import CostType, OrderTripAllocation, Trip, TripCost
from fleet.models import Driver, Vehicle, VehicleType
from orders.models import Order, Route
from partners.models import Customer, Location


class DispatchConstraintTests(TestCase):
    def setUp(self):
        self.location = Location.objects.create(
            code="LOC-DISPATCH-01",
            name="Kho điều phối",
            address="Địa chỉ kiểm thử",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        self.customer = Customer.objects.create(
            code="KH-DISPATCH-01",
            name="Khách hàng điều phối",
            tax_code="0312456789",
            phone="0901234567",
            email="dispatch@example.vn",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )
        vehicle_type = VehicleType.objects.create(
            name="Xe điều phối",
            payload_kg=1000,
            fuel_l_per_100km_loaded=10.0,
            fuel_l_per_100km_empty=8.0,
        )
        self.vehicle = Vehicle.objects.create(
            plate_number="51C-777.77",
            vehicle_type=vehicle_type,
            year=2024,
            status=Vehicle.Status.ACTIVE,
            home_location=self.location,
        )
        self.driver = Driver.objects.create(
            code="TX-DISPATCH-01",
            full_name="Tài xế điều phối",
            phone="0901234568",
            license_class=Driver.LicenseClass.C,
            status=Driver.Status.ACTIVE,
            hired_date="2020-01-01",
        )
        self.route = Route.objects.create(
            origin_location=self.location,
            destination_location=self.location,
            distance_km=10,
            toll_cost_vnd=0,
            base_rate_per_ton_vnd=1000,
        )
        self.trip = Trip.objects.create(
            trip_code="CH-DISPATCH-0001",
            vehicle=self.vehicle,
            driver=self.driver,
            route=self.route,
            planned_start_at=datetime(2026, 1, 1, tzinfo=UTC),
            planned_end_at=datetime(2026, 1, 1, 2, tzinfo=UTC),
            distance_km_actual=10,
            is_empty_return=False,
            status=Trip.Status.PLANNED,
        )
        self.order = Order.objects.create(
            order_code="DH-DISPATCH-0001",
            customer=self.customer,
            pickup_location=self.location,
            delivery_location=self.location,
            cargo_description="Hàng kiểm thử",
            weight_kg=1,
            volume_m3=0.1,
            requested_pickup_at=datetime(2026, 1, 1, tzinfo=UTC),
            requested_delivery_at=datetime(2026, 1, 2, tzinfo=UTC),
            revenue_vnd=1000,
            status=Order.Status.CONFIRMED,
        )
        self.cost_type = CostType.objects.create(code="toll", name_vi="Phí cầu đường")

    def test_negative_cost_is_saved(self):
        cost = TripCost.objects.create(
            trip=self.trip,
            cost_type=self.cost_type,
            amount_vnd=-150000,
            incurred_at=datetime(2026, 1, 1, tzinfo=UTC),
            entered_at=datetime(2026, 1, 1, tzinfo=UTC),
            note="Hoàn phí",
        )

        self.assertEqual(TripCost.objects.get(pk=cost.pk).amount_vnd, -150000)

    def test_duplicate_order_trip_allocation_is_rejected(self):
        OrderTripAllocation.objects.create(
            order=self.order,
            trip=self.trip,
            weight_kg=1,
            revenue_vnd_allocated=1000,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderTripAllocation.objects.create(
                order=self.order,
                trip=self.trip,
                weight_kg=1,
                revenue_vnd_allocated=1000,
            )

    def test_duplicate_trip_code_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Trip.objects.create(
                trip_code=self.trip.trip_code,
                vehicle=self.vehicle,
                driver=self.driver,
                route=self.route,
                planned_start_at=datetime(2026, 2, 1, tzinfo=UTC),
                planned_end_at=datetime(2026, 2, 1, 2, tzinfo=UTC),
                distance_km_actual=10,
                is_empty_return=False,
                status=Trip.Status.PLANNED,
            )
