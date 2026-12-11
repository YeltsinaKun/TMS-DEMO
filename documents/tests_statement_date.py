from datetime import date

from django.test import SimpleTestCase

from documents.services.statement_date import statement_date_from_filename


class StatementDateFromFilenameTests(SimpleTestCase):
    def test_recognizes_supported_tokens(self):
        today = date(2026, 12, 10)
        expected = date(2026, 12, 11)
        for filename in (
            "DON_HANG_11.12_DA_TO_MAU.xlsx",
            "BANG KE 11.12.xlsx",
            "x_11.12.2026_y.xlsx",
            "x_11.12.26.xlsx",
        ):
            with self.subTest(filename=filename):
                self.assertEqual(statement_date_from_filename(filename, today), expected)

    def test_rejects_invalid_or_ambiguous_dates(self):
        today = date(2026, 12, 10)
        for filename in (
            "report v1.2.xlsx",
            "Book2.1.xlsx",
            "kho 12.2026.xlsx",
            "file 31.04.xlsx",
            "xuat kho 3.12 va 4.12.xlsx",
        ):
            with self.subTest(filename=filename):
                self.assertIsNone(statement_date_from_filename(filename, today))

    def test_selects_nearest_year(self):
        self.assertEqual(
            statement_date_from_filename("31.12.xlsx", date(2027, 1, 2)), date(2026, 12, 31)
        )
        self.assertEqual(
            statement_date_from_filename("02.01.xlsx", date(2026, 12, 31)), date(2027, 1, 2)
        )
