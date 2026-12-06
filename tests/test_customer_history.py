import unittest
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.analytics import router
from app.services.data_loader import DatasetManager


class CustomerHistoryTests(unittest.TestCase):
    def setUp(self):
        self.customer_data = pd.DataFrame(
            {
                "CustomerID": ["0007", "0007", "0007", "0008"],
                "InvoiceDate": pd.to_datetime(
                    ["2026-01-02", "2026-01-15", "2026-02-01", "2026-01-05"]
                ),
                "TotalAmount": [10.25, 4.75, 20.0, 99.0],
                "Invoice": ["A-1", "A-1", "A-2", "B-1"],
            }
        )

    def test_customer_history_groups_sales_and_distinct_invoices_by_month(self):
        with patch.object(DatasetManager, "_customer_clean_df", self.customer_data):
            history = DatasetManager.get_customer_history("0007")

        self.assertEqual(
            history,
            [
                {
                    "period": "2026-01",
                    "label": "Jan 2026",
                    "transactionValue": 15.0,
                    "uniqueInvoices": 1,
                },
                {
                    "period": "2026-02",
                    "label": "Feb 2026",
                    "transactionValue": 20.0,
                    "uniqueInvoices": 1,
                },
            ],
        )

    def test_history_endpoint_returns_404_for_unknown_customer(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        with patch.object(DatasetManager, "is_ready", return_value=True), patch.object(
            DatasetManager, "get_customer_history", return_value=None
        ):
            response = TestClient(app).get("/api/v1/analytics/customers/unknown/history")

        self.assertEqual(response.status_code, 404)

    def test_history_endpoint_returns_customer_monthly_data(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        expected = [
            {
                "period": "2026-01",
                "label": "Jan 2026",
                "transactionValue": 15.0,
                "uniqueInvoices": 1,
            }
        ]
        with patch.object(DatasetManager, "is_ready", return_value=True), patch.object(
            DatasetManager, "get_customer_history", return_value=expected
        ):
            response = TestClient(app).get(
                "/api/v1/analytics/customers/0007/history"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected)

    def test_customer_snapshot_omits_unset_null_history_field(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        payload = {
            "summary": {
                "eligibleCustomers": 1,
                "customersWithRfmProfiles": 1,
                "segmentationStatus": "available",
                "observationDate": "2026-02-01",
                "analysisPeriod": {"start": "2026-01-01", "end": "2026-01-31"},
            },
            "customers": [
                {
                    "customerId": "123",
                    "recency": 5,
                    "frequency": 2,
                    "monetary": 15.0,
                    "clusterLabel": None,
                    "profile": "Active Customer",
                }
            ],
            "currencyCode": "GBP",
            "source": "api",
        }
        with patch.object(DatasetManager, "is_ready", return_value=True), patch.object(
            DatasetManager, "get_customer_analytics_data", return_value=payload
        ):
            response = TestClient(app).get("/api/v1/analytics/customers")

        self.assertEqual(response.status_code, 200)
        customer = response.json()["customers"][0]
        self.assertEqual(customer["customerId"], "123")
        self.assertNotIn("history", customer)

    def test_customer_snapshot_returns_503_until_dataset_processing_is_complete(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        with (
            patch.object(DatasetManager, "_ready", False),
            patch.object(DatasetManager, "_raw_df", pd.DataFrame()),
            patch.object(DatasetManager, "_clean_df", pd.DataFrame()),
            patch.object(DatasetManager, "_rfm_df", pd.DataFrame()),
            patch.object(DatasetManager, "get_customer_analytics_data", side_effect=AssertionError("partial data must not be sent")),
        ):
            response = TestClient(app).get("/api/v1/analytics/customers")

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("partial data", response.text)


if __name__ == "__main__":
    unittest.main()
