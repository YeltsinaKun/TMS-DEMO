from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook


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
        self.assertContains(response, 'accept=".xlsx"')
        self.assertContains(response, 'hx-encoding="multipart/form-data"')
        self.assertContains(response, 'hx-target="#import-result"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_no_file_returns_400_fragment(self):
        response = self.client.post(self.url, {}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "documents/partials/import_result.html")
        self.assertContains(response, "Choose an .xlsx file to validate.", status_code=400)

    def test_wrong_extension_returns_400_fragment(self):
        upload = SimpleUploadedFile("shipments.csv", b"not an xlsx")

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "must use the .xlsx extension", status_code=400)

    def test_oversized_file_returns_400_fragment(self):
        upload = SimpleUploadedFile("large.xlsx", b"x" * (10 * 1024 * 1024 + 1))

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "larger than the 10 MB limit", status_code=400)

    def test_valid_file_returns_fragment_with_sheet_and_counts(self):
        upload = make_upload("warehouse.xlsx", [self.headers, self.valid_row])

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "documents/partials/import_result.html")
        self.assertContains(response, "warehouse.xlsx")
        self.assertContains(response, "Warehouse")
        self.assertContains(response, "Valid")
        self.assertContains(response, "Rows read")
        self.assertContains(response, ">1</p>")

    def test_invalid_row_is_reported_with_excel_row_number(self):
        invalid_row = self.valid_row.copy()
        invalid_row[1] = "not-a-shipment-number"
        upload = make_upload("invalid.xlsx", [self.headers, invalid_row])

        response = self.client.post(self.url, {"workbook": upload}, HTTP_HX_REQUEST="true")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Has errors")
        self.assertContains(response, "Row 2:")
        self.assertContains(response, "Shipment must be a positive whole number.")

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
