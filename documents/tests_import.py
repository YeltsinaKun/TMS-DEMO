from io import BytesIO

from django.test import SimpleTestCase
from openpyxl import Workbook

from documents.models import Shipment, ShipmentLine
from documents.services.shipment_import import parse_shipment_workbook
from documents.services.shipment_statement import build_shipment_statement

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
    def test_new_order_headers_map_to_canonical_columns_and_ignore_extras(self):
        headers = [
            "Truck",
            "Shipment",
            "Order No",
            "Delivery No.",
            "Ship-to",
            "Customer Name",
            "Material",
            "District",
            "Material Desc",
            "QTY..",
            "PALET.",
            "Kg/Tan",
        ]
        row = [
            "TRUCK-FAKE",
            123456,
            "ORDER-FAKE",
            654321,
            "SHIP-FAKE",
            "Fake Customer",
            514,
            "Fake District",
            "Fake material",
            3,
            99,
            12,
        ]

        sheet = parse_shipment_workbook(make_workbook([("New format", [headers, row])])).sheets[0]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.valid_rows, 1)
        self.assertFalse(
            any("Recommended column is missing" in warning.message for warning in sheet.warnings)
        )
        line = sheet.import_lines[0]
        self.assertEqual(line.pc, 3)
        self.assertEqual(line.customer_name, "Fake Customer")
        self.assertEqual(line.order_no, "ORDER-FAKE")
        self.assertEqual(line.ship_to, "SHIP-FAKE")

    def test_new_order_headers_without_district_keep_missing_column_warning(self):
        headers = [
            "Truck",
            "Shipment",
            "Order No",
            "Delivery No.",
            "Ship-to",
            "Customer Name",
            "Material",
            "Material Desc",
            "QTY..",
        ]
        row = [
            "TRUCK-FAKE",
            123456,
            "ORDER-FAKE",
            654321,
            "SHIP-FAKE",
            "Fake Customer",
            514,
            "Fake material",
            3,
        ]

        sheet = parse_shipment_workbook(make_workbook([("No district", [headers, row])])).sheets[0]

        self.assertIn(
            "Recommended column is missing: District.",
            {warning.message for warning in sheet.warnings},
        )

    def test_legacy_headers_keep_existing_recommended_column_warnings(self):
        sheet = parse_shipment_workbook(
            make_workbook([("Legacy", [REQUIRED_HEADERS, shipment_row()])])
        ).sheets[0]

        self.assertEqual(
            [warning.message for warning in sheet.warnings],
            [
                "Recommended column is missing: Order_no.",
                "Recommended column is missing: Ship_to.",
                "Recommended column is missing: District.",
                "Recommended column is missing: Description.",
            ],
        )

    def test_order_number_header_separators_normalize_to_the_same_column(self):
        for header in ("Order No", "Order_no", "order-no"):
            with self.subTest(header=header):
                headers = [*REQUIRED_HEADERS, header]
                row = [*shipment_row(), "ORDER-FAKE"]
                sheet = parse_shipment_workbook(
                    make_workbook([("Order number", [headers, row])])
                ).sheets[0]

                self.assertEqual(sheet.import_lines[0].order_no, "ORDER-FAKE")

    def test_new_format_total_row_is_skipped_without_row_errors(self):
        headers = ["Truck", "Shipment", "Delivery No.", "Material", "QTY..", "Customer Name"]
        rows = [
            headers,
            ["TRUCK-FAKE", "5324956 Total", 456, None, None, None],
        ]

        sheet = parse_shipment_workbook(make_workbook([("Totals", rows)])).sheets[0]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.total_rows_removed, 1)
        self.assertEqual(sheet.valid_rows, 0)
        self.assertEqual(sheet.errors, [])

    def test_old_and_new_formats_parse_validly_across_multiple_sheets(self):
        old_headers = [
            "Truck",
            "Shipment",
            "Delivery",
            "Material",
            " PC.",
            "Name ship",
            "Order_no",
            "Ship_to",
            "District",
            "Description",
        ]
        new_headers = [
            "Truck",
            "Shipment",
            "Delivery No.",
            "Material",
            "QTY..",
            "Customer Name",
            "Order No",
            "Ship-to",
            "District",
            "Material Desc",
        ]
        old_rows = [
            old_headers,
            [
                "TRUCK-FAKE",
                123456,
                654321,
                "514",
                3,
                "Fake Old Customer",
                "ORDER-OLD",
                "SHIP-OLD",
                "FAKE-DISTRICT",
                "Old description",
            ],
            ["TRUCK-FAKE", "123456 Total", 0, None, None, None, None, None, None, None],
        ]
        new_rows = [
            new_headers,
            [
                "TRUCK-FAKE",
                123457,
                654322,
                "514",
                4,
                "Fake New Customer",
                "ORDER-NEW",
                "SHIP-NEW",
                "FAKE-DISTRICT",
                "New description",
            ],
            ["TRUCK-FAKE", "123457 Total", 0, None, None, None, None, None, None, None],
        ]

        result = parse_shipment_workbook(
            make_workbook([("Old format", old_rows), ("New format", new_rows)])
        )

        self.assertTrue(result.is_valid)
        self.assertEqual([sheet.valid_rows for sheet in result.sheets], [1, 1])
        self.assertEqual([sheet.total_rows_removed for sheet in result.sheets], [1, 1])
        self.assertEqual(
            [line.customer_name for sheet in result.sheets for line in sheet.import_lines],
            ["Fake Old Customer", "Fake New Customer"],
        )

    def test_alias_columns_with_same_meaning_are_reported_as_duplicates(self):
        headers = [
            "Truck",
            "Shipment",
            "Delivery",
            "Delivery No.",
            "Material",
            "PC",
            "Name ship",
        ]

        sheet = parse_shipment_workbook(
            make_workbook(
                [("Duplicate aliases", [headers, ["TRUCK-FAKE", 123, 10, 10, 514, 1, "Fake"]])]
            )
        ).sheets[0]

        self.assertFalse(sheet.is_valid)
        self.assertEqual(sheet.duplicate_required_columns, ("Delivery",))
        self.assertIn(
            "Duplicate required column: Delivery.", {item.message for item in sheet.errors}
        )

    def test_duplicate_optional_aliases_are_rejected(self):
        headers = [*REQUIRED_HEADERS, "Order No", "Order_no"]
        row = [*shipment_row(), "ORDER-ONE", "ORDER-TWO"]

        sheet = parse_shipment_workbook(
            make_workbook([("Duplicate order aliases", [headers, row])])
        ).sheets[0]

        self.assertFalse(sheet.is_valid)
        self.assertIn(
            "Duplicate recommended column: Order_no.", {item.message for item in sheet.errors}
        )

    def test_missing_pc_and_qty_reports_canonical_required_column_name(self):
        headers = ["Truck", "Shipment", "Delivery No.", "Material", "Customer Name"]

        sheet = parse_shipment_workbook(
            make_workbook([("Missing quantity", [headers, ["TRUCK-FAKE", 123, 456, 514, "Fake"]])])
        ).sheets[0]

        self.assertFalse(sheet.is_valid)
        self.assertEqual(sheet.missing_required_columns, ("PC",))
        self.assertIn("Missing required column: PC.", {item.message for item in sheet.errors})

    def test_pallet_count_comes_from_pc_and_material_not_palet_column(self):
        headers = [
            "Truck",
            "Shipment",
            "Delivery No.",
            "Material",
            "QTY..",
            "Customer Name",
            "PALET.",
        ]
        row = ["TRUCK-FAKE", 123456, 654321, 514, 3, "Fake Customer", 99]
        parsed_line = (
            parse_shipment_workbook(make_workbook([("Pallets", [headers, row])]))
            .sheets[0]
            .import_lines[0]
        )
        shipment = Shipment(shipment_no=parsed_line.shipment_no)
        line = ShipmentLine(
            shipment=shipment,
            source_sheet=parsed_line.source_sheet,
            source_row=parsed_line.source_row,
            truck_code=parsed_line.truck_code,
            delivery_no=parsed_line.delivery_no,
            customer_name=parsed_line.customer_name,
            material_code=parsed_line.material_code,
            pc=parsed_line.pc,
        )

        statement = build_shipment_statement([line])

        self.assertEqual(statement.rows[0].pallet_count, 3)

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
        self.assertEqual(sheet.missing_required_columns, ("PC",))
        self.assertEqual(len(sheet.errors), 1)
        self.assertEqual(sheet.errors[0].row_number, None)

    def test_missing_truck_reports_canonical_required_column_name(self):
        headers = ["Shipment", "Delivery", "Material", "PC"]
        row = [123456, 654321, "514", 3]

        sheet = parse_shipment_workbook(make_workbook([("Missing truck", [headers, row])])).sheets[
            0
        ]

        self.assertFalse(sheet.is_valid)
        self.assertEqual(sheet.missing_required_columns, ("Truck",))
        self.assertIn("Missing required column: Truck.", {error.message for error in sheet.errors})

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
                "PC must be a non-negative whole number.",
            },
        )
        self.assertTrue(all(issue.row_number == 2 for issue in sheet.errors))

    def test_unrecognized_material_codes_do_not_warn_but_multiple_trucks_still_warn(self):
        rows = [
            REQUIRED_HEADERS,
            shipment_row(truck="TRUCK-1", shipment=44, material="1130"),
            shipment_row(truck="TRUCK-2", shipment=44, material="1130"),
            shipment_row(truck="TRUCK-2", shipment=45, material="3613"),
            shipment_row(truck="TRUCK-1", shipment=46, material="1748"),
            shipment_row(truck="TRUCK-1", shipment=47, material="1139"),
        ]
        result = parse_shipment_workbook(make_workbook([("Warnings", rows)]))
        sheet = result.sheets[0]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.valid_rows, 5)
        self.assertFalse(any("Material code" in item.message for item in sheet.warnings))
        self.assertEqual(
            len([item for item in sheet.warnings if "multiple trucks" in item.message]), 1
        )
        self.assertEqual(
            {line.material_code for shipment in result.shipments for line in shipment.lines},
            {"1130", "3613", "1748", "1139"},
        )

    def test_pc_header_accepts_space_and_trailing_period_variants(self):
        for pc_header in (" PC", "pc."):
            with self.subTest(pc_header=pc_header):
                headers = ["Truck", "Shipment", "Delivery", "Material", pc_header, "Name ship"]
                sheet = parse_shipment_workbook(
                    make_workbook([("Headers", [headers, shipment_row()])])
                ).sheets[0]

                self.assertTrue(sheet.is_valid)
                self.assertEqual(sheet.valid_rows, 1)
                self.assertNotIn("PC", sheet.missing_required_columns)

    def test_duplicate_required_headers_invalidate_sheet(self):
        headers = ["Truck", "Shipment", "Delivery", "Material", "PC.", "pc", "Name ship"]
        sheet = parse_shipment_workbook(
            make_workbook([("Duplicate", [headers, shipment_row()])])
        ).sheets[0]

        self.assertFalse(sheet.is_valid)
        self.assertEqual(sheet.duplicate_required_columns, ("PC",))
        self.assertIn("Duplicate required column: PC.", {item.message for item in sheet.errors})

    def test_pc_must_be_non_negative_integer(self):
        rows = [
            REQUIRED_HEADERS,
            shipment_row(shipment=1),
            shipment_row(shipment=2),
            shipment_row(shipment=3),
        ]
        rows[1][4] = 1.5
        rows[2][4] = -3
        rows[3][4] = 0
        sheet = parse_shipment_workbook(make_workbook([("PC", rows)])).sheets[0]

        self.assertEqual(sheet.valid_rows, 1)
        self.assertEqual([issue.row_number for issue in sheet.errors], [2, 3])
        self.assertEqual(sheet.import_lines[0].pc, 0)

    def test_blank_name_ship_is_allowed_without_errors_or_warnings(self):
        headers = [
            "Truck",
            "Shipment",
            "Order No",
            "Delivery No.",
            "Ship-to",
            "Customer Name",
            "Material",
            "District",
            "Material Desc",
            "QTY..",
        ]
        row = [
            "TRUCK-FAKE",
            123456,
            "ORDER-FAKE",
            654321,
            "SHIP-FAKE",
            "",
            "514",
            "FAKE-DISTRICT",
            "Fake description",
            3,
        ]
        sheet = parse_shipment_workbook(make_workbook([("Blank customer", [headers, row])])).sheets[
            0
        ]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.errors, [])
        self.assertEqual(sheet.warnings, [])
        self.assertEqual(sheet.valid_rows, 1)
        self.assertEqual(sheet.import_lines[0].customer_name, "")

    def test_customer_name_column_can_be_absent(self):
        headers = ["Truck", "Shipment", "Delivery", "Material", "PC", "District"]
        row = ["TRUCK-FAKE", 123456, 654321, "514", 3, "FAKE-DISTRICT"]

        sheet = parse_shipment_workbook(
            make_workbook([("No customer column", [headers, row])])
        ).sheets[0]

        self.assertTrue(sheet.is_valid)
        self.assertEqual(sheet.import_lines[0].customer_name, "")

    def test_truck_code_is_trimmed_before_underscore(self):
        row = shipment_row(truck="51D 05372 _NN 16PL")
        sheet = parse_shipment_workbook(make_workbook([("Truck", [REQUIRED_HEADERS, row])])).sheets[
            0
        ]

        self.assertEqual(sheet.import_lines[0].truck_code, "51D 05372")

    def test_shipments_across_sheets_are_grouped_with_source_locations(self):
        result = parse_shipment_workbook(
            make_workbook(
                [
                    ("First", [REQUIRED_HEADERS, shipment_row(shipment=44)]),
                    ("Second", [REQUIRED_HEADERS, shipment_row(shipment=44, delivery=72)]),
                ]
            )
        )

        self.assertEqual(len(result.shipments), 1)
        self.assertEqual(
            [(line.source_sheet, line.source_row) for line in result.shipments[0].lines],
            [("First", 2), ("Second", 2)],
        )
        self.assertFalse(any("multiple sheets" in item.message for item in result.warnings))

    def test_same_shipment_delivery_material_with_different_pc_is_not_duplicate(self):
        first = shipment_row(shipment=44, delivery=72, material="1748")
        second = shipment_row(shipment=44, delivery=72, material="1748")
        first[4] = 80
        second[4] = 10
        result = parse_shipment_workbook(
            make_workbook([("Book2", [REQUIRED_HEADERS, first, second])])
        )

        self.assertEqual(len(result.shipments[0].lines), 2)
        self.assertFalse(any("Identical row" in item.message for item in result.warnings))

    def test_identical_rows_are_warned_and_both_retained(self):
        row = shipment_row(shipment=44, delivery=72, material="1748")
        result = parse_shipment_workbook(
            make_workbook([("Duplicates", [REQUIRED_HEADERS, row, row.copy()])])
        )

        self.assertEqual(len(result.shipments[0].lines), 2)
        self.assertTrue(
            any("Duplicates row 2, Duplicates row 3" in item.message for item in result.warnings)
        )
