import json
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from dispatch.models import CostType, OrderTripAllocation, Trip, TripCost
from dispatch.services.profit import (
    calculate_trip_profit,
    calculate_trip_profits,
    count_duplicate_trip_allocations,
    summarize_trip_profits,
)
from fleet.models import Driver, Vehicle, VehicleType
from orders.models import Order, Route
from partners.models import Customer, Location


class TripProfitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = Customer.objects.create(
            code="CUST-PROFIT",
            name="Công ty Kiểm tra Lãi Lỗ",
            tax_code="0312222222",
            phone="0901000000",
            email="profit@example.test",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )
        cls.origin = Location.objects.create(
            code="LOC-PROFIT-1",
            name="Kho Kiểm tra",
            address="Quận Tân Bình",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        cls.destination = Location.objects.create(
            code="LOC-PROFIT-2",
            name="Cảng Kiểm tra",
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
            name="Xe kiểm tra lãi lỗ",
            payload_kg=20_000,
            fuel_l_per_100km_loaded=20.0,
            fuel_l_per_100km_empty=15.0,
        )
        cls.vehicle = Vehicle.objects.create(
            plate_number="51C-PL-001",
            vehicle_type=vehicle_type,
            year=2024,
            status=Vehicle.Status.ACTIVE,
            home_location=cls.origin,
        )
        cls.driver = Driver.objects.create(
            code="DRV-PL-001",
            full_name="Nguyễn Minh",
            phone="0901000001",
            license_class=Driver.LicenseClass.C,
            status=Driver.Status.ACTIVE,
            hired_date=timezone.localdate(),
        )

    def make_trip(self, code, *, status=Trip.Status.CLOSED, is_empty_return=False):
        start = timezone.now() + timedelta(days=1)
        return Trip.objects.create(
            trip_code=code,
            vehicle=self.vehicle,
            driver=self.driver,
            route=self.route,
            planned_start_at=start,
            planned_end_at=start + timedelta(hours=3),
            distance_km_actual=100,
            is_empty_return=is_empty_return,
            status=status,
        )

    def make_order(self, code, *, revenue, trip=None, status=None):
        now = timezone.now()
        return Order.objects.create(
            order_code=code,
            customer=self.customer,
            pickup_location=self.origin,
            delivery_location=self.destination,
            cargo_description="Kiểm tra P&L",
            weight_kg=100,
            volume_m3=1.0,
            requested_pickup_at=now,
            requested_delivery_at=now + timedelta(days=1),
            revenue_vnd=revenue,
            status=status or (Order.Status.ASSIGNED if trip else Order.Status.CONFIRMED),
            trip=trip,
        )

    def add_cost(self, trip, cost_type, amount):
        cost_type_obj, _created = CostType.objects.get_or_create(
            code=cost_type, defaults={"name_vi": cost_type}
        )
        now = timezone.now()
        return TripCost.objects.create(
            trip=trip,
            cost_type=cost_type_obj,
            amount_vnd=amount,
            incurred_at=now,
            entered_at=now,
            note="",
        )

    def add_required_costs(self, trip):
        for cost_type in ("fuel", "toll", "driver_allowance"):
            self.add_cost(trip, cost_type, 0)

    def test_all_eight_golden_cases_match_expected_profit(self):
        cases_path = Path(__file__).resolve().parents[1] / "docs" / "deferred" / "golden_cases.json"
        cases = json.loads(cases_path.read_text(encoding="utf-8"))

        for case in cases:
            with self.subTest(case=case["case_id"]):
                trip = self.make_trip(
                    case["trip"]["trip_code"],
                    status=case["trip"]["status"],
                    is_empty_return=case["trip"]["is_empty_return"],
                )
                for order_data in case["orders"]:
                    is_allocated = "revenue_vnd_allocated" in order_data
                    order = self.make_order(
                        order_data["order_code"],
                        revenue=order_data.get(
                            "revenue_vnd", order_data.get("total_order_revenue_vnd", 0)
                        ),
                        trip=None if is_allocated else trip,
                    )
                    if is_allocated:
                        OrderTripAllocation.objects.create(
                            order=order,
                            trip=trip,
                            weight_kg=order_data["allocated_weight_kg"],
                            revenue_vnd_allocated=order_data["revenue_vnd_allocated"],
                        )
                for cost_data in case["trip_costs"]:
                    self.add_cost(trip, cost_data["cost_type"], cost_data["amount_vnd"])

                result = calculate_trip_profit(trip)
                self.assertEqual(result.profit_vnd, case["expected_profit_vnd"])

    def test_closed_trip_with_required_costs_is_not_provisional(self):
        trip = self.make_trip("TRIP-PROFIT-CLOSED")
        self.add_required_costs(trip)

        result = calculate_trip_profit(trip)

        self.assertFalse(result.is_provisional)
        self.assertEqual(result.provisional_reasons, [])

    def test_completed_trip_is_provisional_until_closed(self):
        trip = self.make_trip("TRIP-PROFIT-COMPLETED", status=Trip.Status.COMPLETED)
        self.add_required_costs(trip)

        result = calculate_trip_profit(trip)

        self.assertTrue(result.is_provisional)
        self.assertTrue(any("chưa đóng" in reason.lower() for reason in result.provisional_reasons))

    def test_missing_fuel_is_reported_as_a_provisional_reason(self):
        trip = self.make_trip("TRIP-PROFIT-NO-FUEL")
        self.add_cost(trip, "toll", 0)
        self.add_cost(trip, "driver_allowance", 0)

        result = calculate_trip_profit(trip)

        self.assertTrue(result.is_provisional)
        self.assertTrue(any("fuel" in reason for reason in result.provisional_reasons))

    def test_negative_cost_is_included_in_cost_total(self):
        trip = self.make_trip("TRIP-PROFIT-REFUND")
        self.make_order("ORD-PROFIT-REFUND", revenue=1_000_000, trip=trip)
        self.add_required_costs(trip)
        self.add_cost(trip, "toll", -200_000)

        result = calculate_trip_profit(trip)

        self.assertEqual(result.cost_vnd, -200_000)
        self.assertEqual(result.profit_vnd, 1_200_000)

    def test_cancelled_order_revenue_is_excluded(self):
        trip = self.make_trip("TRIP-PROFIT-CANCELLED-ORDER")
        self.make_order(
            "ORD-PROFIT-CANCELLED",
            revenue=5_000_000,
            trip=trip,
            status=Order.Status.CANCELLED,
        )
        self.make_order("ORD-PROFIT-LIVE", revenue=1_000_000, trip=trip)

        result = calculate_trip_profit(trip)

        self.assertEqual(result.revenue_vnd, 1_000_000)

    def test_duplicate_direct_and_allocated_pair_is_reported_and_not_double_counted(self):
        trip = self.make_trip("TRIP-PROFIT-DUPLICATE")
        order = self.make_order("ORD-PROFIT-DUPLICATE", revenue=1_000_000, trip=trip)
        OrderTripAllocation.objects.create(
            order=order,
            trip=trip,
            weight_kg=50,
            revenue_vnd_allocated=700_000,
        )

        with self.assertLogs("dispatch.services.profit", level="ERROR"):
            result = calculate_trip_profit(trip)

        self.assertEqual(result.revenue_vnd, 1_000_000)
        self.assertEqual(count_duplicate_trip_allocations(), 1)

    def test_cancelled_trip_has_no_profit(self):
        trip = self.make_trip("TRIP-PROFIT-CANCELLED", status=Trip.Status.CANCELLED)
        self.make_order("ORD-PROFIT-CANCELLED-TRIP", revenue=1_000_000, trip=trip)

        result = calculate_trip_profit(trip)

        self.assertTrue(result.is_cancelled)
        self.assertIsNone(result.profit_vnd)

    def test_empty_return_has_zero_revenue_and_keeps_costs(self):
        trip = self.make_trip("TRIP-PROFIT-EMPTY", is_empty_return=True)
        self.add_cost(trip, "fuel", 300_000)

        result = calculate_trip_profit(trip)

        self.assertTrue(result.is_empty_return)
        self.assertEqual(result.revenue_vnd, 0)
        self.assertEqual(result.cost_vnd, 300_000)
        self.assertEqual(result.profit_vnd, -300_000)

    def test_daily_summary_totals_profit_and_provisional_trip_count(self):
        closed = self.make_trip("TRIP-PROFIT-DAY-CLOSED")
        self.make_order("ORD-PROFIT-DAY-CLOSED", revenue=1_000_000, trip=closed)
        self.add_required_costs(closed)
        self.add_cost(closed, "repair", 200_000)
        provisional = self.make_trip("TRIP-PROFIT-DAY-OPEN", status=Trip.Status.COMPLETED)
        self.make_order("ORD-PROFIT-DAY-OPEN", revenue=500_000, trip=provisional)
        cancelled = self.make_trip("TRIP-PROFIT-DAY-CANCELLED", status=Trip.Status.CANCELLED)
        self.make_order("ORD-PROFIT-DAY-CANCELLED", revenue=900_000, trip=cancelled)

        profits = calculate_trip_profits((closed, provisional, cancelled))
        total = summarize_trip_profits(profits.values())

        self.assertEqual(total.revenue_vnd, 1_500_000)
        self.assertEqual(total.cost_vnd, 200_000)
        self.assertEqual(total.profit_vnd, sum(p.profit_vnd or 0 for p in profits.values()))
        self.assertEqual(total.provisional_trip_count, 1)
        self.assertEqual(total.trip_count, 2)

    def test_query_count_does_not_grow_with_trip_count(self):
        one_trip = self.make_trip("TRIP-PROFIT-QUERY-1")
        many_trips = [one_trip] + [
            self.make_trip(f"TRIP-PROFIT-QUERY-{index}") for index in range(2, 6)
        ]

        with CaptureQueriesContext(connection) as one_trip_queries:
            calculate_trip_profits([one_trip])
        with CaptureQueriesContext(connection) as many_trip_queries:
            calculate_trip_profits(many_trips)

        self.assertEqual(len(one_trip_queries), len(many_trip_queries))


class DispatchProfitViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = Customer.objects.create(
            code="CUST-DISPATCH-PL",
            name="Công ty Dispatch P&L",
            tax_code="0314444444",
            phone="0903000000",
            email="dispatch-profit@example.test",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )
        cls.origin = Location.objects.create(
            code="LOC-DISPATCH-PL-1",
            name="Kho Dispatch P&L",
            address="Quận Tân Bình",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        cls.destination = Location.objects.create(
            code="LOC-DISPATCH-PL-2",
            name="Cảng Dispatch P&L",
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
            name="Xe Dispatch P&L",
            payload_kg=15_000,
            fuel_l_per_100km_loaded=20.0,
            fuel_l_per_100km_empty=15.0,
        )
        cls.vehicle = Vehicle.objects.create(
            plate_number="51C-DPL-001",
            vehicle_type=vehicle_type,
            year=2024,
            status=Vehicle.Status.ACTIVE,
            home_location=cls.origin,
        )
        cls.driver = Driver.objects.create(
            code="DRV-DPL-001",
            full_name="Nguyễn Văn Dispatch",
            phone="0903000001",
            license_class=Driver.LicenseClass.C,
            status=Driver.Status.ACTIVE,
            hired_date=timezone.localdate(),
        )

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user(username="dispatch-profit"))
        self.business_zone = ZoneInfo("Asia/Ho_Chi_Minh")
        self.trip_date = timezone.localtime(timezone=self.business_zone).date()

    def make_trip(self, code, *, status=Trip.Status.CLOSED):
        start = datetime.combine(self.trip_date, time(8), tzinfo=self.business_zone)
        return Trip.objects.create(
            trip_code=code,
            vehicle=self.vehicle,
            driver=self.driver,
            route=self.route,
            planned_start_at=start,
            planned_end_at=start + timedelta(hours=3),
            distance_km_actual=100,
            is_empty_return=False,
            status=status,
        )

    def add_required_costs(self, trip):
        for code in ("fuel", "toll", "driver_allowance"):
            cost_type, _created = CostType.objects.get_or_create(
                code=code, defaults={"name_vi": code}
            )
            now = timezone.now()
            TripCost.objects.create(
                trip=trip,
                cost_type=cost_type,
                amount_vnd=0,
                incurred_at=now,
                entered_at=now,
                note="",
            )

    def make_order(self, trip, *, code, revenue):
        now = timezone.now()
        return Order.objects.create(
            order_code=code,
            customer=self.customer,
            pickup_location=self.origin,
            delivery_location=self.destination,
            cargo_description="Dispatch P&L view",
            weight_kg=100,
            volume_m3=1.0,
            requested_pickup_at=now,
            requested_delivery_at=now + timedelta(days=1),
            revenue_vnd=revenue,
            status=Order.Status.ASSIGNED,
            trip=trip,
        )

    def test_dispatch_shows_trip_equation_and_daily_summary(self):
        trip = self.make_trip("TRIP-DISPATCH-PL-CLOSED")
        self.add_required_costs(trip)
        self.make_order(trip, code="ORD-DISPATCH-PL-CLOSED", revenue=1_000_000)

        response = self.client.get(reverse("dispatch:list"), {"date": self.trip_date.isoformat()})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tổng trong ngày")
        self.assertContains(response, "Doanh thu 1.000.000 đ")
        self.assertContains(response, "Chi phí 0 đ")
        self.assertContains(response, "1.000.000 đ")

    def test_cancelled_trip_shows_cancelled_without_financial_amount(self):
        trip = self.make_trip("TRIP-DISPATCH-PL-CANCELLED", status=Trip.Status.CANCELLED)
        self.make_order(trip, code="ORD-DISPATCH-PL-CANCELLED", revenue=123_456)

        response = self.client.get(reverse("dispatch:list"), {"date": self.trip_date.isoformat()})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Đã hủy")
        self.assertNotContains(response, "123.456 đ")
