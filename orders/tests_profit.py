from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dispatch.models import CostType, OrderTripAllocation, Trip, TripCost
from fleet.models import Driver, Vehicle, VehicleType
from orders.models import Order, Route
from partners.models import Customer, Location


class OrderProfitViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = Customer.objects.create(
            code="CUST-ORDER-PL",
            name="Công ty Đơn Lãi Lỗ",
            tax_code="0313333333",
            phone="0902000000",
            email="order-profit@example.test",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )
        cls.origin = Location.objects.create(
            code="LOC-ORDER-PL-1",
            name="Kho Đơn Lãi Lỗ",
            address="Quận Tân Bình",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        cls.destination = Location.objects.create(
            code="LOC-ORDER-PL-2",
            name="Cảng Đơn Lãi Lỗ",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            lat=10.7,
            lng=106.8,
            location_type=Location.Type.PORT,
        )
        cls.route = Route.objects.create(
            origin_location=cls.origin,
            destination_location=cls.destination,
            distance_km=100,
            toll_cost_vnd=100_000,
            base_rate_per_ton_vnd=1_000_000,
        )
        vehicle_type = VehicleType.objects.create(
            name="Xe đơn P&L",
            payload_kg=15_000,
            fuel_l_per_100km_loaded=20.0,
            fuel_l_per_100km_empty=15.0,
        )
        cls.vehicle = Vehicle.objects.create(
            plate_number="51C-OPL-001",
            vehicle_type=vehicle_type,
            year=2024,
            status=Vehicle.Status.ACTIVE,
            home_location=cls.origin,
        )
        cls.driver = Driver.objects.create(
            code="DRV-OPL-001",
            full_name="Nguyễn Văn Kiểm Tra",
            phone="0902000001",
            license_class=Driver.LicenseClass.C,
            status=Driver.Status.ACTIVE,
            hired_date=timezone.localdate(),
        )

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user(username="order-profit"))

    def make_trip(self, code, *, toll_cost):
        start = timezone.now() + timedelta(days=1)
        trip = Trip.objects.create(
            trip_code=code,
            vehicle=self.vehicle,
            driver=self.driver,
            route=self.route,
            planned_start_at=start,
            planned_end_at=start + timedelta(hours=3),
            distance_km_actual=100,
            is_empty_return=False,
            status=Trip.Status.CLOSED,
        )
        for cost_type in ("fuel", "toll", "driver_allowance"):
            cost_type_obj, _created = CostType.objects.get_or_create(
                code=cost_type, defaults={"name_vi": cost_type}
            )
            amount = toll_cost if cost_type == "toll" else 0
            TripCost.objects.create(
                trip=trip,
                cost_type=cost_type_obj,
                amount_vnd=amount,
                incurred_at=timezone.now(),
                entered_at=timezone.now(),
                note="",
            )
        return trip

    def make_order(self, code, *, revenue, trip=None):
        now = timezone.now()
        return Order.objects.create(
            order_code=code,
            customer=self.customer,
            pickup_location=self.origin,
            delivery_location=self.destination,
            cargo_description="Kiểm tra drawer P&L",
            weight_kg=100,
            volume_m3=1.0,
            requested_pickup_at=now,
            requested_delivery_at=now + timedelta(days=1),
            revenue_vnd=revenue,
            status=Order.Status.ASSIGNED if trip else Order.Status.CONFIRMED,
            trip=trip,
        )

    def test_loss_trip_filter_matches_direct_and_allocated_orders_and_counts_all(self):
        loss_trip = self.make_trip("TRIP-ORDER-LOSS", toll_cost=400_000)
        positive_trip = self.make_trip("TRIP-ORDER-PROFIT", toll_cost=100_000)
        direct_loss_order = self.make_order("ORD-LOSS-DIRECT", revenue=100_000, trip=loss_trip)
        allocated_loss_order = self.make_order("ORD-LOSS-ALLOC", revenue=500_000)
        OrderTripAllocation.objects.create(
            order=allocated_loss_order,
            trip=loss_trip,
            weight_kg=100,
            revenue_vnd_allocated=100_000,
        )
        self.make_order("ORD-PROFIT-DIRECT", revenue=1_000_000, trip=positive_trip)

        response = self.client.get(reverse("orders:list"), {"view": "loss_trip", "per": 1})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["view_counts"]["loss_trip"], 2)
        self.assertEqual(response.context["orders_page"].paginator.count, 2)
        self.assertContains(response, "Đơn thuộc chuyến lỗ")
        self.assertNotContains(response, "ORD-PROFIT-DIRECT")
        self.assertIn(
            response.context["orders_page"].object_list[0].pk,
            {direct_loss_order.pk, allocated_loss_order.pk},
        )

    def test_drawer_shows_order_allocation_and_trip_profit(self):
        loss_trip = self.make_trip("TRIP-DRAWER-LOSS", toll_cost=400_000)
        order = self.make_order("ORD-DRAWER-LOSS", revenue=100_000)
        OrderTripAllocation.objects.create(
            order=order,
            trip=loss_trip,
            weight_kg=100,
            revenue_vnd_allocated=100_000,
        )

        response = self.client.get(reverse("orders:list"), {"selected": order.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, loss_trip.trip_code)
        self.assertContains(response, "Doanh thu đơn vào chuyến")
        self.assertContains(response, "100.000 đ")
        self.assertContains(response, "−300.000 đ")

    def test_unassigned_order_drawer_says_no_trip_assigned(self):
        order = self.make_order("ORD-DRAWER-UNASSIGNED", revenue=200_000)

        response = self.client.get(reverse("orders:list"), {"selected": order.pk})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, ">Chưa gán chuyến</div>")
