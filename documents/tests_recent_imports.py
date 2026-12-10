from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from documents.models import ImportBatch, PendingImport


def make_workbook():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Demo sheet"
    sheet.append(["Truck", "Shipment", "Delivery", "Material", "PC.", "Name ship"])
    sheet.append(["TRUCK-DEMO", 88001, 99001, "1030HDC", 1, "Demo Customer"])
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


class RecentImportTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="recent-import-user")
        self.client.force_login(self.user)
        self.import_url = reverse("documents:shipment_import")
        self.statement_url = reverse("documents:shipment_statement")

    def create_batch(self, index, *, active=True, imported_at=None):
        batch = ImportBatch.objects.create(
            statement_date=date(2026, 1, 1) + timedelta(days=index),
            source_filename=f"demo-{index}.xlsx",
            file_sha256=f"{index:064x}",
            imported_by=self.user,
            is_active=active,
            sheet_count=1,
            line_count=index + 2,
            shipment_count=index + 1,
        )
        if imported_at is not None:
            ImportBatch.objects.filter(pk=batch.pk).update(imported_at=imported_at)
        return batch

    def test_empty_state_is_shown(self):
        response = self.client.get(self.import_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="recent-imports"')
        self.assertContains(response, "Recent imports")
        self.assertContains(response, "No imports yet")

    def test_recent_list_is_limited_ordered_and_links_only_active_batches(self):
        now = timezone.now()
        for index in range(12):
            self.create_batch(
                index, active=index % 2 == 0, imported_at=now + timedelta(minutes=index)
            )

        response = self.client.get(self.import_url)
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(html.count('id="recent-imports"'), 1)
        self.assertLess(html.index("demo-11.xlsx"), html.index("demo-10.xlsx"))
        self.assertLess(html.index("demo-10.xlsx"), html.index("demo-2.xlsx"))
        self.assertNotContains(response, "demo-1.xlsx")
        self.assertNotContains(response, "demo-0.xlsx")
        self.assertContains(response, "Active")
        self.assertContains(response, "Replaced")
        self.assertContains(response, "View statement")
        self.assertContains(response, f"{self.statement_url}?date=2026-01-11")
        self.assertNotContains(response, f"{self.statement_url}?date=2026-01-12")

    def test_successful_import_returns_oob_recent_list_and_full_page_has_one_id(self):
        content = make_workbook()
        upload = SimpleUploadedFile("new-demo.xlsx", content)
        validated = self.client.post(
            self.import_url,
            {"action": "validate", "workbook": upload, "statement_date": "2026-06-10"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(validated.status_code, 200)
        pending = PendingImport.objects.get(user=self.user)

        imported = self.client.post(
            self.import_url,
            {
                "action": "save",
                "draft_sha256": pending.file_sha256,
                "statement_date": "2026-06-10",
            },
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(imported.status_code, 200)
        self.assertContains(imported, 'id="recent-imports" hx-swap-oob="true"')
        self.assertContains(imported, "new-demo.xlsx")
        self.assertContains(imported, "Active")
        self.assertFalse(PendingImport.objects.exists())

        full_page = self.client.get(self.import_url)
        self.assertEqual(full_page.content.decode().count('id="recent-imports"'), 1)
        self.assertNotContains(full_page, "hx-swap-oob")
