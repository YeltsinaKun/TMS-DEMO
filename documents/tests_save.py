import hashlib
import re
from datetime import date, datetime
from io import BytesIO
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from documents.models import ImportBatch, PendingImport, Shipment, ShipmentLine
from documents.services.shipment_import import parse_shipment_workbook
from documents.services.shipment_store import store_shipment_import

SHIPMENT_HEADERS = ["Truck", "Shipment", "Delivery", "Material", "PC.", "Name ship"]


def workbook_bytes(rows):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Test Sheet"
    for row in rows:
        worksheet.append(row)
    workbook.properties.created = datetime(2026, 1, 1, 0, 0, 0)
    workbook.properties.modified = datetime(2026, 1, 1, 0, 0, 0)
    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    deterministic = BytesIO()
    with ZipFile(stream, "r") as src, ZipFile(deterministic, "w", ZIP_DEFLATED) as dst:
        for info in src.infolist():
            fixed = ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
            fixed.compress_type = ZIP_DEFLATED
            data = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                data = re.sub(
                    rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
                    b"2026-01-01T00:00:00Z",
                    data,
                )
            dst.writestr(fixed, data)
    return deterministic.getvalue()


def shipment_row(shipment=70001, delivery=71001, material="1030HDC", pc=2, customer="Customer A"):
    return ["TRUCK-TEST", shipment, delivery, material, pc, customer]


class ShipmentImportModelConstraintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="model-test-user")

    def create_batch(
        self,
        *,
        statement_date=date(2026, 1, 15),
        is_active=True,
        source_filename="sample.xlsx",
        imported_by=None,
    ):
        return ImportBatch.objects.create(
            statement_date=statement_date,
            source_filename=source_filename,
            file_sha256="a" * 64,
            imported_by=imported_by or self.user,
            is_active=is_active,
            sheet_count=1,
            line_count=1,
            shipment_count=1,
        )

    def create_shipment_line(self, shipment, *, source_row=2):
        return ShipmentLine.objects.create(
            shipment=shipment,
            source_sheet="Warehouse A",
            source_row=source_row,
            truck_code="TRUCK-TEST",
            delivery_no=70001,
            customer_name="Customer A",
            material_code="1030HDC",
            pc=1,
        )

    def test_active_batches_are_unique_per_date_and_filename(self):
        self.create_batch()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create_batch()

        self.create_batch(source_filename="other.xlsx")
        self.create_batch(is_active=False)

        other_user = get_user_model().objects.create_user(username="other-model-test-user")
        self.create_batch(imported_by=other_user)

    def test_same_named_file_can_be_active_for_two_users(self):
        result = parse_shipment_workbook(
            BytesIO(workbook_bytes([SHIPMENT_HEADERS, shipment_row()]))
        )
        other_user = get_user_model().objects.create_user(username="other-import-user")

        first, _ = store_shipment_import(
            result=result,
            statement_date=date(2026, 1, 15),
            source_filename="sample.xlsx",
            file_sha256="a" * 64,
            user=self.user,
        )
        second, _ = store_shipment_import(
            result=result,
            statement_date=date(2026, 1, 15),
            source_filename="sample.xlsx",
            file_sha256="b" * 64,
            user=other_user,
        )

        self.assertTrue(first.is_active)
        self.assertTrue(second.is_active)
        self.assertEqual(
            ImportBatch.objects.filter(
                statement_date=date(2026, 1, 15), source_filename="sample.xlsx", is_active=True
            ).count(),
            2,
        )

    def test_import_batch_with_shipments_cannot_be_deleted(self):
        batch = self.create_batch()
        Shipment.objects.create(batch=batch, shipment_no=70001)

        with self.assertRaises(ProtectedError):
            batch.delete()

    def test_shipment_number_is_unique_per_batch_only(self):
        first_batch = self.create_batch()
        first_shipment = Shipment.objects.create(batch=first_batch, shipment_no=70001)
        self.create_shipment_line(first_shipment)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Shipment.objects.create(batch=first_batch, shipment_no=70001)

        second_batch = self.create_batch(statement_date=date(2026, 1, 16))
        other_shipment = Shipment.objects.create(batch=second_batch, shipment_no=70001)
        self.assertEqual(other_shipment.shipment_no, first_shipment.shipment_no)

    def test_shipment_number_and_source_row_must_be_positive(self):
        batch = self.create_batch()

        with self.assertRaises(IntegrityError), transaction.atomic():
            Shipment.objects.create(batch=batch, shipment_no=0)

        shipment = Shipment.objects.create(batch=batch, shipment_no=70002)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create_shipment_line(shipment, source_row=0)


class ShipmentImportSaveViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="save-test-user")

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse("documents:shipment_import")
        self.statement_date = "2026-05-10"

    def post_workbook(self, rows, *, action="validate", statement_date=None, **extra):
        file_content = workbook_bytes(rows)
        fields = {"action": action, **extra}
        if action == "validate":
            fields["workbook"] = SimpleUploadedFile("sample.xlsx", file_content)
        if statement_date is not None:
            fields["statement_date"] = statement_date
        return self.client.post(self.url, fields, HTTP_HX_REQUEST="true")

    def post_draft_action(self, action, *, statement_date=None, pending=None, **extra):
        if pending is None:
            pending = PendingImport.objects.get(user=self.user)
        fields = {"action": action, "draft_sha256": pending.file_sha256, **extra}
        if statement_date is not None:
            fields["statement_date"] = statement_date
        return self.client.post(self.url, fields, HTTP_HX_REQUEST="true")

    def save_rows(self, rows, *, statement_date=None):
        self.post_workbook(rows, statement_date=statement_date)
        return self.post_draft_action("save", statement_date=statement_date or self.statement_date)

    def test_validated_workbook_saves_batch_shipments_and_lines(self):
        rows = [
            SHIPMENT_HEADERS,
            shipment_row(shipment=70001, delivery=71001),
            shipment_row(shipment=70001, delivery=71002, material="514", pc=1),
            shipment_row(shipment=70002, delivery=72001, customer="Customer B"),
            ["TRUCK-TEST", "70001 Total", None, None, None, None],
        ]

        validation = self.post_workbook(
            rows,
            statement_date=self.statement_date,
        )

        self.assertEqual(validation.status_code, 200)
        self.assertContains(validation, 'name="action" value="save"')
        self.assertContains(validation, "Import")
        self.assertEqual(ImportBatch.objects.count(), 0)

        pending = PendingImport.objects.get(user=self.user)
        response = self.post_draft_action(
            "save", statement_date=self.statement_date, pending=pending
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Imported 2 shipments and 3 line items")
        self.assertContains(response, "10/05/2026 (import #1)")
        self.assertFalse(PendingImport.objects.exists())
        batch = ImportBatch.objects.get()
        self.assertEqual(batch.sheet_count, 1)
        self.assertEqual(batch.line_count, 3)
        self.assertEqual(batch.shipment_count, 2)
        self.assertEqual(
            list(batch.sheets.values_list("name", "position", "line_count", "shipment_count")),
            [("Test Sheet", 0, 3, 2)],
        )
        self.assertEqual(Shipment.objects.filter(batch=batch).count(), 2)
        self.assertEqual(ShipmentLine.objects.filter(shipment__batch=batch).count(), 3)

    def test_total_rows_are_not_saved(self):
        rows = [
            SHIPMENT_HEADERS,
            shipment_row(shipment=70001),
            ["TRUCK-TEST", "70002 Total", None, None, None, None],
        ]

        self.save_rows(rows)

        self.assertEqual(Shipment.objects.count(), 1)
        self.assertFalse(Shipment.objects.filter(shipment_no=70002).exists())
        self.assertEqual(ShipmentLine.objects.count(), 1)
        self.assertEqual(ImportBatch.objects.get().line_count, 1)

    def test_second_import_requires_confirmation_and_preserves_old_batch_rows(self):
        rows = [SHIPMENT_HEADERS, shipment_row()]
        self.save_rows(rows)
        old_batch = ImportBatch.objects.get()
        old_shipment_ids = list(old_batch.shipments.values_list("pk", flat=True))
        old_line_ids = list(
            ShipmentLine.objects.filter(shipment__batch=old_batch).values_list("pk", flat=True)
        )

        confirmation = self.save_rows(rows)

        self.assertEqual(confirmation.status_code, 200)
        self.assertContains(confirmation, "already been imported")
        self.assertContains(confirmation, "was imported for 10/05/2026")
        self.assertEqual(ImportBatch.objects.count(), 1)
        self.assertTrue(old_batch.is_active)

        pending = PendingImport.objects.get(user=self.user)
        saved = self.post_draft_action(
            action="confirm",
            statement_date=self.statement_date,
            pending=pending,
            confirm_batch_id=old_batch.pk,
            confirm_statement_date=self.statement_date,
            confirm_file_sha256=pending.file_sha256,
        )

        self.assertEqual(saved.status_code, 200)
        old_batch.refresh_from_db()
        self.assertFalse(old_batch.is_active)
        self.assertIsNotNone(old_batch.deactivated_at)
        self.assertEqual(old_batch.deactivated_by, self.user)
        self.assertEqual(list(old_batch.shipments.values_list("pk", flat=True)), old_shipment_ids)
        self.assertEqual(
            list(
                ShipmentLine.objects.filter(shipment__batch=old_batch).values_list("pk", flat=True)
            ),
            old_line_ids,
        )
        self.assertEqual(
            ImportBatch.objects.filter(statement_date=self.statement_date, is_active=True).count(),
            1,
        )
        self.assertEqual(
            list(old_batch.sheets.values_list("name", "position", "line_count", "shipment_count")),
            [("Test Sheet", 0, 1, 1)],
        )
        self.assertEqual(ImportBatch.objects.count(), 2)
        self.assertEqual(Shipment.objects.count(), 2)
        self.assertEqual(ShipmentLine.objects.count(), 2)

    def test_invalid_workbook_does_not_write_anything(self):
        invalid = shipment_row()
        invalid[1] = "invalid shipment"

        response = self.save_rows([SHIPMENT_HEADERS, invalid])

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Has errors")
        self.assertTrue(PendingImport.objects.exists())
        self.assertEqual(ImportBatch.objects.count(), 0)
        self.assertEqual(Shipment.objects.count(), 0)
        self.assertEqual(ShipmentLine.objects.count(), 0)

    def test_missing_date_returns_400_without_writing(self):
        self.post_workbook([SHIPMENT_HEADERS, shipment_row()])
        response = self.post_draft_action("save")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Choose a statement date", status_code=400)
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_invalid_date_returns_400_without_writing(self):
        self.post_workbook([SHIPMENT_HEADERS, shipment_row()])
        response = self.post_draft_action("save", statement_date="not-a-date")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Choose a valid statement date", status_code=400)
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_bulk_create_failure_rolls_back_and_keeps_old_batch_active(self):
        rows = [SHIPMENT_HEADERS, shipment_row()]
        self.save_rows(rows)
        old_batch = ImportBatch.objects.get()
        content = workbook_bytes(rows)
        result = parse_shipment_workbook(BytesIO(content))

        with patch(
            "documents.services.shipment_store.ShipmentLine.objects.bulk_create",
            side_effect=RuntimeError("simulated line insert failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated line insert failure"):
                store_shipment_import(
                    result=result,
                    statement_date=old_batch.statement_date,
                    source_filename="sample.xlsx",
                    file_sha256=hashlib.sha256(content).hexdigest(),
                    user=self.user,
                )

        old_batch.refresh_from_db()
        self.assertTrue(old_batch.is_active)
        self.assertEqual(ImportBatch.objects.count(), 1)
        self.assertEqual(Shipment.objects.filter(batch=old_batch).count(), 1)
        self.assertEqual(ShipmentLine.objects.filter(shipment__batch=old_batch).count(), 1)

    def test_unauthenticated_user_cannot_save(self):
        self.post_workbook([SHIPMENT_HEADERS, shipment_row()])
        self.client.logout()

        response = self.client.post(
            self.url,
            {"action": "save", "draft_sha256": "a" * 64, "statement_date": self.statement_date},
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_identical_duplicate_source_rows_are_both_saved(self):
        repeated_row = shipment_row()

        self.save_rows([SHIPMENT_HEADERS, repeated_row, repeated_row.copy()])

        batch = ImportBatch.objects.get()
        shipment = Shipment.objects.get(batch=batch)
        self.assertEqual(batch.line_count, 2)
        self.assertEqual(shipment.lines.count(), 2)

    def test_import_rejects_a_stale_draft_hash_without_creating_a_batch(self):
        self.post_workbook([SHIPMENT_HEADERS, shipment_row()])
        pending = PendingImport.objects.get(user=self.user)

        response = self.client.post(
            self.url,
            {
                "action": "save",
                "draft_sha256": "0" * 64,
                "statement_date": self.statement_date,
            },
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "draft is no longer available", status_code=400)
        self.assertEqual(ImportBatch.objects.count(), 0)
        self.assertTrue(PendingImport.objects.filter(pk=pending.pk).exists())

    def test_import_rejects_a_missing_draft_without_creating_a_batch(self):
        response = self.client.post(
            self.url,
            {
                "action": "save",
                "draft_sha256": "a" * 64,
                "statement_date": self.statement_date,
            },
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "draft is no longer available", status_code=400)
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_discard_deletes_pending_import(self):
        self.post_workbook([SHIPMENT_HEADERS, shipment_row()])
        pending = PendingImport.objects.get(user=self.user)

        response = self.post_draft_action("discard", pending=pending)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Draft discarded.")
        self.assertFalse(PendingImport.objects.exists())
