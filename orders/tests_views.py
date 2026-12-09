from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from orders.models import Order
from partners.models import Customer, Location


class OrderListViewTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user(username="staff"))

    @classmethod
    def setUpTestData(cls):
        cls.customer = Customer.objects.create(
            code="CUST-1",
            name="Công ty Minh Phát",
            tax_code="0312345678",
            phone="0900000000",
            email="minh@example.test",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )
        cls.pickup = Location.objects.create(
            code="PICK-1",
            name="Kho KCN Tân Bình",
            address="Tân Bình",
            province="TP. Hồ Chí Minh",
            lat=10.8,
            lng=106.6,
            location_type=Location.Type.WAREHOUSE,
        )
        cls.delivery = Location.objects.create(
            code="DROP-1",
            name="Cảng Cát Lái",
            address="Thủ Đức",
            province="TP. Hồ Chí Minh",
            lat=10.77,
            lng=106.8,
            location_type=Location.Type.PORT,
        )

    def make_order(self, code, *, status=Order.Status.CONFIRMED, delivery_at=None):
        now = timezone.now()
        return Order.objects.create(
            order_code=code,
            customer=self.customer,
            pickup_location=self.pickup,
            delivery_location=self.delivery,
            cargo_description="Hàng tổng hợp",
            weight_kg=100,
            volume_m3=1.25,
            requested_pickup_at=now,
            requested_delivery_at=delivery_at or now + timedelta(days=1),
            revenue_vnd=1_000_000,
            status=status,
        )

    def get_orders(self, **params):
        return self.client.get(reverse("orders:list"), params)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        response = self.get_orders()
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_late_and_unassigned_saved_views(self):
        now = timezone.now()
        late = self.make_order("ORD-LATE", delivery_at=now - timedelta(minutes=1))
        self.make_order("ORD-FUTURE")
        self.make_order("ORD-DRAFT", status=Order.Status.DRAFT, delivery_at=now - timedelta(days=1))
        self.make_order(
            "ORD-CANCEL", status=Order.Status.CANCELLED, delivery_at=now - timedelta(days=1)
        )

        late_response = self.get_orders(view="late")
        self.assertContains(late_response, late.order_code)
        self.assertNotContains(late_response, "ORD-CANCEL")

        unassigned_response = self.get_orders(view="unassigned")
        self.assertContains(unassigned_response, "ORD-LATE")
        self.assertNotContains(unassigned_response, "ORD-DRAFT")

    def test_counts_cover_all_filtered_rows_and_pages_do_not_overlap(self):
        for index in range(25):
            self.make_order(f"ORD-{index:02}")

        first = self.get_orders(per="10", page="1")
        second = self.get_orders(per="10", page="2")
        self.assertContains(first, "25 đơn")
        self.assertContains(second, "25 đơn")
        first_codes = set(
            first.context["orders_page"].object_list.values_list("order_code", flat=True)
        )
        second_codes = set(
            second.context["orders_page"].object_list.values_list("order_code", flat=True)
        )
        self.assertEqual(len(first_codes), 10)
        self.assertEqual(len(second_codes), 10)
        self.assertFalse(first_codes & second_codes)

    def test_cancelled_order_is_dimmed_and_htmx_returns_fragment(self):
        cancelled = self.make_order("ORD-CANCEL", status=Order.Status.CANCELLED)
        response = self.get_orders(selected=str(cancelled.pk))
        self.assertContains(response, "ORD-CANCEL")
        self.assertContains(response, "opacity-50")
        self.assertContains(response, "Chuyến và lãi lỗ")
        # Nút lọc cũng tên "Chưa gán chuyến", nên khớp theo khối trong drawer.
        self.assertContains(response, ">Chưa gán chuyến</div>")
        self.assertNotContains(response, "Sẽ có ở bước lãi/lỗ")

        fragment = self.client.get(
            reverse("orders:list"), {"selected": cancelled.pk}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(fragment.status_code, 200)
        self.assertContains(fragment, 'id="orders-panel"')
        self.assertNotContains(fragment, "<html")

    def test_query_count_stays_constant_as_row_count_grows(self):
        self.make_order("ORD-ONE")
        with CaptureQueriesContext(connection) as one_row_queries:
            self.get_orders()

        for index in range(1, 16):
            self.make_order(f"ORD-MANY-{index:02}")
        with CaptureQueriesContext(connection) as many_row_queries:
            self.get_orders()

        self.assertEqual(len(one_row_queries), len(many_row_queries))
