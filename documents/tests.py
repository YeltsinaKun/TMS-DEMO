from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class ShipmentDocumentNavigationTests(TestCase):
    page_names = ("shipment_import", "shipment_statement")

    def test_both_pages_require_login(self):
        for page_name in self.page_names:
            with self.subTest(page=page_name):
                response = self.client.get(reverse(f"documents:{page_name}"))
                self.assertRedirects(
                    response,
                    f"/accounts/login/?next={reverse(f'documents:{page_name}')}",
                )

    def test_both_pages_render_placeholder_template(self):
        get_user_model().objects.create_user(username="document-staff", password="test-pass")
        self.client.login(username="document-staff", password="test-pass")

        for page_name, title in (
            ("shipment_import", "Import"),
            ("shipment_statement", "Statement"),
        ):
            with self.subTest(page=page_name):
                response = self.client.get(reverse(f"documents:{page_name}"))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "documents/placeholder.html")
                self.assertContains(response, title)
                self.assertContains(response, "This page is under construction.")

    def test_sidebar_shows_document_links_on_an_authenticated_page(self):
        user = get_user_model().objects.create_user(username="sidebar-staff", password="test-pass")
        self.client.force_login(user)

        response = self.client.get(reverse("documents:shipment_import"))

        for label in ("Documents", "Shipment", "Import", "Statement"):
            with self.subTest(label=label):
                self.assertContains(response, label)

    def test_import_page_activates_link_and_opens_both_groups(self):
        user = get_user_model().objects.create_user(username="import-staff", password="test-pass")
        self.client.force_login(user)

        response = self.client.get(reverse("documents:shipment_import"))

        self.assertContains(response, '<details class="group" open>')
        self.assertContains(
            response, '<details class="group ml-3 border-l border-slate-200 pl-3" open>'
        )
        self.assertContains(response, 'href="/documents/shipment/import/"')
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, "#app-sidebar details[open] > summary > svg")
        self.assertNotContains(response, "group-open:rotate-180")

        html = response.content.decode()
        documents_group = html.split('aria-label="Documents navigation">', 1)[1].split(
            "</section>", 1
        )[0]
        documents_toggle = documents_group.split("</summary>", 1)[0]
        self.assertNotIn("bg-blue-50", documents_toggle)
        self.assertEqual(documents_group.count("border-l"), 1)
        self.assertNotIn("<nav", documents_group)
        self.assertIn('role="group" aria-label="Shipment pages"', documents_group)

    def test_statement_page_activates_its_link_and_opens_both_groups(self):
        user = get_user_model().objects.create_user(
            username="statement-staff", password="test-pass"
        )
        self.client.force_login(user)

        response = self.client.get(reverse("documents:shipment_statement"))

        self.assertContains(response, '<details class="group" open>')
        self.assertContains(
            response, '<details class="group ml-3 border-l border-slate-200 pl-3" open>'
        )
        self.assertContains(response, 'href="/documents/shipment/statement/"')
        self.assertContains(response, 'aria-current="page"')
