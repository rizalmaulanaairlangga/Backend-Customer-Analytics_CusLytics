import gzip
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


class _FakeSupabaseResponse:
    def __init__(self, status_code, content=b""):
        self.status_code = status_code
        self.content = content


class _FakeStorageClient:
    calls = []
    payloads = {}
    status_code = 200

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, headers=None):
        type(self).calls.append((url, headers))
        if type(self).status_code != 200:
            return _FakeSupabaseResponse(type(self).status_code)
        object_name = url.rsplit("/", 1)[-1]
        csv_name = object_name[:-3] if object_name.endswith(".gz") else object_name
        return _FakeSupabaseResponse(200, type(self).payloads[csv_name])


class SupabaseStorageDownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        self.runtime_root = root / "runtime"
        self.missing_dir = root / "missing"
        settings_patch = patch.multiple(
            settings,
            DATA_PATH=self.missing_dir / "cleaned_transactions.csv",
            SALES_DATA_PATH=self.missing_dir / "sales_transactions.csv",
            CUSTOMER_RFM_TRANSACTIONS_PATH=self.missing_dir / "customer_rfm_transactions.csv",
            CUSTOMER_RFM_PATH=self.missing_dir / "customer_rfm.csv",
            SUPABASE_URL="https://testproj.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="test-service-key",
            SUPABASE_DATASET_BUCKET="datasets",
            SUPABASE_DATASET_PREFIX="v1",
        )
        settings_patch.start()
        self.addCleanup(settings_patch.stop)
        env_patch = patch.dict(os.environ, {"RUNTIME_DIR": str(self.runtime_root)})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        _FakeStorageClient.calls = []
        _FakeStorageClient.status_code = 200
        _FakeStorageClient.payloads = {
            name: gzip.compress(f"data:{name}\n".encode("utf-8"))
            for name in (
                "cleaned_transactions.csv",
                "sales_transactions.csv",
                "customer_rfm_transactions.csv",
                "customer_rfm.csv",
            )
        }

    def test_downloads_missing_files_from_supabase_storage_and_caches_gz(self):
        with patch("httpx.Client", _FakeStorageClient):
            resolved = DatasetManager._ensure_dataset_files()

        self.assertEqual(len(resolved), 4)
        for path in resolved:
            self.assertTrue(path.is_file(), path)
            self.assertTrue(path.name.endswith(".csv.gz"), path)
            csv_name = path.name[:-3]
            self.assertEqual(path.read_bytes(), _FakeStorageClient.payloads[csv_name])
            self.assertEqual(path.parent, self.runtime_root / "data")

        self.assertEqual(len(_FakeStorageClient.calls), 4)
        first_url, first_headers = _FakeStorageClient.calls[0]
        self.assertEqual(
            first_url,
            "https://testproj.supabase.co/storage/v1/object/datasets/v1/cleaned_transactions.csv.gz",
        )
        self.assertEqual(first_headers["apikey"], "test-service-key")
        self.assertEqual(first_headers["Authorization"], "Bearer test-service-key")

    def test_uses_runtime_cache_without_downloading(self):
        runtime_data = self.runtime_root / "data"
        runtime_data.mkdir(parents=True)
        for name in _FakeStorageClient.payloads:
            (runtime_data / name).write_bytes(b"cached")

        class _FailingClient:
            def __init__(self, *args, **kwargs):
                raise AssertionError("download must not run when the runtime cache exists")

        with patch("httpx.Client", _FailingClient):
            resolved = DatasetManager._ensure_dataset_files()

        self.assertEqual({path.name for path in resolved}, set(_FakeStorageClient.payloads))
        for path in resolved:
            self.assertEqual(path.read_bytes(), b"cached")

    def test_raises_clear_error_when_supabase_object_missing(self):
        _FakeStorageClient.status_code = 404

        with patch("httpx.Client", _FakeStorageClient):
            with self.assertRaises(RuntimeError) as caught:
                DatasetManager._ensure_dataset_files()

        message = str(caught.exception)
        self.assertIn("cleaned_transactions.csv", message)
        self.assertIn("Supabase Storage", message)

    def test_ensure_loaded_retries_after_previous_attempt(self):
        def fake_load(cls):
            cls._ready = True
            cls._raw_df = object()
            cls._clean_df = object()
            cls._rfm_df = object()

        with patch.multiple(
            DatasetManager,
            _ready=False,
            _load_attempted=True,
            _raw_df=None,
            _clean_df=None,
            _rfm_df=None,
        ), patch.object(DatasetManager, "load_dataset", classmethod(fake_load)):
            self.assertTrue(DatasetManager.ensure_loaded())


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
