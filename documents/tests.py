from html.parser import HTMLParser

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class SidebarStateParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.documents_section_is_present = False
        self.parent_open_states = []
        self.parent_toggle_states = []
        self.links = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "section" and attributes.get("aria-labelledby") == "documents-heading":
            self.documents_section_is_present = True
        if "data-sidebar-parent" in attributes:
            self.parent_open_states.append(attributes.get("data-open"))
        if "data-sidebar-parent-toggle" in attributes:
            self.parent_toggle_states.append(attributes.get("aria-expanded"))
        if tag == "a" and attributes.get("href"):
            self.links[attributes["href"]] = attributes


class ShipmentDocumentNavigationTests(TestCase):
    page_names = ("shipment_import", "shipment_statement")

    def assert_document_sidebar_state(self, response, active_page, inactive_page):
        parser = SidebarStateParser()
        parser.feed(response.content.decode())

        self.assertTrue(parser.documents_section_is_present)
        self.assertIn("true", parser.parent_open_states)
        self.assertIn("true", parser.parent_toggle_states)

        active_url = reverse(f"documents:{active_page}")
        inactive_url = reverse(f"documents:{inactive_page}")
        self.assertEqual(parser.links[active_url].get("aria-current"), "page")
        self.assertNotIn("aria-current", parser.links[inactive_url])

    def test_both_pages_require_login(self):
        for page_name in self.page_names:
            with self.subTest(page=page_name):
                response = self.client.get(reverse(f"documents:{page_name}"))
                self.assertRedirects(
                    response,
                    f"/accounts/login/?next={reverse(f'documents:{page_name}')}",
                )

    def test_import_and_statement_pages_render_their_templates(self):
        get_user_model().objects.create_user(username="document-staff", password="test-pass")
        self.client.login(username="document-staff", password="test-pass")

        for page_name, title, template_name, page_text in (
            ("shipment_import", "Import", "documents/import.html", "Upload workbook"),
            (
                "shipment_statement",
                "Statement",
                "documents/statement.html",
                "No data for this date",
            ),
        ):
            with self.subTest(page=page_name):
                response = self.client.get(reverse(f"documents:{page_name}"))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template_name)
                self.assertContains(response, title)
                self.assertContains(response, page_text)

    def test_sidebar_shows_document_links_on_an_authenticated_page(self):
        user = get_user_model().objects.create_user(username="sidebar-staff", password="test-pass")
        self.client.force_login(user)

        response = self.client.get(reverse("documents:shipment_import"))

        for label in ("Documents", "Shipment", "Create Statement", "Statement"):
            with self.subTest(label=label):
                self.assertContains(response, label)

        self.assertEqual(
            reverse("documents:shipment_import"),
            "/documents/shipment/create-statement/",
        )

    def test_import_page_activates_link_and_opens_both_groups(self):
        user = get_user_model().objects.create_user(username="import-staff", password="test-pass")
        self.client.force_login(user)

        response = self.client.get(reverse("documents:shipment_import"))

        self.assert_document_sidebar_state(
            response,
            active_page="shipment_import",
            inactive_page="shipment_statement",
        )

    def test_statement_page_activates_its_link_and_opens_both_groups(self):
        user = get_user_model().objects.create_user(
            username="statement-staff", password="test-pass"
        )
        self.client.force_login(user)

        response = self.client.get(reverse("documents:shipment_statement"))

        self.assert_document_sidebar_state(
            response,
            active_page="shipment_statement",
            inactive_page="shipment_import",
        )
