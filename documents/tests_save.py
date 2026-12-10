from datetime import date

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from documents.models import ImportBatch, Shipment, ShipmentLine


class ShipmentImportModelConstraintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="model-test-user")

    def create_batch(self, *, statement_date=date(2026, 1, 15), is_active=True):
        return ImportBatch.objects.create(
            statement_date=statement_date,
            source_filename="sample.xlsx",
            file_sha256="a" * 64,
            imported_by=self.user,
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

    def test_only_one_active_batch_per_date_is_allowed(self):
        self.create_batch()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create_batch()

        self.create_batch(is_active=False)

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
