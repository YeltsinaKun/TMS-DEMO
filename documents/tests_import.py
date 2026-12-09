from io import BytesIO

from django.test import SimpleTestCase
from openpyxl import Workbook

from documents.services.shipment_import import parse_shipment_workbook

REQUIRED_HEADERS = ["Truck", "Shipment", "Delivery", "Material", "PC.", "Name ship"]


def make_workbook(sheets):
    workbook = Workbook()
    first_sheet = workbook.active
    workbook.remove(first_sheet)
    for sheet_name, rows in sheets:
        worksheet = workbook.create_sheet(sheet_name)
        for row in rows:
            worksheet.append(row)
    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream


def shipment_row(truck="TRUCK-1", shipment=5319303, delivery=71001, material=514):
    return [truck, shipment, delivery, material, 2, "An Phat"]


class ShipmentWorkbookParserTests(SimpleTestCase):
    def test_valid_sheet_counts_data_totals_and_unique_ids(self):
        rows = [
            REQUIRED_HEADERS,
            shipment_row(delivery=71001),
            shipment_row(delivery=71002),
            ["TRUCK-1", "5319303 Total", None, None, None, None],
            [None] * len(REQUIRED_HEADERS),
        ]

        result = parse_shipment_workbook(make_workbook([("Warehouse", rows)]))
        sheet = result.sheets[0]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.rows_read, 3)
        self.assertEqual(sheet.total_rows_removed, 1)
        self.assertEqual(sheet.valid_rows, 2)
        self.assertEqual(sheet.unique_shipments, 1)
        self.assertEqual(sheet.unique_deliveries, 2)
        self.assertEqual(len(sheet.preview_rows), 2)

    def test_headers_ignore_case_and_leading_or_trailing_spaces(self):
        rows = [
            [" truck ", "SHIPMENT", "delivery", "Material", " PC. ", "NAME SHIP"],
            shipment_row(),
        ]

        sheet = parse_shipment_workbook(make_workbook([("Headers", rows)])).sheets[0]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.valid_rows, 1)
        self.assertNotIn("PC.", sheet.missing_required_columns)

    def test_extra_and_blank_columns_do_not_affect_column_lookup(self):
        headers = ["", "Extra", "Name ship", "Truck", "Shipment", "PC.", "Delivery", "Material"]
        row = [None, "ignored", "An Phat", "TRUCK-2", 8765432, 3, 81001, "0720F"]

        sheet = parse_shipment_workbook(make_workbook([("Reordered", [headers, row])])).sheets[0]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.unique_shipments, 1)
        self.assertEqual(sheet.unique_deliveries, 1)
        self.assertEqual(sheet.preview_rows[0].values[0], "TRUCK-2")
        self.assertEqual(sheet.preview_rows[0].values[3], "0720F")

    def test_missing_required_columns_invalidates_sheet(self):
        headers = ["Truck", "Shipment", "Delivery", "Material"]
        sheet = parse_shipment_workbook(
            make_workbook([("Missing", [headers, ["TRUCK-1", 1, 2, 514]])])
        ).sheets[0]

        self.assertFalse(sheet.is_valid)
        self.assertEqual(sheet.missing_required_columns, ("PC.", "Name ship"))
        self.assertEqual(len(sheet.errors), 2)
        self.assertEqual(sheet.errors[0].row_number, None)

    def test_non_integer_shipment_reports_excel_row(self):
        sheet = parse_shipment_workbook(
            make_workbook([("Invalid", [REQUIRED_HEADERS, shipment_row(shipment="ABC")])])
        ).sheets[0]

        self.assertFalse(sheet.is_valid)
        self.assertEqual(sheet.errors[0].row_number, 2)
        self.assertIn("Shipment", sheet.errors[0].message)

    def test_material_numbers_and_text_are_normalized_to_strings(self):
        rows = [
            REQUIRED_HEADERS,
            shipment_row(shipment=1, material=514),
            shipment_row(shipment=2, material=" 0720F "),
        ]
        sheet = parse_shipment_workbook(make_workbook([("Materials", rows)])).sheets[0]

        self.assertEqual(sheet.preview_rows[0].values[3], "514")
        self.assertEqual(sheet.preview_rows[1].values[3], "0720F")
        self.assertFalse(any("Material code" in warning.message for warning in sheet.warnings))

    def test_multiple_sheets_are_returned_independently(self):
        result = parse_shipment_workbook(
            make_workbook(
                [
                    ("First", [REQUIRED_HEADERS, shipment_row(shipment=1)]),
                    ("Second", [REQUIRED_HEADERS, shipment_row(shipment="bad")]),
                ]
            )
        )

        self.assertEqual([sheet.sheet_name for sheet in result.sheets], ["First", "Second"])
        self.assertTrue(result.sheets[0].is_valid)
        self.assertFalse(result.sheets[1].is_valid)

    def test_invalid_pc_and_blank_delivery_are_row_errors(self):
        row = shipment_row(delivery=None)
        row[4] = "not-a-number"
        sheet = parse_shipment_workbook(
            make_workbook([("Invalid", [REQUIRED_HEADERS, row])])
        ).sheets[0]

        self.assertEqual(
            {issue.message for issue in sheet.errors},
            {
                "Delivery is required.",
                "PC. must be a number.",
            },
        )
        self.assertTrue(all(issue.row_number == 2 for issue in sheet.errors))

    def test_material_warnings_are_distinct_and_shipments_warn_across_trucks(self):
        rows = [
            REQUIRED_HEADERS,
            shipment_row(truck="TRUCK-1", shipment=44, material="Odd code"),
            shipment_row(truck="TRUCK-2", shipment=44, material="Odd code"),
        ]
        sheet = parse_shipment_workbook(make_workbook([("Warnings", rows)])).sheets[0]

        self.assertEqual(
            len([item for item in sheet.warnings if "Material code" in item.message]), 1
        )
        self.assertEqual(
            len([item for item in sheet.warnings if "multiple trucks" in item.message]), 1
        )
        row_warnings = [
            item
            for item in sheet.warnings
            if "Material code" in item.message or "multiple trucks" in item.message
        ]
        self.assertTrue(all(item.row_number is not None for item in row_warnings))
