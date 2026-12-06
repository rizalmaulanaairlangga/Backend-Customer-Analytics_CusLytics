import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.services.data_loader import DatasetManager


def _clean_df() -> pd.DataFrame:
    df = pd.DataFrame(
        [
            ["A-1", "P1", "Product 1", 2, "2009-12-01 07:45:00", 5.0, "123", "UK"],
            ["A-2", "P1", "Product 1", 3, "2010-06-15 10:00:00", 5.0, "123", "UK"],
            ["A-3", "P1", "Product 1", 1, "2011-12-09 12:50:00", 5.0, "123", "UK"],
        ],
        columns=["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"],
    )
    df["TotalAmount"] = df["Quantity"] * df["Price"]
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    return df


class AnalyticsDateFilterTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        patcher_ready = patch.object(DatasetManager, "is_ready", classmethod(lambda cls: True))
        patcher_df = patch.object(DatasetManager, "_clean_df", _clean_df())
        patcher_range = patch.object(DatasetManager, "_date_range", {"start": "2009-12-01", "end": "2011-12-09"})
        patcher_loaded = patch.object(DatasetManager, "_loaded_at", "2011-12-10T00:00:00")
        for patcher in (patcher_ready, patcher_df, patcher_range, patcher_loaded):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_dashboard_applies_valid_date_filtering(self):
        response = self.client.get("/api/v1/analytics/dashboard", params={"startDate": "2010-06-15", "endDate": "2010-06-15"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["metrics"]["uniqueInvoices"]["value"], 1)
        self.assertEqual(body["filters"]["startDate"], "2010-06-15")
        self.assertEqual(body["filters"]["endDate"], "2010-06-15")

    def test_dashboard_returns_full_dataset_range_when_unfiltered(self):
        response = self.client.get("/api/v1/analytics/dashboard")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["metrics"]["uniqueInvoices"]["value"], 3)
        self.assertEqual(body["filters"]["startDate"], "2009-12-01")
        self.assertEqual(body["filters"]["endDate"], "2011-12-09")

    def test_dashboard_rejects_invalid_date_with_422(self):
        response = self.client.get("/api/v1/analytics/dashboard", params={"startDate": "not-a-date", "endDate": "2010-06-15"})
        self.assertEqual(response.status_code, 422, response.text)

    def test_dashboard_rejects_impossible_calendar_date_with_422(self):
        response = self.client.get("/api/v1/analytics/dashboard", params={"startDate": "2025-02-30"})
        self.assertEqual(response.status_code, 422, response.text)

    def test_dashboard_rejects_start_after_end_with_422(self):
        response = self.client.get("/api/v1/analytics/dashboard", params={"startDate": "2011-12-09", "endDate": "2009-12-01"})
        self.assertEqual(response.status_code, 422, response.text)

    def test_dashboard_rejects_non_iso_format_with_422(self):
        response = self.client.get("/api/v1/analytics/dashboard", params={"startDate": "15/06/2010"})
        self.assertEqual(response.status_code, 422, response.text)


if __name__ == "__main__":
    unittest.main()
