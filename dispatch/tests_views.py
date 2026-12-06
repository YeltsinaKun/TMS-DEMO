# ruff: noqa: S101

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from dispatch.models import OrderTripAllocation, Trip
from fleet.models import Driver, Vehicle, VehicleType
from orders.models import Order, Route
from partners.models import Customer, Location

BUSINESS_TIME_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


class DispatchBoardTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user(username="dispatcher"))
        self.trip_date = timezone.localtime(timezone=BUSINESS_TIME_ZONE).date()
        self.origin = self.make_location("LOC-ORIGIN", "Kho Tân Bình", "TP. Hồ Chí Minh")
        self.destination = self.make_location("LOC-DEST", "Cảng Cát Lái", "TP. Hồ Chí Minh")
        self.same_province_other_location = self.make_location(
            "LOC-OTHER", "Kho Linh Trung", "TP. Hồ Chí Minh"
        )
        self.hanoi = self.make_location("LOC-HN", "Kho Long Biên", "Hà Nội")
        self.customer = Customer.objects.create(
            code="CUST-DISPATCH",
            name="Công ty Minh Phát",
            tax_code="0312345678",
            phone="0900000000",
            email="minh@example.test",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )
        self.vehicle_type = VehicleType.objects.create(
            name="Xe tải Dispatch",
            payload_kg=1000,
            fuel_l_per_100km_loaded=18.0,
            fuel_l_per_100km_empty=14.0,
        )
        self.vehicle = Vehicle.objects.create(
            plate_number="51C-123.45",
            vehicle_type=self.vehicle_type,
            year=2024,
            status=Vehicle.Status.ACTIVE,
            home_location=self.origin,
        )
        self.driver = Driver.objects.create(
            code="DRV-DISPATCH",
            full_name="Nguyễn Minh Tài",
            phone="0900000001",
            license_class=Driver.LicenseClass.C,
            status=Driver.Status.ACTIVE,
            hired_date=date(2020, 1, 1),
        )
        self.route = Route.objects.create(
            origin_location=self.origin,
            destination_location=self.destination,
            distance_km=25,
            toll_cost_vnd=0,
            base_rate_per_ton_vnd=1000,
        )
        self.trip = self.make_trip()
        self.order = self.make_order("ORD-DISPATCH-001")

    @staticmethod
    def make_location(code, name, province):
        return Location.objects.create(
            code=code,
            name=name,
            address=name,
            province=province,
            lat=10.8,
            lng=106.7,
            location_type=Location.Type.WAREHOUSE,
        )

    def make_trip(self, *, status=Trip.Status.PLANNED):
        start = datetime.combine(self.trip_date, time(8), tzinfo=BUSINESS_TIME_ZONE)
        return Trip.objects.create(
            trip_code=f"TRIP-{Trip.objects.count() + 1:03}",
            vehicle=self.vehicle,
            driver=self.driver,
            route=self.route,
            planned_start_at=start,
            planned_end_at=start + timedelta(hours=3),
            distance_km_actual=25,
            is_empty_return=False,
            status=status,
        )

    def make_order(
        self,
        code,
        *,
        weight=100,
        status=Order.Status.CONFIRMED,
        trip=None,
        pickup=None,
        delivery=None,
    ):
        now = timezone.now()
        return Order.objects.create(
            order_code=code,
            customer=self.customer,
            pickup_location=pickup or self.origin,
            delivery_location=delivery or self.destination,
            cargo_description="Hàng đóng kiện",
            weight_kg=weight,
            volume_m3=1.25,
            requested_pickup_at=now + timedelta(hours=1),
            requested_delivery_at=now + timedelta(days=1),
            revenue_vnd=1_000_000,
            status=status,
            trip=trip,
        )

    def post_assign(self, order=None, trip=None, *, htmx=False):
        headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
        return self.client.post(
            reverse("dispatch:assign"),
            {
                "order": (order or self.order).pk,
                "trip": (trip or self.trip).pk,
                "date": self.trip_date.isoformat(),
            },
            **headers,
        )

    def post_unassign(self, order=None, trip=None, *, htmx=False, client=None):
        headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
        return (client or self.client).post(
            reverse("dispatch:unassign"),
            {
                "order": (order or self.order).pk,
                "trip": (trip or self.trip).pk,
                "date": self.trip_date.isoformat(),
            },
            **headers,
        )

    def test_board_defaults_to_today_and_excludes_draft_orders(self):
        self.make_order("ORD-DRAFT", status=Order.Status.DRAFT)

        response = self.client.get(reverse("dispatch:list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ORD-DISPATCH-001")
        self.assertNotContains(response, "ORD-DRAFT")
        self.assertContains(response, self.trip.trip_code)
        self.assertEqual(response.context["selected_date"], self.trip_date)

    def test_assignment_updates_status_and_trip_load(self):
        response = self.post_assign()

        self.order.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.order.status, Order.Status.ASSIGNED)
        self.assertEqual(self.order.trip_id, self.trip.pk)
        board = self.client.get(
            reverse("dispatch:list"), {"date": self.trip_date, "trip": self.trip.pk}
        )
        self.assertEqual(board.context["selected_trip"].loaded_weight_kg, self.order.weight_kg)

    def test_draft_order_cannot_be_assigned(self):
        draft = self.make_order("ORD-DRAFT-001", status=Order.Status.DRAFT)

        response = self.post_assign(draft)

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Đơn không ở trạng thái chờ điều phối", status_code=400)
        draft.refresh_from_db()
        self.assertIsNone(draft.trip_id)

    def test_order_that_already_has_a_trip_cannot_be_assigned_again(self):
        other_trip = self.make_trip()
        assigned = self.make_order(
            "ORD-ALREADY-ASSIGNED", status=Order.Status.ASSIGNED, trip=other_trip
        )

        response = self.post_assign(assigned)

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Đơn không ở trạng thái chờ điều phối", status_code=400)

    def test_overloaded_order_is_rejected_but_exact_capacity_is_allowed(self):
        self.order.weight_kg = 1001
        self.order.save(update_fields=("weight_kg",))

        overloaded = self.post_assign()

        self.assertEqual(overloaded.status_code, 400)
        self.assertContains(overloaded, "Vượt tải trọng xe: còn trống 1.000 kg", status_code=400)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.trip_id)

        self.order.weight_kg = self.vehicle_type.payload_kg
        self.order.save(update_fields=("weight_kg",))
        exact_capacity = self.post_assign()

        self.assertEqual(exact_capacity.status_code, 302)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.ASSIGNED)

    def test_allocated_weight_is_included_in_capacity(self):
        allocated_order = self.make_order("ORD-SPLIT-001", weight=800, status=Order.Status.ASSIGNED)
        OrderTripAllocation.objects.create(
            order=allocated_order,
            trip=self.trip,
            weight_kg=800,
            revenue_vnd_allocated=500_000,
        )
        self.order.weight_kg = 201
        self.order.save(update_fields=("weight_kg",))

        rejected = self.post_assign()

        self.assertEqual(rejected.status_code, 400)
        self.assertContains(rejected, "Vượt tải trọng xe: còn trống 200 kg", status_code=400)
        self.order.weight_kg = 200
        self.order.save(update_fields=("weight_kg",))
        accepted = self.post_assign()
        self.assertEqual(accepted.status_code, 302)

    def test_completed_closed_and_cancelled_trips_reject_assignment(self):
        for status in (Trip.Status.COMPLETED, Trip.Status.CLOSED, Trip.Status.CANCELLED):
            with self.subTest(status=status):
                self.trip.status = status
                self.trip.save(update_fields=("status",))

                response = self.post_assign()

                self.assertEqual(response.status_code, 400)
                self.assertContains(response, "Chuyến đã đóng hoặc đã hủy", status_code=400)
                self.order.refresh_from_db()
                self.assertIsNone(self.order.trip_id)

    def test_in_progress_trip_accepts_assignment(self):
        self.trip.status = Trip.Status.IN_PROGRESS
        self.trip.save(update_fields=("status",))

        response = self.post_assign()

        self.assertEqual(response.status_code, 302)
        self.order.refresh_from_db()
        self.assertEqual(self.order.trip_id, self.trip.pk)

    def test_pickup_province_must_match_route_origin(self):
        self.order.pickup_location = self.hanoi
        self.order.save(update_fields=("pickup_location",))

        response = self.post_assign()

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "lấy: Hà Nội", status_code=400)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.trip_id)

    def test_delivery_province_must_match_route_destination(self):
        self.order.delivery_location = self.hanoi
        self.order.save(update_fields=("delivery_location",))

        response = self.post_assign()

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "giao: Hà Nội", status_code=400)

    def test_different_locations_in_the_same_province_match(self):
        self.order.pickup_location = self.same_province_other_location
        self.order.delivery_location = self.same_province_other_location
        self.order.save(update_fields=("pickup_location", "delivery_location"))

        response = self.post_assign()

        self.assertEqual(response.status_code, 302)
        self.order.refresh_from_db()
        self.assertEqual(self.order.trip_id, self.trip.pk)

    def test_unassign_changes_assigned_order_back_to_confirmed(self):
        self.order.status = Order.Status.ASSIGNED
        self.order.trip = self.trip
        self.order.save(update_fields=("status", "trip"))

        response = self.post_unassign()

        self.order.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.order.status, Order.Status.CONFIRMED)
        self.assertIsNone(self.order.trip_id)

    def test_in_transit_delivered_and_cancelled_orders_cannot_be_unassigned(self):
        for status in (
            Order.Status.IN_TRANSIT,
            Order.Status.DELIVERED,
            Order.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                self.order.status = status
                self.order.trip = self.trip
                self.order.save(update_fields=("status", "trip"))

                response = self.post_unassign()

                self.assertEqual(response.status_code, 400)
                self.assertContains(
                    response, "Đơn đã vận chuyển, không thể bỏ gán", status_code=400
                )
                self.order.refresh_from_db()
                self.assertEqual(self.order.status, status)
                self.assertEqual(self.order.trip_id, self.trip.pk)

    def test_two_sequential_assignment_attempts_only_apply_once(self):
        first = self.post_assign()
        second = self.post_assign()

        self.order.refresh_from_db()
        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(self.order.status, Order.Status.ASSIGNED)
        self.assertEqual(self.order.trip_id, self.trip.pk)

    def test_htmx_assignment_returns_only_dispatch_fragment(self):
        response = self.post_assign(htmx=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="dispatch-board"')
        self.assertContains(response, "ORD-DISPATCH-001")
        self.assertNotContains(response, "<html")

    def test_htmx_date_change_returns_dispatch_fragment(self):
        next_day = self.trip_date + timedelta(days=1)

        response = self.client.get(
            reverse("dispatch:list"),
            {"date": next_day.isoformat()},
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="dispatch-board"')
        self.assertNotContains(response, self.trip.trip_code)

    def test_missing_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(get_user_model().objects.get(username="dispatcher"))

        response = self.post_unassign(client=csrf_client)

        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()

        response = self.client.get(reverse("dispatch:list"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)
