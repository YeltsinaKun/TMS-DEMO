from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from documents.models import ImportBatch, Shipment, ShipmentLine
from documents.services.shipment_statement import build_shipment_statement


class ShipmentStatementTestData:
    statement_date = date(2026, 5, 10)

    def create_batch(self, *, statement_date=None, is_active=True):
        return ImportBatch.objects.create(
            statement_date=statement_date or self.statement_date,
            source_filename="fake-workbook.xlsx",
            file_sha256="b" * 64,
            imported_by=self.user,
            is_active=is_active,
            sheet_count=1,
            line_count=1,
            shipment_count=1,
        )

    def create_shipment(self, shipment_no, *, batch=None):
        return Shipment.objects.create(
            batch=batch or self.batch,
            shipment_no=shipment_no,
        )

    def add_line(
        self,
        shipment,
        *,
        truck="TRUCK-A",
        delivery=91001,
        material="1030HDC",
        pc=1,
        customer="Customer A",
        source_row=2,
    ):
        return ShipmentLine.objects.create(
            shipment=shipment,
            source_sheet="Fake Sheet",
            source_row=source_row,
            truck_code=truck,
            delivery_no=delivery,
            customer_name=customer,
            material_code=material,
            pc=pc,
        )


class ShipmentStatementLogicTests(ShipmentStatementTestData, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="statement-test-user")
        self.batch = self.create_batch()

    def statement_for(self, shipment_numbers=None, *, sort_order="asc"):
        lines = ShipmentLine.objects.filter(shipment__batch=self.batch).select_related("shipment")
        if shipment_numbers is not None:
            lines = lines.filter(shipment__shipment_no__in=shipment_numbers)
        return build_shipment_statement(
            lines.order_by("shipment__shipment_no", "pk"), sort_order=sort_order
        )

    def test_invoice_count_excludes_delivery_with_only_material_514(self):
        shipment = self.create_shipment(800001)
        self.add_line(shipment, delivery=91001, material="1030HDC")
        self.add_line(shipment, delivery=91002, material="514", pc=3, source_row=3)
        self.add_line(shipment, delivery=91001, material="0720F", source_row=4)

        row = self.statement_for().rows[0]

        self.assertEqual(row.invoice_count, 1)

    def test_pallet_only_shipment_has_blank_invoice_and_pallet_count(self):
        shipment = self.create_shipment(800002)
        self.add_line(shipment, material="514", pc=4)

        row = self.statement_for().rows[0]

        self.assertIsNone(row.invoice_count)
        self.assertEqual(row.pallet_count, 4)

    def test_zero_crates_pallets_and_co2_are_blank(self):
        shipment = self.create_shipment(800003)
        self.add_line(shipment, material="OTHER", pc=0)

        row = self.statement_for().rows[0]

        self.assertIsNone(row.crate_count)
        self.assertIsNone(row.pallet_count)
        self.assertIsNone(row.co2_count)

    def test_customer_names_are_unique_ordered_and_exclude_material_514(self):
        shipment = self.create_shipment(800004)
        self.add_line(shipment, delivery=91001, customer="Customer A")
        self.add_line(
            shipment,
            delivery=91002,
            material="0720F",
            customer="Customer A",
            source_row=3,
        )
        self.add_line(
            shipment,
            delivery=91003,
            material="514",
            customer="Customer Hidden",
            source_row=4,
        )
        self.add_line(
            shipment,
            delivery=91004,
            material="OTHER",
            customer="Customer B",
            source_row=5,
        )

        row = self.statement_for().rows[0]

        self.assertEqual(row.customer_names, "Customer A, Customer B")

    def test_adjacent_shipments_with_same_truck_show_truck_only_once(self):
        first = self.create_shipment(800005)
        second = self.create_shipment(800006)
        self.add_line(first, truck="TRUCK-A")
        self.add_line(second, truck="TRUCK-A", source_row=3)

        rows = self.statement_for().rows

        self.assertEqual([row.truck_code for row in rows], ["TRUCK-A", ""])

    def test_totals_sum_invoice_and_material_counts(self):
        first = self.create_shipment(800007)
        second = self.create_shipment(800008)
        self.add_line(first, delivery=91001, material="1030HDC", pc=3)
        self.add_line(first, delivery=91002, material="514", pc=2, source_row=3)
        self.add_line(first, delivery=91003, material="0720F", pc=4, source_row=4)
        self.add_line(second, delivery=91004, material="1030HDC", pc=1)
        self.add_line(second, delivery=91005, material="OTHER", pc=0, source_row=3)

        totals = self.statement_for().totals

        self.assertEqual(totals.invoice_count, 4)
        self.assertEqual(totals.crate_count, 4)
        self.assertEqual(totals.pallet_count, 2)
        self.assertEqual(totals.co2_count, 4)

    def test_shipment_numbers_sort_in_ascending_or_descending_order(self):
        first = self.create_shipment(800010)
        second = self.create_shipment(800009)
        self.add_line(first)
        self.add_line(second, source_row=3)
        lines = list(
            ShipmentLine.objects.filter(shipment__batch=self.batch)
            .select_related("shipment")
            .order_by("pk")
        )

        ascending = build_shipment_statement(lines, sort_order="asc")
        descending = build_shipment_statement(lines, sort_order="desc")

        self.assertEqual([row.shipment_no for row in ascending.rows], [800009, 800010])
        self.assertEqual([row.shipment_no for row in descending.rows], [800010, 800009])


class ShipmentStatementViewTests(ShipmentStatementTestData, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="statement-view-user")
        self.client.force_login(self.user)
        self.url = reverse("documents:shipment_statement")

    def test_inactive_batch_is_not_included_for_selected_date(self):
        old_batch = self.create_batch(is_active=False)
        active_batch = self.create_batch()
        old_shipment = self.create_shipment(820001, batch=old_batch)
        active_shipment = self.create_shipment(820002, batch=active_batch)
        self.add_line(old_shipment, customer="Customer Old")
        self.add_line(active_shipment, customer="Customer A")

        response = self.client.get(
            self.url,
            {"date": self.statement_date.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "820002")
        self.assertNotContains(response, "820001")
        self.assertNotContains(response, "Customer Old")

    def test_selected_date_and_sort_use_htmx_fragment(self):
        batch = self.create_batch()
        later = self.create_shipment(820010, batch=batch)
        earlier = self.create_shipment(820009, batch=batch)
        self.add_line(later)
        self.add_line(earlier, source_row=3)

        response = self.client.get(
            self.url,
            {"date": self.statement_date.isoformat(), "sort": "desc"},
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "documents/partials/statement_table.html")
        self.assertEqual(
            [row.shipment_no for row in response.context["statement"].rows],
            [820010, 820009],
        )

    def test_date_without_active_batch_shows_no_data_message(self):
        response = self.client.get(
            self.url,
            {"date": self.statement_date.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No data for this date")
        self.assertNotContains(response, "Shipment statement table")

    def test_zero_counts_render_blank_and_customer_text_is_escaped(self):
        batch = self.create_batch()
        shipment = self.create_shipment(820003, batch=batch)
        self.add_line(shipment, material="OTHER", pc=0, customer="Customer <script>")

        response = self.client.get(
            self.url,
            {"date": self.statement_date.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Customer &lt;script&gt;")
        self.assertNotContains(response, "Customer <script>")
        self.assertNotContains(response, ">0</td>")

    def test_statement_page_requires_login(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertRedirects(response, f"/accounts/login/?next={self.url}")
