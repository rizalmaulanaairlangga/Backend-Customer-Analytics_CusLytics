import unittest
from app.core.i18n import get_message, get_report_metadata, resolve_language


class BackendI18nTests(unittest.TestCase):
    def test_resolve_language_prefers_explicit_param_then_header(self):
        self.assertEqual(resolve_language("id", "en-US,en;q=0.9"), "id")
        self.assertEqual(resolve_language(None, "id-ID,id;q=0.9,en;q=0.8"), "id")
        self.assertEqual(resolve_language(None, "en-US,en;q=0.9"), "en")
        self.assertEqual(resolve_language(None, None), "en")

    def test_report_metadata_switches_between_en_and_id(self):
        en_meta = get_report_metadata("sales-summary", "en")
        id_meta = get_report_metadata("sales-summary", "id")
        self.assertEqual(en_meta["title"], "Monthly Sales Summary")
        self.assertEqual(id_meta["title"], "Ringkasan Penjualan Bulanan")
        self.assertEqual(en_meta["columns"][0], "Period")
        self.assertEqual(id_meta["columns"][0], "Periode")

    def test_get_message_formats_placeholders(self):
        self.assertEqual(
            get_message("customer_not_found", "id", customer_id="123"),
            "Pelanggan '123' tidak ditemukan.",
        )
        self.assertEqual(
            get_message("customer_not_found", "en", customer_id="123"),
            "Customer '123' was not found.",
        )


if __name__ == "__main__":
    unittest.main()
