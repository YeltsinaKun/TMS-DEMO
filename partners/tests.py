from django.db import IntegrityError, transaction
from django.test import TestCase

from partners.models import Customer


class CustomerConstraintTests(TestCase):
    def test_duplicate_customer_code_is_rejected(self):
        Customer.objects.create(
            code="KH-0001",
            name="Khách hàng A",
            tax_code="0312456789",
            phone="0901234567",
            email="a@example.vn",
            address="TP. Hồ Chí Minh",
            province="TP. Hồ Chí Minh",
            payment_terms_days=30,
            is_active=True,
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Customer.objects.create(
                code="KH-0001",
                name="Khách hàng B",
                tax_code="0312456790",
                phone="0901234568",
                email="b@example.vn",
                address="TP. Hồ Chí Minh",
                province="TP. Hồ Chí Minh",
                payment_terms_days=30,
                is_active=True,
            )
