from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from documents.models import ImportBatch, PendingImport
from documents.services.shipment_import import (
    ShipmentImportResult,
    parse_shipment_workbook,
)
from documents.services.shipment_import_snapshot import (
    SNAPSHOT_VERSION,
    result_to_snapshot,
    snapshot_to_display_result,
)
from documents.services.shipment_store import store_shipment_import


def make_workbook_bytes(*, invalid_rows=0):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Snapshot demo"
    sheet.append(["Truck", "Shipment", "Delivery", "Material", "PC.", "Name ship"])
    for index in range(invalid_rows):
        sheet.append(["TRUCK-DEMO", "bad-shipment", index + 100, "1030HDC", 1, "Fake"])
    if not invalid_rows:
        sheet.append(["TRUCK-DEMO", 88001, 99001, "1030HDC", 1, "Fake Customer"])
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


class ShipmentImportSnapshotViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="snapshot-test-user")
        self.client.force_login(self.user)
        self.url = reverse("documents:shipment_import")
        self.file_data = make_workbook_bytes()
        self.parsed_result = parse_shipment_workbook(BytesIO(self.file_data))
        self.snapshot = result_to_snapshot(self.parsed_result)

    def create_pending(self, *, snapshot=None, version=SNAPSHOT_VERSION, file_data=None):
        return PendingImport.objects.create(
            user=self.user,
            source_filename="snapshot-demo.xlsx",
            file_sha256="b" * 64,
            file_data=self.file_data if file_data is None else file_data,
            statement_date=date(2026, 5, 10),
            result_snapshot=snapshot,
            snapshot_version=version,
        )

    def test_get_uses_current_snapshot_without_loading_blob_or_parsing(self):
        self.create_pending(snapshot=self.snapshot)

        with patch("documents.views.parse_shipment_workbook") as parse_mock:
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        parse_mock.assert_not_called()
        self.assertContains(response, "snapshot-demo.xlsx")
        self.assertContains(response, "Valid rows")
        self.assertContains(response, "Fake Customer")
        self.assertContains(response, 'data-import-valid="true"')
        self.assertNotContains(response, 'name="action" value="save" disabled')
        pending = response.context["pending_import"]
        self.assertIn("file_data", pending.get_deferred_fields())

    def test_empty_snapshot_is_lazily_backfilled_once(self):
        pending = self.create_pending(snapshot=None, version=0)

        with patch(
            "documents.views.parse_shipment_workbook", wraps=parse_shipment_workbook
        ) as parser:
            first = self.client.get(self.url)
            self.assertEqual(first.status_code, 200)
            parser.assert_called_once()
            second = self.client.get(self.url)
            self.assertEqual(second.status_code, 200)
            parser.assert_called_once()

        pending.refresh_from_db()
        self.assertEqual(pending.snapshot_version, SNAPSHOT_VERSION)
        self.assertEqual(pending.result_snapshot, self.snapshot)

    def test_old_snapshot_version_is_reparsed_and_replaced(self):
        old_snapshot = result_to_snapshot(self.parsed_result)
        old_snapshot["sheets"][0]["warnings"] = [
            {"row_number": 2, "message": "Material code '1130' is outside the expected list."}
        ]
        old_snapshot["sheets"][0]["warning_total"] = 1
        pending = self.create_pending(snapshot=old_snapshot, version=SNAPSHOT_VERSION - 1)

        with patch(
            "documents.views.parse_shipment_workbook", wraps=parse_shipment_workbook
        ) as parser:
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        parser.assert_called_once()
        pending.refresh_from_db()
        self.assertEqual(pending.snapshot_version, SNAPSHOT_VERSION)
        self.assertEqual(pending.result_snapshot, self.snapshot)
        self.assertNotContains(response, "Material code '1130'")

    def test_snapshot_display_fields_match_direct_parse(self):
        displayed = snapshot_to_display_result(self.snapshot)
        direct_sheet = self.parsed_result.sheets[0]
        snapshot_sheet = displayed.sheets[0]

        for field in (
            "sheet_name",
            "found_columns",
            "missing_recommended_columns",
            "rows_read",
            "total_rows_removed",
            "valid_rows",
            "unique_shipments",
            "unique_deliveries",
            "preview_columns",
            "is_valid",
        ):
            self.assertEqual(getattr(snapshot_sheet, field), getattr(direct_sheet, field))
        self.assertEqual(
            snapshot_sheet.preview_rows[0].row_number, direct_sheet.preview_rows[0].row_number
        )
        self.assertEqual(snapshot_sheet.preview_rows[0].values, direct_sheet.preview_rows[0].values)
        self.assertEqual(
            [(message.row_number, message.message) for message in snapshot_sheet.warnings],
            [(message.row_number, message.message) for message in direct_sheet.warnings],
        )
        self.assertEqual(
            [(message.row_number, message.message) for message in snapshot_sheet.errors],
            [(message.row_number, message.message) for message in direct_sheet.errors],
        )

    def test_snapshot_caps_messages_but_preserves_real_totals_in_template(self):
        errors = [
            SimpleNamespace(row_number=index + 1, message=f"error {index}") for index in range(1005)
        ]
        warnings = [
            SimpleNamespace(row_number=index + 1, message=f"warning {index}")
            for index in range(1002)
        ]
        sheet = SimpleNamespace(
            sheet_name="Many issues",
            found_columns=("Shipment",),
            missing_recommended_columns=("District",),
            rows_read=1005,
            total_rows_removed=0,
            valid_rows=0,
            unique_shipments=0,
            unique_deliveries=0,
            preview_columns=("Shipment",),
            preview_rows=(),
            errors=errors,
            warnings=warnings,
            is_valid=False,
        )
        snapshot = result_to_snapshot(SimpleNamespace(sheets=[sheet]))
        stored_sheet = snapshot["sheets"][0]

        self.assertEqual(len(stored_sheet["errors"]), 20)
        self.assertEqual(len(stored_sheet["warnings"]), 20)
        self.assertEqual(stored_sheet["error_total"], 1005)
        self.assertEqual(stored_sheet["warning_total"], 1002)
        self.assertLessEqual(max(len(item["message"]) for item in stored_sheet["errors"]), 200)

        html = render_to_string(
            "documents/partials/import_result.html",
            {"result": snapshot_to_display_result(snapshot)},
        )
        self.assertIn("Errors (1005)", html)
        self.assertIn("and 985 more", html)
        self.assertIn("Warnings (1002)", html)
        self.assertIn("and 982 more", html)

    def test_import_reparses_real_file_and_passes_parser_result_to_store(self):
        self.create_pending(snapshot=self.snapshot)

        with (
            patch(
                "documents.views.parse_shipment_workbook", wraps=parse_shipment_workbook
            ) as parser,
            patch("documents.views.store_shipment_import", wraps=store_shipment_import) as store,
        ):
            response = self.client.post(
                self.url,
                {
                    "action": "save",
                    "draft_sha256": "b" * 64,
                    "statement_date": "2026-05-10",
                },
                HTTP_HX_REQUEST="true",
            )

        self.assertEqual(response.status_code, 200)
        parser.assert_called_once()
        store.assert_called_once()
        self.assertIsInstance(store.call_args.kwargs["result"], ShipmentImportResult)
        self.assertNotIsInstance(
            store.call_args.kwargs["result"], type(snapshot_to_display_result(self.snapshot))
        )
        self.assertEqual(ImportBatch.objects.count(), 1)
        self.assertFalse(PendingImport.objects.exists())

    def test_expired_drafts_are_rejected_and_deleted_for_every_action(self):
        for action in ("save", "confirm", "discard"):
            with self.subTest(action=action):
                pending = self.create_pending(snapshot=self.snapshot)
                PendingImport.objects.filter(pk=pending.pk).update(
                    uploaded_at=timezone.now() - timezone.timedelta(days=8)
                )
                data = {"action": action, "draft_sha256": pending.file_sha256}
                if action != "discard":
                    data["statement_date"] = "2026-05-10"

                response = self.client.post(self.url, data, HTTP_HX_REQUEST="true")

                self.assertEqual(response.status_code, 400)
                self.assertContains(response, "draft is no longer available", status_code=400)
                self.assertFalse(PendingImport.objects.exists())
                self.assertFalse(ImportBatch.objects.exists())
