import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.config import settings
from app.services.data_loader import DatasetManager


class DatasetLoaderTests(unittest.TestCase):
    def test_loads_all_dataset_roles_from_bom_csv_files(self):
        source = pd.DataFrame(
            [
                ["A-1", "P1", "Product 1", 2, "2010-01-01 10:00:00", 5.0, 123, "UK", "Year 2009-2010"],
                ["A-2", "P1", "Product 1", 3, "2011-01-03 10:00:00", 5.0, 123, "UK", "Year 2010-2011"],
                ["C-3", "P1", "Product 1", -1, "2011-01-04 10:00:00", 5.0, 123, "UK", "Year 2010-2011"],
            ],
            columns=[
                "Invoice",
                "StockCode",
                "Description",
                "Quantity",
                "InvoiceDate",
                "Price",
                "Customer ID",
                "Country",
                "SourceSheet",
            ],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            master_path = Path(temp_dir) / "cleaned_transactions.csv"
            sales_path = Path(temp_dir) / "sales_transactions.csv"
            customer_transactions_path = Path(temp_dir) / "customer_rfm_transactions.csv"
            rfm_path = Path(temp_dir) / "customer_rfm.csv"
            source.to_csv(master_path, index=False, encoding="utf-8-sig")

            sales = source.iloc[:2].copy()
            sales["Revenue"] = sales["Quantity"] * sales["Price"]
            sales.to_csv(sales_path, index=False, encoding="utf-8-sig")
            sales.to_csv(customer_transactions_path, index=False, encoding="utf-8-sig")
            pd.DataFrame(
                [
                    {
                        "Customer ID": "123",
                        "Recency": 1,
                        "Frequency": 2,
                        "Monetary": 25.0,
                        "LastPurchaseDate": "2011-01-03 10:00:00",
                        "SnapshotDate": "2011-01-04",
                    }
                ]
            ).to_csv(rfm_path, index=False, encoding="utf-8-sig")

            with patch.multiple(
                settings,
                DATA_PATH=master_path,
                SALES_DATA_PATH=sales_path,
                CUSTOMER_RFM_TRANSACTIONS_PATH=customer_transactions_path,
                CUSTOMER_RFM_PATH=rfm_path,
            ), patch.multiple(
                DatasetManager,
                _raw_df=None,
                _clean_df=None,
                _customer_clean_df=None,
                _rfm_df=None,
                _quality_snapshot=None,
                _observation_date=None,
                _date_range={},
                _loaded_at=None,
            ):
                DatasetManager.load_dataset()

                self.assertEqual(DatasetManager.get_raw_data().columns[0], "Invoice")
                self.assertEqual(len(DatasetManager.get_clean_data()), 2)
                self.assertEqual(len(DatasetManager.get_customer_clean_data()), 2)
                self.assertEqual(
                    DatasetManager.get_date_range(),
                    {"start": "2010-01-01", "end": "2011-01-03"},
                )
                self.assertEqual(DatasetManager.get_rfm_data().iloc[0]["Frequency"], 2)
                self.assertEqual(DatasetManager.get_observation_date_str(), "2011-01-04")

    def test_loads_from_runtime_dir_when_configured_files_missing(self):
        source = pd.DataFrame(
            [
                ["A-1", "P1", "Product 1", 2, "2010-01-01 10:00:00", 5.0, 123, "UK", "Year 2009-2010"],
                ["A-2", "P1", "Product 1", 3, "2011-01-03 10:00:00", 5.0, 123, "UK", "Year 2010-2011"],
                ["C-3", "P1", "Product 1", -1, "2011-01-04 10:00:00", 5.0, 123, "UK", "Year 2010-2011"],
            ],
            columns=[
                "Invoice",
                "StockCode",
                "Description",
                "Quantity",
                "InvoiceDate",
                "Price",
                "Customer ID",
                "Country",
                "SourceSheet",
            ],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_root = Path(temp_dir) / "runtime"
            runtime_data = runtime_root / "data"
            runtime_data.mkdir(parents=True)
            master_path = runtime_data / "cleaned_transactions.csv"
            sales_path = runtime_data / "sales_transactions.csv"
            customer_transactions_path = runtime_data / "customer_rfm_transactions.csv"
            rfm_path = runtime_data / "customer_rfm.csv"
            source.to_csv(master_path, index=False, encoding="utf-8-sig")

            sales = source.iloc[:2].copy()
            sales["Revenue"] = sales["Quantity"] * sales["Price"]
            sales.to_csv(sales_path, index=False, encoding="utf-8-sig")
            sales.to_csv(customer_transactions_path, index=False, encoding="utf-8-sig")
            pd.DataFrame(
                [
                    {
                        "Customer ID": "123",
                        "Recency": 1,
                        "Frequency": 2,
                        "Monetary": 25.0,
                        "LastPurchaseDate": "2011-01-03 10:00:00",
                        "SnapshotDate": "2011-01-04",
                    }
                ]
            ).to_csv(rfm_path, index=False, encoding="utf-8-sig")

            missing_dir = Path(temp_dir) / "missing"
            with patch.multiple(
                settings,
                DATA_PATH=missing_dir / "cleaned_transactions.csv",
                SALES_DATA_PATH=missing_dir / "sales_transactions.csv",
                CUSTOMER_RFM_TRANSACTIONS_PATH=missing_dir / "customer_rfm_transactions.csv",
                CUSTOMER_RFM_PATH=missing_dir / "customer_rfm.csv",
            ), patch.multiple(
                DatasetManager,
                _raw_df=None,
                _clean_df=None,
                _customer_clean_df=None,
                _rfm_df=None,
                _quality_snapshot=None,
                _quality_snapshots={},
                _ready=False,
                _observation_date=None,
                _date_range={},
                _loaded_at=None,
            ), patch.dict(os.environ, {"RUNTIME_DIR": str(runtime_root)}):
                DatasetManager.load_dataset()

                self.assertTrue(DatasetManager.is_ready())
                self.assertEqual(len(DatasetManager.get_clean_data()), 2)
                self.assertEqual(len(DatasetManager.get_customer_clean_data()), 2)
                self.assertEqual(DatasetManager.get_observation_date_str(), "2011-01-04")


class DateFilteringTests(unittest.TestCase):
    def _set_clean_df(self):
        df = pd.DataFrame(
            [
                ["A-1", "P1", "Product 1", 2, "2009-12-01 07:45:00", 5.0, "123", "UK"],
                ["A-2", "P1", "Product 1", 3, "2010-06-15 10:00:00", 5.0, "123", "UK"],
                ["A-3", "P1", "Product 1", 1, "2010-06-15 23:59:59", 5.0, "123", "UK"],
                ["A-4", "P1", "Product 1", 1, "2011-12-09 12:50:00", 5.0, "123", "UK"],
            ],
            columns=["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"],
        )
        df["TotalAmount"] = df["Quantity"] * df["Price"]
        df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
        DatasetManager._clean_df = df
        DatasetManager._date_range = {"start": "2009-12-01", "end": "2011-12-09"}
        DatasetManager._loaded_at = "2011-12-10T00:00:00"
        return df

    def test_dataset_date_range_is_read_from_data(self):
        self._set_clean_df()
        self.assertEqual(DatasetManager.get_date_range(), {"start": "2009-12-01", "end": "2011-12-09"})

    def test_start_date_inclusive_and_end_date_inclusive_end_of_day(self):
        self._set_clean_df()
        result = DatasetManager.get_dashboard_data(start_date="2010-06-15", end_date="2010-06-15", interval="day")
        self.assertEqual(result["metrics"]["uniqueInvoices"]["value"], 2)
        self.assertEqual(result["filters"]["startDate"], "2010-06-15")
        self.assertEqual(result["filters"]["endDate"], "2010-06-15")

    def test_full_range_returns_all_rows(self):
        self._set_clean_df()
        result = DatasetManager.get_dashboard_data(start_date="2009-12-01", end_date="2011-12-09")
        self.assertEqual(result["metrics"]["uniqueInvoices"]["value"], 4)

    def test_unfiltered_returns_full_dataset_range_in_filters(self):
        self._set_clean_df()
        result = DatasetManager.get_dashboard_data()
        self.assertEqual(result["metrics"]["uniqueInvoices"]["value"], 4)
        self.assertEqual(result["filters"]["startDate"], "2009-12-01")
        self.assertEqual(result["filters"]["endDate"], "2011-12-09")

    def test_invalid_date_string_is_rejected(self):
        self._set_clean_df()
        with self.assertRaises(ValueError):
            DatasetManager.get_dashboard_data(start_date="not-a-date", end_date="2010-06-15")

    def test_impossible_calendar_date_is_rejected(self):
        self._set_clean_df()
        with self.assertRaises(ValueError):
            DatasetManager.get_dashboard_data(start_date="2025-02-30", end_date="2025-03-01")

    def test_non_iso_format_is_rejected(self):
        self._set_clean_df()
        with self.assertRaises(ValueError):
            DatasetManager.get_dashboard_data(start_date="15/06/2010", end_date="2010-06-20")

    def test_start_after_end_is_rejected(self):
        self._set_clean_df()
        with self.assertRaises(ValueError):
            DatasetManager.get_dashboard_data(start_date="2011-12-09", end_date="2009-12-01")


if __name__ == "__main__":
    unittest.main()
