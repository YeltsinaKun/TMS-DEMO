from datetime import date
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from documents.models import ImportBatch, ImportSheet, Shipment, ShipmentLine
from documents.services.shipment_statement import (
    ShipmentStatement,
    StatementRow,
    StatementTotals,
)
from documents.services.shipment_statement_export import (
    COLUMN_WIDTHS,
    _unique_sheet_title,
    build_statement_workbook,
    build_statement_workbook_for_sheets,
    export_date_for,
)
from documents.statement_views import _safe_sheet_filename


def make_statement(row_count=1):
    rows = tuple(
        StatementRow(
            truck_code="TRUCK-DEMO" if index == 0 else "",
            shipment_no=91000 + index,
            invoice_count=None if index == 0 else 2,
            crate_count=3 if index == 0 else None,
            pallet_count=None,
            co2_count=1 if index == 0 else None,
            customer_names="Demo A, Demo B, Demo C",
        )
        for index in range(row_count)
    )
    return ShipmentStatement(
        rows=rows,
        totals=StatementTotals(invoice_count=2, crate_count=3, pallet_count=None, co2_count=1),
    )


class ShipmentStatementWorkbookTests(TestCase):
    statement_date = date(2026, 5, 10)

    def test_export_date_moves_only_saturday_to_monday(self):
        cases = (
            (date(2026, 12, 12), date(2026, 12, 14)),
            (date(2026, 12, 13), date(2026, 12, 13)),
            (date(2026, 12, 14), date(2026, 12, 14)),
            (date(2026, 12, 11), date(2026, 12, 11)),
        )

        for selected_date, expected_export_date in cases:
            with self.subTest(selected_date=selected_date):
                self.assertEqual(export_date_for(selected_date), expected_export_date)

    def load_export(self, row_count=1):
        workbook_bytes = build_statement_workbook(make_statement(row_count), self.statement_date)
        return load_workbook(BytesIO(workbook_bytes), data_only=False)["BẢNG KÊ"]

    def test_workbook_layout_values_and_styles_match_statement_template(self):
        sheet = self.load_export()

        self.assertEqual(
            {column: sheet.column_dimensions[column].width for column in "ABCDEFGHI"}, COLUMN_WIDTHS
        )
        self.assertEqual(
            {str(cell_range) for cell_range in sheet.merged_cells.ranges},
            {"A1:A2", "B1:G2", "B3:D4", "E3:G3", "A7:C7"},
        )
        self.assertEqual(sheet["B1"].value, "BẢNG KÊ NGÀY")
        self.assertEqual(sheet["B3"].value, "HCM")
        self.assertEqual(sheet["E3"].value, "NGÀY: 10/05/2026")
        self.assertEqual(
            [sheet[f"{column}4"].value for column in "EFG"], ["1030HDC", "514", "0720F"]
        )
        self.assertEqual(
            [sheet[f"{column}5"].value for column in "ABCDEFGHI"],
            ["Truck", None, "SHIPMENT", "HOÁ ĐƠN", "KÉT NHỰA", "PALLET", "CO2", "KHÁCH HÀNG", None],
        )
        self.assertEqual(sheet["A6"].value, "TRUCK-DEMO")
        self.assertEqual(sheet["C6"].value, 91000)
        self.assertEqual(sheet["D6"].value, None)
        self.assertEqual(sheet["E6"].value, 3)
        self.assertEqual(sheet["F6"].value, None)
        self.assertEqual(sheet["G6"].value, 1)
        self.assertEqual(sheet["H6"].value, "Demo A, Demo B, Demo C")
        self.assertEqual(sheet["I6"].value, None)
        self.assertEqual(sheet["A7"].value, "TỔNG:")
        self.assertEqual(sheet["A7"].alignment.horizontal, "center")
        self.assertEqual(sheet["D7"].value, "=SUM(D6:D6)")
        self.assertEqual(sheet["E7"].value, "=SUM(E6:E6)")
        self.assertEqual(sheet["F7"].value, "=SUM(F6:F6)")
        self.assertEqual(sheet["G7"].value, "=SUM(G6:G6)")
        self.assertEqual(sheet["H7"].value, None)
        self.assertEqual(sheet["I7"].value, None)
        self.assertEqual(sheet["C6"].alignment.horizontal, "center")
        self.assertEqual(sheet["A6"].alignment.horizontal, "left")
        self.assertEqual(sheet["H6"].alignment.horizontal, "left")
        self.assertTrue(sheet["H6"].alignment.wrap_text)
        self.assertEqual(sheet["A6"].font.name, "Times New Roman")
        self.assertEqual(sheet["A6"].font.sz, 15)
        self.assertEqual(sheet["H6"].font.sz, 10)
        self.assertTrue(sheet["A6"].font.bold)
        self.assertEqual(sheet["H1"].border.left.style, None)
        self.assertEqual(sheet["I3"].border.right.style, None)
        self.assertEqual(sheet["A5"].border.left.style, "thin")
        self.assertEqual(sheet["H4"].border.right.style, "thin")
        self.assertEqual(sheet["I5"].border.right.style, "thin")
        self.assertEqual(sheet["H6"].border.bottom.style, "thin")
        self.assertEqual(sheet.page_setup.orientation, "landscape")
        self.assertEqual(sheet.page_setup.fitToWidth, 1)

    def test_totals_follow_the_last_data_row_for_multiple_statement_sizes(self):
        for row_count in (1, 19, 30):
            with self.subTest(row_count=row_count):
                sheet = self.load_export(row_count)
                last_data_row = row_count + 5
                total_row = row_count + 6
                self.assertIn(
                    f"A{total_row}:C{total_row}", {str(r) for r in sheet.merged_cells.ranges}
                )
                for column in "DEFG":
                    self.assertEqual(
                        sheet[f"{column}{total_row}"].value,
                        f"=SUM({column}6:{column}{last_data_row})",
                    )

    def test_empty_statement_is_rejected(self):
        empty_statement = make_statement(0)

        with self.assertRaises(ValueError):
            build_statement_workbook(empty_statement, self.statement_date)

    def test_blank_customer_names_export_as_an_empty_cell(self):
        statement = ShipmentStatement(
            rows=(
                StatementRow(
                    truck_code="TRUCK-FAKE",
                    shipment_no=123456,
                    invoice_count=1,
                    crate_count=None,
                    pallet_count=None,
                    co2_count=None,
                    customer_names="",
                ),
            ),
            totals=StatementTotals(
                invoice_count=1, crate_count=None, pallet_count=None, co2_count=None
            ),
        )

        sheet = load_workbook(BytesIO(build_statement_workbook(statement, self.statement_date)))[
            "BẢNG KÊ"
        ]

        self.assertFalse(sheet["H6"].value)

    def test_workbook_author_metadata_is_blank(self):
        workbook = load_workbook(
            BytesIO(build_statement_workbook(make_statement(), self.statement_date))
        )

        self.assertIsNone(workbook.properties.creator)
        self.assertIsNone(workbook.properties.lastModifiedBy)

    def test_multi_sheet_export_preserves_clean_unique_source_titles(self):
        workbook = load_workbook(
            BytesIO(
                build_statement_workbook_for_sheets(
                    [
                        ("Fake Sheet", make_statement()),
                        ("Second:Sheet/Name", make_statement()),
                        ("Second:Sheet/Name", make_statement()),
                    ],
                    self.statement_date,
                )
            )
        )

        self.assertEqual(
            workbook.sheetnames,
            ["Fake Sheet", "Second_Sheet_Name", "Second_Sheet_Name (2)"],
        )
        self.assertEqual(workbook["Fake Sheet"]["B1"].value, "BẢNG KÊ NGÀY")
        self.assertEqual(workbook["Second_Sheet_Name"]["E3"].value, "NGÀY: 10/05/2026")
        self.assertEqual(_unique_sheet_title("x" * 40, set()), "x" * 31)

    def test_user_text_that_looks_like_a_formula_remains_literal(self):
        statement = make_statement()
        formula_like_row = StatementRow(
            truck_code="=1+1",
            shipment_no=91000,
            invoice_count=None,
            crate_count=None,
            pallet_count=None,
            co2_count=None,
            customer_names='=HYPERLINK("https://example.invalid")',
        )
        statement = ShipmentStatement(rows=(formula_like_row,), totals=statement.totals)

        sheet = load_workbook(
            BytesIO(build_statement_workbook(statement, self.statement_date)), data_only=False
        )["BẢNG KÊ"]

        self.assertEqual(sheet["A6"].value, "=1+1")
        self.assertEqual(sheet["A6"].data_type, "s")
        self.assertEqual(sheet["H6"].data_type, "s")


class ShipmentStatementExportViewTests(TestCase):
    statement_date = date(2026, 5, 10)

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="statement-export-test-user")
        self.export_url = reverse("documents:shipment_statement_export")
        self.statement_url = reverse("documents:shipment_statement")
        self.client.force_login(self.user)

    def create_batch(self, *, active=True, statement_date=None):
        batch = ImportBatch.objects.create(
            statement_date=statement_date or self.statement_date,
            source_filename="fake-workbook.xlsx",
            file_sha256="c" * 64,
            imported_by=self.user,
            is_active=active,
            sheet_count=1,
            line_count=1,
            shipment_count=1,
        )
        ImportSheet.objects.create(
            batch=batch, name="Fake Sheet", position=0, line_count=1, shipment_count=1
        )
        return batch

    def add_shipment(
        self, batch, number, *, truck="TRUCK-DEMO", source_row=2, source_sheet="Fake Sheet"
    ):
        shipment = Shipment.objects.create(batch=batch, shipment_no=number)
        ShipmentLine.objects.create(
            shipment=shipment,
            source_sheet=source_sheet,
            source_row=source_row,
            truck_code=truck,
            delivery_no=92001 + number,
            customer_name="Demo Customer",
            material_code="1030HDC",
            pc=2,
        )
        return shipment

    def test_export_requires_login(self):
        self.client.logout()

        response = self.client.get(self.export_url)

        self.assertRedirects(response, f"/accounts/login/?next={self.export_url}")

    def test_sheet_filename_is_sanitized_and_limited(self):
        self.assertEqual(_safe_sheet_filename("Sheet1"), "Sheet1")
        self.assertEqual(_safe_sheet_filename('bad":/name'), "bad___name")
        self.assertEqual(_safe_sheet_filename("   "), "Sheet")
        self.assertEqual(len(_safe_sheet_filename("x" * 100)), 60)

    def test_export_returns_xlsx_for_selected_date_and_sort_order(self):
        batch = self.create_batch()
        self.add_shipment(batch, 92002)
        self.add_shipment(batch, 92001, source_row=3)

        response = self.client.get(
            self.export_url,
            {"date": self.statement_date.isoformat(), "sort": "desc"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="BANG_KE_10.05_fake-workbook.xlsx"',
        )
        workbook = load_workbook(BytesIO(response.content), data_only=False)
        self.assertEqual(workbook.sheetnames, ["Fake Sheet"])
        sheet = workbook["Fake Sheet"]
        self.assertEqual([sheet["C6"].value, sheet["C7"].value], [92002, 92001])

    def test_saturday_export_uses_monday_date_in_filename_and_workbook(self):
        saturday = date(2026, 12, 12)
        batch = self.create_batch(statement_date=saturday)
        self.add_shipment(batch, 92002)

        response = self.client.get(self.export_url, {"date": saturday.isoformat()})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="BANG_KE_14.12_fake-workbook.xlsx"',
        )
        workbook = load_workbook(BytesIO(response.content), data_only=False)
        self.assertEqual(workbook.sheetnames, ["Fake Sheet"])
        sheet = workbook["Fake Sheet"]
        self.assertEqual(sheet["E3"].value, "NGÀY: 14/12/2026")

    def test_default_export_contains_every_sheet_in_source_order_and_uses_monday(self):
        saturday = date(2026, 12, 12)
        batch = self.create_batch(statement_date=saturday)
        second_sheet = ImportSheet.objects.create(
            batch=batch, name="Second Sheet", position=1, line_count=2, shipment_count=2
        )
        sheet_numbers = {
            "Fake Sheet": (92001, 92002),
            second_sheet.name: (92003, 92004),
        }
        for source_sheet, numbers in sheet_numbers.items():
            self.add_shipment(batch, numbers[0], source_sheet=source_sheet)
            self.add_shipment(batch, numbers[1], source_sheet=source_sheet, source_row=3)

        response = self.client.get(
            self.export_url,
            {"date": saturday.isoformat(), "sort": "desc", "batch": batch.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="BANG_KE_14.12_fake-workbook.xlsx"',
        )
        workbook = load_workbook(BytesIO(response.content), data_only=False)
        self.assertEqual(workbook.sheetnames, ["Fake Sheet", "Second Sheet"])
        for sheet_name, numbers in sheet_numbers.items():
            sheet = workbook[sheet_name]
            self.assertEqual(sheet["E3"].value, "NGÀY: 14/12/2026")
            self.assertEqual([sheet["C6"].value, sheet["C7"].value], list(reversed(numbers)))

    def test_explicit_sheet_parameter_keeps_single_sheet_export(self):
        batch = self.create_batch()
        self.add_shipment(batch, 92001)

        response = self.client.get(
            self.export_url,
            {"date": batch.statement_date.isoformat(), "batch": batch.pk, "sheet": 0},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="BANG_KE_10.05_Fake Sheet.xlsx"',
        )
        workbook = load_workbook(BytesIO(response.content), data_only=False)
        self.assertEqual(workbook.sheetnames, ["BẢNG KÊ"])

    def test_saturday_reminder_tracks_selected_date_and_htmx_updates(self):
        saturday = date(2026, 12, 12)
        batch = self.create_batch(statement_date=saturday)
        self.add_shipment(batch, 92002)
        expected_reminder = (
            "12/12/2026 is a Saturday. The Excel file will be dated Monday 14/12/2026."
        )

        full_page = self.client.get(self.statement_url, {"date": saturday.isoformat()})
        self.assertContains(full_page, expected_reminder)
        self.assertContains(full_page, 'value="2026-12-12"')
        self.assertContains(
            full_page,
            f"{self.export_url}?date=2026-12-12&amp;sort=asc",
        )
        html = full_page.content.decode()
        self.assertLess(
            html.index('id="statement-export-reminder"'), html.index('id="statement-results"')
        )
        self.assertLess(html.index('id="statement-export"'), html.index('id="statement-results"'))

        htmx_page = self.client.get(
            self.statement_url,
            {"date": saturday.isoformat()},
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(htmx_page, 'id="statement-export" hx-swap-oob="true"')
        self.assertContains(htmx_page, 'id="statement-export-reminder"')
        self.assertNotContains(htmx_page, 'id="statement-export-reminder" hx-swap-oob="true"')
        self.assertContains(htmx_page, expected_reminder)

        sunday = date(2026, 12, 13)
        sunday_batch = self.create_batch(statement_date=sunday)
        self.add_shipment(sunday_batch, 92003)
        sunday_page = self.client.get(self.statement_url, {"date": sunday.isoformat()})
        self.assertNotContains(sunday_page, "is a Saturday")

    def test_invalid_date_returns_400_and_missing_or_empty_batch_returns_404(self):
        invalid = self.client.get(self.export_url, {"date": "not-a-date"})
        missing = self.client.get(self.export_url, {"date": self.statement_date.isoformat()})
        empty_batch = self.create_batch()
        empty = self.client.get(
            self.export_url,
            {"date": empty_batch.statement_date.isoformat()},
        )

        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(empty.status_code, 404)

    def test_export_ignores_inactive_batches(self):
        inactive_batch = self.create_batch(active=False)
        self.add_shipment(inactive_batch, 92001)

        response = self.client.get(self.export_url, {"date": self.statement_date.isoformat()})

        self.assertEqual(response.status_code, 404)

    def test_export_rejects_malformed_or_foreign_batch_ids(self):
        foreign_user = get_user_model().objects.create_user(username="foreign-export-user")
        foreign_batch = ImportBatch.objects.create(
            statement_date=self.statement_date,
            source_filename="foreign.xlsx",
            file_sha256="f" * 64,
            imported_by=foreign_user,
            sheet_count=1,
            line_count=1,
            shipment_count=1,
        )
        ImportSheet.objects.create(
            batch=foreign_batch, name="Fake Sheet", position=0, line_count=1, shipment_count=1
        )
        foreign_shipment = Shipment.objects.create(batch=foreign_batch, shipment_no=92003)
        ShipmentLine.objects.create(
            shipment=foreign_shipment,
            source_sheet="Fake Sheet",
            source_row=2,
            truck_code="OTHER-TRUCK",
            delivery_no=92004,
            customer_name="Other User",
            material_code="1030HDC",
            pc=1,
        )

        for batch_id in ("abc", str(foreign_batch.pk)):
            with self.subTest(batch_id=batch_id):
                response = self.client.get(
                    self.export_url,
                    {"date": self.statement_date.isoformat(), "batch": batch_id},
                )

                self.assertEqual(response.status_code, 404)

    def test_export_link_state_and_oob_update_follow_statement_filters(self):
        batch = self.create_batch()
        self.add_shipment(batch, 92001)

        full_page = self.client.get(
            self.statement_url,
            {"date": batch.statement_date.isoformat(), "sort": "desc"},
        )
        self.assertContains(full_page, 'id="statement-export"')
        self.assertContains(
            full_page,
            f"{self.export_url}?date={batch.statement_date:%Y-%m-%d}&amp;sort=desc",
        )
        self.assertContains(
            full_page,
            f"{self.export_url}?date={batch.statement_date:%Y-%m-%d}&amp;sort=desc&amp;batch={batch.pk}&amp;sheet=0",
        )
        self.assertContains(full_page, "Xuất tất cả sheet")
        self.assertContains(full_page, "Xuất sheet này")
        self.assertNotContains(full_page, "hx-swap-oob")

        htmx_response = self.client.get(
            self.statement_url,
            {"date": batch.statement_date.isoformat(), "sort": "desc"},
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(htmx_response, 'id="statement-export" hx-swap-oob="true"')
        self.assertContains(
            htmx_response,
            f"{self.export_url}?date={batch.statement_date:%Y-%m-%d}&amp;sort=desc",
        )

        no_data = self.client.get(self.statement_url, {"date": "2026-05-11"})
        self.assertContains(no_data, 'aria-disabled="true"')
        self.assertNotContains(no_data, f'href="{self.export_url}')

        invalid_htmx = self.client.get(
            self.statement_url,
            {"date": "not-a-date"},
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(
            invalid_htmx,
            'id="statement-export" hx-swap-oob="true"',
            status_code=400,
        )
        self.assertContains(invalid_htmx, 'aria-disabled="true"', status_code=400)
