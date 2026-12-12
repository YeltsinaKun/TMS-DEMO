from datetime import date
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from documents.models import ImportBatch, PendingImport


def make_workbook(rows, sheet_name="Warehouse"):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet_name
    for row in rows:
        worksheet.append(row)
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def make_upload(name, rows, sheet_name="Warehouse"):
    return SimpleUploadedFile(
        name,
        make_workbook(rows, sheet_name),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


class ShipmentImportViewTests(TestCase):
    headers = ["Truck", "Shipment", "Delivery", "Material", "PC.", "Name ship"]
    valid_row = ["51D 05372", 5319303, 71001, 514, 2, "An Phat"]

    def setUp(self):
        user = get_user_model().objects.create_user(username="shipment-import-staff")
        self.user = user
        self.client.force_login(user)
        self.url = reverse("documents:shipment_import")

    def test_import_page_requires_login(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertRedirects(response, f"/accounts/login/?next={self.url}")

    def test_get_renders_upload_form_with_htmx_and_csrf(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "documents/import.html")
        self.assertContains(response, f'value="{timezone.localdate():%Y-%m-%d}"')
        self.assertContains(response, 'accept=".xlsx"')
        self.assertContains(response, 'hx-encoding="multipart/form-data"')
        self.assertContains(response, 'hx-target="#import-result"')
        self.assertContains(response, 'hx-trigger="change from:#workbook-file"')
        self.assertNotContains(response, ">Validate</button>")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_no_file_returns_400_fragment(self):
        response = self.client.post(self.url, {}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "documents/partials/import_result.html")
        self.assertContains(response, "Choose an .xlsx file to validate.", status_code=400)
        self.assertFalse(PendingImport.objects.exists())

    def test_wrong_extension_returns_400_fragment(self):
        upload = SimpleUploadedFile("shipments.csv", b"not an xlsx")

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "must use the .xlsx extension", status_code=400)
        self.assertFalse(PendingImport.objects.exists())

    def test_oversized_file_returns_400_fragment(self):
        upload = SimpleUploadedFile("large.xlsx", b"x" * (10 * 1024 * 1024 + 1))

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "larger than the 10 MB limit", status_code=400)
        self.assertFalse(PendingImport.objects.exists())

    def test_valid_file_returns_fragment_with_sheet_and_counts(self):
        upload = make_upload("warehouse.xlsx", [self.headers, self.valid_row])

        response = self.client.post(
            self.url,
            {"workbook": upload, "statement_date": "2026-05-10", "action": "validate"},
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "documents/partials/import_result.html")
        self.assertContains(response, "warehouse.xlsx")
        self.assertContains(response, "Warehouse")
        self.assertContains(response, "Valid")
        self.assertContains(response, "Rows read")
        self.assertContains(response, ">1</p>")
        self.assertContains(response, "Import")
        self.assertContains(response, 'data-import-valid="true"')
        self.assertNotContains(response, 'data-import-valid="true" disabled')
        self.assertNotContains(response, "The date in the file name is")
        self.assertNotContains(response, "Statement date set to")
        self.assertNotContains(response, "No DD.MM date found")
        pending = PendingImport.objects.get(user=self.user)
        self.assertEqual(pending.source_filename, "warehouse.xlsx")
        self.assertEqual(pending.statement_date, date(2026, 5, 10))
        self.assertIsNone(pending.filename_date)

    @patch("documents.import_views.timezone.localdate", return_value=date(2026, 12, 13))
    def test_filename_date_mismatch_warns_but_user_selected_date_is_imported(self, _today):
        upload = make_upload("DON_HANG_11.12_FAKE.xlsx", [self.headers, self.valid_row])

        response = self.client.post(
            self.url,
            {
                "workbook": upload,
                "statement_date": "2026-12-10",
                "action": "validate",
            },
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "The date in the file name is 11/12/2026, but the selected statement date is",
        )
        self.assertContains(response, "10/12/2026</span>. Choose which date to use.")
        self.assertContains(response, "Keep selected date")
        self.assertContains(response, "Use file date")
        self.assertContains(response, 'value="2026-12-10"')
        self.assertContains(response, 'data-import-valid="true"')
        self.assertNotContains(response, 'data-import-valid="true" disabled')
        pending = PendingImport.objects.get(user=self.user)
        self.assertEqual(pending.statement_date, date(2026, 12, 10))
        self.assertEqual(pending.filename_date, date(2026, 12, 11))

        with patch("documents.import_views.timezone.localdate", return_value=date(2026, 12, 14)):
            restored = self.client.get(self.url)

        self.assertContains(restored, 'value="2026-12-10"')
        self.assertContains(
            restored,
            "The date in the file name is 11/12/2026, but the selected statement date is",
        )
        self.assertContains(restored, "10/12/2026</span>. Choose which date to use.")

        saved = self.client.post(
            self.url,
            {
                "action": "save",
                "draft_sha256": pending.file_sha256,
                "statement_date": "2026-12-10",
            },
        )

        self.assertEqual(saved.status_code, 200)
        self.assertEqual(ImportBatch.objects.get().statement_date, date(2026, 12, 10))
        self.assertContains(
            saved,
            f'href="{reverse("documents:shipment_statement")}?date=2026-12-10&amp;batch=',
        )
        self.assertContains(saved, "Xem bảng kê 10/12/2026")
        self.assertFalse(PendingImport.objects.exists())

    @patch("documents.import_views.timezone.localdate", return_value=date(2026, 12, 13))
    def test_filename_date_matching_selected_date_has_no_warning(self, _today):
        upload = make_upload("DON_HANG_11.12_FAKE.xlsx", [self.headers, self.valid_row])

        response = self.client.post(
            self.url,
            {
                "workbook": upload,
                "statement_date": "2026-12-11",
                "action": "validate",
            },
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Choose which date to use.")

    def test_invalid_row_is_reported_with_excel_row_number(self):
        invalid_row = self.valid_row.copy()
        invalid_row[1] = "not-a-shipment-number"
        upload = make_upload("invalid.xlsx", [self.headers, invalid_row])

        response = self.client.post(
            self.url,
            {"workbook": upload, "statement_date": "2026-05-10", "action": "validate"},
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Has errors")
        self.assertContains(response, "Row 2:")
        self.assertContains(response, "Shipment must be a positive whole number.")
        self.assertTrue(PendingImport.objects.filter(user=self.user).exists())
        self.assertContains(response, 'name="action" value="save"')
        self.assertContains(response, "disabled")

    def test_file_values_are_escaped_in_result_fragment(self):
        row = self.valid_row.copy()
        row[5] = "<script>alert(1)</script>"
        upload = make_upload("escaped.xlsx", [self.headers, row])

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>")

    def test_unreadable_workbook_returns_400_fragment(self):
        upload = SimpleUploadedFile("broken.xlsx", b"not a workbook")

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "could not be opened", status_code=400)
        self.assertFalse(PendingImport.objects.exists())

    def test_uploading_another_file_replaces_the_single_draft(self):
        first = make_upload("first.xlsx", [self.headers, self.valid_row])
        second_row = self.valid_row.copy()
        second_row[5] = "Another customer"
        second = make_upload("second.xlsx", [self.headers, second_row])

        self.client.post(self.url, {"workbook": first}, HTTP_HX_REQUEST="true")
        response = self.client.post(self.url, {"workbook": second}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(PendingImport.objects.filter(user=self.user).count(), 1)
        pending = PendingImport.objects.get(user=self.user)
        self.assertEqual(pending.source_filename, "second.xlsx")
        self.assertContains(response, "second.xlsx")

    def test_get_restores_draft_validation_and_selected_date(self):
        upload = make_upload("restored.xlsx", [self.headers, self.valid_row])
        self.client.post(
            self.url,
            {"workbook": upload, "statement_date": "2026-05-10"},
            HTTP_HX_REQUEST="true",
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="2026-05-10"')
        self.assertContains(response, "restored.xlsx")
        self.assertContains(response, "Validation passed. Ready to import.")
        self.assertContains(response, 'name="draft_sha256"')

    def test_expired_draft_is_deleted_on_get(self):
        upload = make_upload("expired.xlsx", [self.headers, self.valid_row])
        self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")
        pending = PendingImport.objects.get(user=self.user)
        PendingImport.objects.filter(pk=pending.pk).update(
            uploaded_at=timezone.now() - timezone.timedelta(days=8)
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PendingImport.objects.exists())
        self.assertNotContains(response, "expired.xlsx")

    def test_another_user_cannot_view_a_users_pending_import(self):
        upload = make_upload("private.xlsx", [self.headers, self.valid_row])
        self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")
        other_user = get_user_model().objects.create_user(username="other-import-user")
        self.client.force_login(other_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "private.xlsx")
