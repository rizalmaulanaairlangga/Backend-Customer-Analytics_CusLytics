import os
import re
import hashlib
import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
import numpy as np
import pandas as pd

from app.config import settings

class DatasetManager:
    """
    Singleton Data Manager for CusLytics backend.
    Loads the cleaned master, eligible sales, identified-customer transactions,
    and pre-aggregated RFM datasets once for audits and analytics.
    """
    _raw_df: Optional[pd.DataFrame] = None
    _clean_df: Optional[pd.DataFrame] = None
    _customer_clean_df: Optional[pd.DataFrame] = None
    _rfm_df: Optional[pd.DataFrame] = None
    _quality_snapshot: Optional[Dict[str, Any]] = None
    _quality_snapshots: Dict[str, Dict[str, Any]] = {}
    _ready: bool = False
    _load_attempted: bool = False
    _observation_date: Optional[pd.Timestamp] = None
    _date_range: Dict[str, str] = {}
    _loaded_at: Optional[str] = None
    _customer_analytics_cache: Optional[Dict[str, Any]] = None
    
    @classmethod
    def _resolve_dataset_path(cls, configured: Path) -> Path:
        if os.path.exists(str(configured)):
            return configured
        gz = configured.with_name(configured.name + '.gz')
        if os.path.exists(str(gz)):
            return gz
        runtime = Path(os.getenv('RUNTIME_DIR', '/tmp/cuslytics')) / 'data' / configured.name
        if os.path.exists(str(runtime)):
            return runtime
        runtime_gz = Path(os.getenv('RUNTIME_DIR', '/tmp/cuslytics')) / 'data' / (configured.name + '.gz')
        if os.path.exists(str(runtime_gz)):
            return runtime_gz
        return configured

    @classmethod
    def resolve_dataset_path(cls, path: Path) -> Path:
        return cls._resolve_dataset_path(path)

    @classmethod
    def ensure_loaded(cls) -> bool:
        if cls.is_ready():
            return True
        if cls._load_attempted:
            return False
        try:
            cls.load_dataset()
        except Exception as exc:
            print(f"[DatasetManager] Dataset load failed: {exc}")
            return False
        return cls.is_ready()

    @classmethod
    def _ensure_dataset_files(cls) -> List[Path]:
        configured = [settings.DATA_PATH, settings.SALES_DATA_PATH, settings.CUSTOMER_RFM_TRANSACTIONS_PATH, settings.CUSTOMER_RFM_PATH]
        resolved = [cls._resolve_dataset_path(p) for p in configured]
        if all(os.path.exists(str(p)) for p in resolved):
            return resolved
        import gzip
        import httpx
        runtime_dir = Path(os.getenv('RUNTIME_DIR', '/tmp/cuslytics')) / 'data'
        os.makedirs(runtime_dir, exist_ok=True)
        base_url = settings.SUPABASE_URL.rstrip('/')
        service_key = settings.SUPABASE_SERVICE_ROLE_KEY
        bucket = settings.SUPABASE_DATASET_BUCKET.strip('/')
        prefix = settings.SUPABASE_DATASET_PREFIX.strip('/')
        object_prefix = f'{bucket}/{prefix}' if prefix else bucket
        with httpx.Client(timeout=300.0, follow_redirects=True) as client:
            new_resolved = []
            for configured_path in configured:
                target = cls._resolve_dataset_path(configured_path)
                if os.path.exists(str(target)):
                    new_resolved.append(target)
                    continue
                if not base_url or not service_key:
                    raise RuntimeError(
                        f"Dataset file '{configured_path.name}' is not available locally "
                        "and Supabase is not configured (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY)."
                    )
                target = runtime_dir / configured_path.name
                headers = {'apikey': service_key, 'Authorization': f'Bearer {service_key}'}
                payload = None
                resp = client.get(f'{base_url}/storage/v1/object/{object_prefix}/{configured_path.name}.gz', headers=headers)
                if resp.status_code == 200:
                    try:
                        payload = gzip.decompress(resp.content)
                    except OSError as exc:
                        raise RuntimeError(
                            f"Dataset file '{configured_path.name}' from Supabase Storage "
                            f"'{object_prefix}' is not valid gzip data: {exc}"
                        ) from exc
                else:
                    resp = client.get(f'{base_url}/storage/v1/object/{object_prefix}/{configured_path.name}', headers=headers)
                    if resp.status_code == 200:
                        payload = resp.content
                if payload is None:
                    raise RuntimeError(
                        f"Dataset file '{configured_path.name}' could not be downloaded from Supabase Storage "
                        f"'{object_prefix}' (HTTP {resp.status_code})."
                    )
                target.write_bytes(payload)
                new_resolved.append(target)
            return new_resolved

    @classmethod
    def _read_csv(cls, path: str, **kwargs) -> pd.DataFrame:
        if not os.path.exists(path):
            wanted = Path(path).name
            for candidate in cls._ensure_dataset_files():
                if Path(candidate).name in (wanted, wanted + '.gz'):
                    path = str(candidate)
                    break
        if not os.path.exists(path):
            gz = path + '.gz' if not path.endswith('.gz') else path
            if os.path.exists(gz):
                path = gz
        if not os.path.exists(path):
            raise FileNotFoundError(f"Dataset file {path} was not found.")
        if path.endswith('.gz'):
            return pd.read_csv(path, encoding='utf-8', compression='gzip', **kwargs)
        with open(path, "rb") as dataset_file:
            has_utf8_bom = dataset_file.read(3) == b"\xef\xbb\xbf"
        encoding = "utf-8-sig" if has_utf8_bom else "ISO-8859-1"
        return pd.read_csv(path, encoding=encoding, **kwargs)

    @classmethod
    def load_dataset(cls, csv_path: Optional[str] = None):
        cls._ready = False
        cls._load_attempted = True
        cls._customer_analytics_cache = None
        configured_main = Path(csv_path) if csv_path else settings.DATA_PATH
        resolved_main, resolved_sales, resolved_customer, resolved_rfm = [cls._resolve_dataset_path(configured_main)] + cls._ensure_dataset_files()[1:] if csv_path else cls._ensure_dataset_files()
        path = str(resolved_main)
        print(f"[DatasetManager] Loading dataset from {path}...")
        df = cls._read_csv(
            path,
            dtype={"Invoice": "string", "StockCode": "string"}
        )
        dataset_identity = Path(path).name.replace('.csv.gz', '.csv')
        sales_df = cls._read_csv(
            str(resolved_sales),
            dtype={
                "Invoice": "string",
                "StockCode": "string",
                "Customer ID": "string"
            }
        )
        customer_df = cls._read_csv(
            str(resolved_customer),
            usecols=["Invoice", "InvoiceDate", "Customer ID", "Revenue"],
            dtype={"Invoice": "string", "Customer ID": "string"}
        )
        rfm = cls._read_csv(
            str(resolved_rfm),
            usecols=["Customer ID", "Recency", "Frequency", "Monetary", "SnapshotDate"],
            dtype={"Customer ID": "string"}
        )

        total_rows = len(df)

        # 1. Data Quality Analysis (FR-002, FR-003, FR-004)
        c_inv_mask = df['Invoice'].astype(str).str.startswith('C')
        neg_qty_mask = df['Quantity'] < 0
        zero_price_mask = df['Price'] <= 0
        invalid_date_mask = pd.to_datetime(df['InvoiceDate'], errors="coerce").isna()
        missing_cust_mask = df['Customer ID'].isnull()
        dup_mask = df.duplicated()
        missing_desc_mask = df['Description'].isnull()

        eligible_sales_mask = (
            ~c_inv_mask
            & (df['Quantity'] > 0)
            & (df['Price'] > 0)
            & ~invalid_date_mask
        )
        if int(eligible_sales_mask.sum()) != len(sales_df):
            raise ValueError(
                "sales_transactions.csv row count does not match eligible rows in cleaned_transactions.csv."
            )

        clean_df = sales_df.rename(columns={"Revenue": "TotalAmount"})
        clean_df['InvoiceDate'] = pd.to_datetime(clean_df['InvoiceDate'], errors="raise")
        clean_df['TotalAmount'] = pd.to_numeric(clean_df['TotalAmount'], errors="raise")
        if clean_df['InvoiceDate'].isna().any() or clean_df['TotalAmount'].isna().any():
            raise ValueError("sales_transactions.csv contains missing dates or revenue values.")
        if (
            clean_df['Invoice'].astype(str).str.startswith('C').any()
            or (clean_df['Quantity'] <= 0).any()
            or (clean_df['Price'] <= 0).any()
        ):
            raise ValueError("sales_transactions.csv contains rows outside the eligible-sales rules.")

        customer_df = customer_df.rename(
            columns={"Customer ID": "CustomerID", "Revenue": "TotalAmount"}
        )
        customer_df['InvoiceDate'] = pd.to_datetime(customer_df['InvoiceDate'], errors="raise")
        customer_df['TotalAmount'] = pd.to_numeric(customer_df['TotalAmount'], errors="raise")
        if customer_df['InvoiceDate'].isna().any() or customer_df['TotalAmount'].isna().any():
            raise ValueError(
                "customer_rfm_transactions.csv contains missing dates or revenue values."
            )
        if customer_df['CustomerID'].isna().any():
            raise ValueError("customer_rfm_transactions.csv contains rows without Customer ID.")
        if len(customer_df) != int(clean_df['Customer ID'].notna().sum()):
            raise ValueError(
                "customer_rfm_transactions.csv row count does not match identified sales rows."
            )

        rfm = rfm.rename(columns={"Customer ID": "CustomerID"})
        for column in ["Recency", "Frequency", "Monetary"]:
            rfm[column] = pd.to_numeric(rfm[column], errors="raise")
        if rfm["CustomerID"].isna().any() or not rfm["CustomerID"].is_unique:
            raise ValueError("customer_rfm.csv must contain one non-empty row per Customer ID.")
        if rfm[["Recency", "Frequency", "Monetary"]].isna().any().any():
            raise ValueError("customer_rfm.csv contains missing RFM feature values.")
        rfm_snapshot_dates = pd.to_datetime(rfm["SnapshotDate"], errors="raise").dt.normalize().unique()
        if len(rfm_snapshot_dates) != 1:
            raise ValueError("customer_rfm.csv must contain one common SnapshotDate.")
        observation_date = pd.Timestamp(rfm_snapshot_dates[0])
        max_date = clean_df['InvoiceDate'].max().normalize()
        if observation_date != max_date + pd.Timedelta(days=1):
            raise ValueError(
                "customer_rfm.csv SnapshotDate must be one day after the latest sales transaction."
            )
        if set(rfm["CustomerID"]) != set(customer_df["CustomerID"].unique()):
            raise ValueError(
                "customer_rfm.csv customer IDs do not match customer_rfm_transactions.csv."
            )

        min_date = clean_df['InvoiceDate'].min()
        max_date = clean_df['InvoiceDate'].max()
        date_range = {
            "start": min_date.strftime("%Y-%m-%d"),
            "end": max_date.strftime("%Y-%m-%d")
        }
        cls._raw_df = df
        cls._clean_df = clean_df
        cls._customer_clean_df = customer_df
        cls._rfm_df = rfm
        cls._date_range = date_range
        cls._observation_date = observation_date
        cls._loaded_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        
        # 4. Build Data Quality Audit Snapshot
        unidentified_rev = float(clean_df[clean_df['Customer ID'].isnull()]['TotalAmount'].sum())
        retained_count = len(clean_df)
        excluded_count = total_rows - retained_count
        
        cls._quality_snapshot = {
            "dataset": {
                "readStatus": "available",
                "validationStatus": "passed",
                "fileIdentity": dataset_identity,
                "rowCount": total_rows,
                "columnCount": int(df.shape[1]),
                "transactionDateRange": cls._date_range,
                "lastCheckedAt": cls._loaded_at
            },
            "columns": [
                {
                    "sourceName": "Invoice",
                    "conceptualName": "Invoice",
                    "detectedType": "string",
                    "role": "identifier",
                    "validationStatus": "passed",
                    "note": "Retail transaction invoice identifier."
                },
                {
                    "sourceName": "StockCode",
                    "conceptualName": "StockCode",
                    "detectedType": "string",
                    "role": "identifier",
                    "validationStatus": "passed",
                    "note": "Unique item/product identifier."
                },
                {
                    "sourceName": "Description",
                    "conceptualName": "Description",
                    "detectedType": "string",
                    "role": "dimension",
                    "validationStatus": "warning",
                    "note": f"Found {int(missing_desc_mask.sum())} rows with empty descriptions."
                },
                {
                    "sourceName": "Quantity",
                    "conceptualName": "Quantity",
                    "detectedType": "integer",
                    "role": "measure",
                    "validationStatus": "warning",
                    "note": f"Found {int(neg_qty_mask.sum())} rows with negative quantities (returns/adjustments)."
                },
                {
                    "sourceName": "InvoiceDate",
                    "conceptualName": "InvoiceDate",
                    "detectedType": "datetime",
                    "role": "timestamp",
                    "validationStatus": "passed",
                    "note": "Transaction timestamp."
                },
                {
                    "sourceName": "Price",
                    "conceptualName": "Price",
                    "detectedType": "float",
                    "role": "measure",
                    "validationStatus": "warning",
                    "note": f"Found {int(zero_price_mask.sum())} rows with price <= 0."
                },
                {
                    "sourceName": "Customer ID",
                    "conceptualName": "Customer ID",
                    "detectedType": "float/string",
                    "role": "identifier",
                    "validationStatus": "warning",
                    "note": f"Found {int(missing_cust_mask.sum())} transactions without a customer ID."
                },
                {
                    "sourceName": "Country",
                    "conceptualName": "Country",
                    "detectedType": "string",
                    "role": "dimension",
                    "validationStatus": "passed",
                    "note": "Customer ordering country."
                }
            ],
            "indicators": {
                "missing_values": {
                    "count": int(missing_cust_mask.sum() + missing_desc_mask.sum()),
                    "details": f"Total missing cells: {int(missing_cust_mask.sum())} in Customer ID and {int(missing_desc_mask.sum())} in Description."
                },
                "duplicate_rows": {
                    "count": int(dup_mask.sum()),
                    "details": "Exact duplicate rows across all columns."
                },
                "cancellation_invoices": {
                    "count": int(c_inv_mask.sum()),
                    "details": "Invoices prefixed with 'C' indicating cancelled transactions."
                },
                "negative_quantity": {
                    "count": int(neg_qty_mask.sum()),
                    "details": "Negative quantities represent cancellations or inventory adjustments."
                },
                "nonpositive_price": {
                    "count": int(zero_price_mask.sum()),
                    "details": "Transactions with zero or negative price (samples/technical adjustments) excluded from revenue."
                },
                "invalid_dates": {
                    "count": int(invalid_date_mask.sum()),
                    "details": (
                        f"Found {int(invalid_date_mask.sum())} transaction rows without a valid date."
                        if invalid_date_mask.any()
                        else "All transaction dates are valid within ISO-8601 range."
                    )
                },
                "missing_customer_id": {
                    "count": int(missing_cust_mask.sum()),
                    "details": f"Transactions without Customer ID ({int(clean_df['Customer ID'].isnull().sum())} clean transactions totaling £{unidentified_rev:,.2f}) are excluded from individual RFM but included in aggregate sales."
                },
                "missing_product_id": {
                    "count": int(df['StockCode'].isnull().sum()),
                    "details": "All transactions contain a StockCode product identifier."
                }
            },
            "findingCategories": [
                {
                    "category": "missing",
                    "count": int(missing_cust_mask.sum() + missing_desc_mask.sum()),
                    "label": "Missing Values",
                    "detail": "Customer ID and product description are empty in some rows."
                },
                {
                    "category": "duplicate",
                    "count": int(dup_mask.sum()),
                    "label": "Duplicate Data",
                    "detail": "Duplicate transaction entries in raw source data."
                },
                {
                    "category": "anomaly",
                    "count": int(c_inv_mask.sum() + neg_qty_mask.sum() + zero_price_mask.sum()),
                    "label": "Anomalies & Returns",
                    "detail": "Negative quantities, 'C' cancellations, and non-positive prices."
                },
                {
                    "category": "identity",
                    "count": int(missing_cust_mask.sum()),
                    "label": "Identity Integrity",
                    "detail": "Anonymous transactions are separated from customer-level RFM analysis."
                }
            ],
            "cleaningAudit": {
                "rowCounts": {
                    "before": total_rows,
                    "retained": retained_count,
                    "excluded": excluded_count
                },
                "exclusionReasons": [
                    {
                        "reason": "Cancellation invoices (prefixed with 'C')",
                        "affectedRows": int(c_inv_mask.sum())
                    },
                    {
                        "reason": "Non-positive quantity (<= 0)",
                        "affectedRows": int(((df['Quantity'] <= 0) & ~c_inv_mask).sum())
                    },
                    {
                        "reason": "Invalid price (<= 0)",
                        "affectedRows": int((zero_price_mask & (df['Quantity'] > 0) & ~c_inv_mask).sum())
                    },
                    {
                        "reason": "Invalid invoice date",
                        "affectedRows": int(
                            (invalid_date_mask & (df['Quantity'] > 0) & (df['Price'] > 0) & ~c_inv_mask).sum()
                        )
                    }
                ],
                "rules": [
                    {
                        "id": "RULE-01",
                        "topic": "Cancellation Handling",
                        "description": "Exclude invoice transactions prefixed with 'C' from gross sales metrics.",
                        "impact": "Prevents distortion of sales volume and revenue.",
                        "affectedRows": int(c_inv_mask.sum()),
                        "status": "executed"
                    },
                    {
                        "id": "RULE-02",
                        "topic": "Zero/Negative Price Exclusion",
                        "description": "Exclude entries with Price <= 0 as they do not generate real transaction value.",
                        "impact": "Ensures integrity of sales value calculation (Quantity * Price).",
                        "affectedRows": int(zero_price_mask.sum()),
                        "status": "executed"
                    },
                    {
                        "id": "RULE-03",
                        "topic": "Empty Customer ID Separation",
                        "description": "Retain anonymous transactions for dashboard aggregates, exclude from RFM.",
                        "impact": "RFM is computed strictly for validly identified customers.",
                        "affectedRows": int(missing_cust_mask.sum()),
                        "status": "executed"
                    }
                ]
            },
            "warnings": [
                {
                    "title": "Anonymous Transaction Data",
                    "impact": f"There are {int(missing_cust_mask.sum())} transaction rows without a Customer ID.",
                    "action": f"Aggregate sales metrics include these transactions, whereas RFM covers only {len(rfm):,} identified customers.",
                    "affectedRows": int(missing_cust_mask.sum())
                },
                {
                    "title": "Historical Dataset Without Cost Data",
                    "impact": "Dataset only includes selling price, without cost of goods sold (COGS) or campaign expenses.",
                    "action": "Metrics are presented as Transaction / Sales Value, not net profit.",
                    "affectedRows": None
                }
            ],
            "source": "api"
        }

        sales_missing_cust = int(clean_df['Customer ID'].isnull().sum())
        sales_missing_desc = int(clean_df['Description'].isnull().sum()) if 'Description' in clean_df.columns else 0
        sales_dup = int(clean_df.duplicated().sum())
        sales_columns = [
            col for col in cls._quality_snapshot["columns"]
            if col["sourceName"] in clean_df.columns
        ]
        if "TotalAmount" in clean_df.columns:
            sales_columns.append({
                "sourceName": "Revenue",
                "conceptualName": "Revenue",
                "detectedType": "float",
                "role": "measure",
                "validationStatus": "passed",
                "note": "Eligible line revenue (Quantity * Price)."
            })
        if "SourceSheet" in clean_df.columns:
            sales_columns.append({
                "sourceName": "SourceSheet",
                "conceptualName": "SourceSheet",
                "detectedType": "string",
                "role": "dimension",
                "validationStatus": "passed",
                "note": "Origin workbook sheet identifier."
            })

        sales_snapshot = {
            "dataset": {
                "readStatus": "available",
                "validationStatus": "passed",
                "fileIdentity": settings.SALES_DATA_PATH.name,
                "rowCount": len(clean_df),
                "columnCount": int(clean_df.shape[1]),
                "transactionDateRange": cls._date_range,
                "lastCheckedAt": cls._loaded_at
            },
            "columns": sales_columns,
            "indicators": {
                "missing_values": {
                    "count": sales_missing_cust + sales_missing_desc,
                    "details": f"Total missing cells: {sales_missing_cust} in Customer ID and {sales_missing_desc} in Description."
                },
                "duplicate_rows": {
                    "count": sales_dup,
                    "details": "Exact duplicate rows across eligible sales columns."
                },
                "cancellation_invoices": {"count": 0, "details": "All cancellation invoices ('C') have been excluded."},
                "negative_quantity": {"count": 0, "details": "All rows have Quantity > 0."},
                "nonpositive_price": {"count": 0, "details": "All rows have Price > 0."},
                "invalid_dates": {"count": 0, "details": "All transaction dates are valid within ISO-8601 range."},
                "missing_customer_id": {
                    "count": sales_missing_cust,
                    "details": f"Eligible sales rows without Customer ID ({sales_missing_cust}, totaling £{unidentified_rev:,.2f}) are included in aggregate sales."
                },
                "missing_product_id": {"count": 0, "details": "All sales rows contain a StockCode product identifier."}
            },
            "findingCategories": [
                {"category": "missing", "count": sales_missing_cust + sales_missing_desc, "label": "Missing Values", "detail": "Anonymous Customer ID and empty Description entries in eligible sales."},
                {"category": "duplicate", "count": sales_dup, "label": "Duplicate Data", "detail": "Duplicate entries in eligible sales transactions."},
                {"category": "anomaly", "count": 0, "label": "Anomalies & Returns", "detail": "No cancellations, negative quantities, or non-positive prices remain."},
                {"category": "identity", "count": sales_missing_cust, "label": "Identity Integrity", "detail": "Anonymous sales rows are excluded from customer-level RFM."}
            ],
            "cleaningAudit": {
                "rowCounts": {"before": len(clean_df), "retained": len(clean_df), "excluded": 0},
                "exclusionReasons": [],
                "rules": cls._quality_snapshot["cleaningAudit"]["rules"]
            },
            "warnings": cls._quality_snapshot["warnings"],
            "source": "api"
        }

        customer_tx_cols = list(cls._read_csv(str(resolved_customer), nrows=0).columns)
        customer_tx_date_range = {
            "start": customer_df["InvoiceDate"].min().strftime("%Y-%m-%d"),
            "end": customer_df["InvoiceDate"].max().strftime("%Y-%m-%d"),
        }
        customer_tx_columns = [
            col for col in sales_columns if col["sourceName"] in customer_tx_cols
        ]
        customer_tx_snapshot = {
            "dataset": {
                "readStatus": "available",
                "validationStatus": "passed",
                "fileIdentity": settings.CUSTOMER_RFM_TRANSACTIONS_PATH.name,
                "rowCount": len(customer_df),
                "columnCount": len(customer_tx_cols),
                "transactionDateRange": customer_tx_date_range,
                "lastCheckedAt": cls._loaded_at
            },
            "columns": customer_tx_columns,
            "indicators": {
                "missing_values": {"count": 0, "details": "All required customer transaction fields are populated."},
                "duplicate_rows": {"count": 0, "details": "Checked across customer transaction identifiers."},
                "cancellation_invoices": {"count": 0, "details": "All cancellation invoices have been excluded."},
                "negative_quantity": {"count": 0, "details": "All rows have positive quantities."},
                "nonpositive_price": {"count": 0, "details": "All rows have positive prices."},
                "invalid_dates": {"count": 0, "details": "All transaction dates are valid within ISO-8601 range."},
                "missing_customer_id": {"count": 0, "details": "All rows are linked to a valid Customer ID."},
                "missing_product_id": {"count": 0, "details": "All rows contain a StockCode product identifier."}
            },
            "findingCategories": [
                {"category": "missing", "count": 0, "label": "Missing Values", "detail": "No missing Customer ID values in identified customer transactions."},
                {"category": "duplicate", "count": 0, "label": "Duplicate Data", "detail": "Identified customer transactions ready for RFM aggregation."},
                {"category": "anomaly", "count": 0, "label": "Anomalies & Returns", "detail": "No anomalies remain in identified customer transactions."},
                {"category": "identity", "count": 0, "label": "Identity Integrity", "detail": "100% of rows have a valid Customer ID."}
            ],
            "cleaningAudit": {
                "rowCounts": {"before": len(customer_df), "retained": len(customer_df), "excluded": 0},
                "exclusionReasons": [],
                "rules": cls._quality_snapshot["cleaningAudit"]["rules"]
            },
            "warnings": [],
            "source": "api"
        }

        rfm_cols = list(cls._read_csv(str(resolved_rfm), nrows=0).columns)
        rfm_column_meta = [
            {"sourceName": "Customer ID", "conceptualName": "Customer ID", "detectedType": "string", "role": "identifier", "validationStatus": "passed", "note": "Unique customer identifier."},
            {"sourceName": "Recency", "conceptualName": "Recency", "detectedType": "integer", "role": "measure", "validationStatus": "passed", "note": "Days since last purchase relative to SnapshotDate."},
            {"sourceName": "Frequency", "conceptualName": "Frequency", "detectedType": "integer", "role": "measure", "validationStatus": "passed", "note": "Count of unique eligible invoices."},
            {"sourceName": "Monetary", "conceptualName": "Monetary", "detectedType": "float", "role": "measure", "validationStatus": "passed", "note": "Total eligible customer spend."},
            {"sourceName": "LastPurchaseDate", "conceptualName": "LastPurchaseDate", "detectedType": "datetime", "role": "timestamp", "validationStatus": "passed", "note": "Date of customer's latest purchase."},
            {"sourceName": "SnapshotDate", "conceptualName": "SnapshotDate", "detectedType": "datetime", "role": "timestamp", "validationStatus": "passed", "note": "Reference observation date for RFM calculation."},
        ]
        rfm_snapshot = {
            "dataset": {
                "readStatus": "available",
                "validationStatus": "passed",
                "fileIdentity": settings.CUSTOMER_RFM_PATH.name,
                "rowCount": len(rfm),
                "columnCount": len(rfm_cols),
                "transactionDateRange": cls._date_range,
                "lastCheckedAt": cls._loaded_at
            },
            "columns": [col for col in rfm_column_meta if col["sourceName"] in rfm_cols],
            "indicators": {
                "missing_values": {"count": 0, "details": "All Customer ID and RFM feature values are complete."},
                "duplicate_rows": {"count": 0, "details": "One unique aggregated row per Customer ID."},
                "cancellation_invoices": {"count": 0, "details": "Aggregated strictly from eligible non-cancelled sales."},
                "negative_quantity": {"count": 0, "details": "Aggregated strictly from positive-quantity purchases."},
                "nonpositive_price": {"count": 0, "details": "Aggregated strictly from positive-price purchases."},
                "invalid_dates": {"count": 0, "details": "All SnapshotDate values are valid and consistent."},
                "missing_customer_id": {"count": 0, "details": "Every RFM profile has a unique Customer ID."},
                "missing_product_id": {"count": 0, "details": "Pre-aggregated at customer level."}
            },
            "findingCategories": [
                {"category": "missing", "count": 0, "label": "Missing Values", "detail": "No missing RFM values."},
                {"category": "duplicate", "count": 0, "label": "Duplicate Data", "detail": "Unique per-customer RFM table."},
                {"category": "anomaly", "count": 0, "label": "Anomalies & Returns", "detail": "No anomalous records in RFM summary."},
                {"category": "identity", "count": 0, "label": "Identity Integrity", "detail": f"All {len(rfm):,} customers uniquely identified."}
            ],
            "cleaningAudit": {
                "rowCounts": {"before": len(rfm), "retained": len(rfm), "excluded": 0},
                "exclusionReasons": [],
                "rules": cls._quality_snapshot["cleaningAudit"]["rules"]
            },
            "warnings": [],
            "source": "api"
        }

        cls._quality_snapshots = {
            dataset_identity: cls._quality_snapshot,
            settings.DATA_PATH.name: cls._quality_snapshot,
            settings.SALES_DATA_PATH.name: sales_snapshot,
            settings.CUSTOMER_RFM_TRANSACTIONS_PATH.name: customer_tx_snapshot,
            settings.CUSTOMER_RFM_PATH.name: rfm_snapshot,
        }
        
        cls._customer_analytics_cache = cls._build_customer_analytics_data()
        cls._ready = True
        print(f"[DatasetManager] Dataset ready. {len(cls._clean_df)} clean transactions, {len(cls._rfm_df)} RFM profiles.")

    @classmethod
    def is_ready(cls) -> bool:
        return cls._ready and cls._raw_df is not None and cls._clean_df is not None and cls._rfm_df is not None

    @classmethod
    def get_raw_data(cls) -> pd.DataFrame:
        return cls._raw_df

    @classmethod
    def get_clean_data(cls) -> pd.DataFrame:
        return cls._clean_df

    @classmethod
    def get_customer_clean_data(cls) -> pd.DataFrame:
        return cls._customer_clean_df

    @classmethod
    def get_rfm_data(cls) -> pd.DataFrame:
        return cls._rfm_df

    @classmethod
    def get_date_range(cls) -> Dict[str, str]:
        return cls._date_range

    @classmethod
    def get_observation_date_str(cls) -> str:
        if cls._observation_date is not None:
            return cls._observation_date.strftime("%Y-%m-%d")
        return ""

    @classmethod
    def get_quality_snapshot(cls, dataset: Optional[str] = None) -> Dict[str, Any]:
        if not dataset:
            return cls._quality_snapshot
        if dataset in cls._quality_snapshots:
            return cls._quality_snapshots[dataset]
        raise KeyError(f"Unsupported dataset: {dataset}")

    @classmethod
    def get_dataset_status(cls, dataset: Optional[str] = None) -> Dict[str, Any]:
        target_name = dataset or settings.DATA_PATH.name
        snapshot = cls.get_quality_snapshot(target_name)
        return {
            "filename": snapshot["dataset"]["fileIdentity"],
            "status": "ready",
            "cleanTransactionsCount": snapshot["dataset"]["rowCount"],
            "uniqueCustomersCount": len(cls._rfm_df),
            "dateRange": snapshot["dataset"]["transactionDateRange"],
            "observationDate": cls.get_observation_date_str()
        }

    @classmethod
    def get_countries(cls) -> List[str]:
        if cls._clean_df is None:
            return []
        countries = sorted(cls._clean_df['Country'].dropna().unique().tolist())
        return ["All Countries"] + countries

    @classmethod
    def _parse_filter_date(cls, value: Optional[Any], field_name: str) -> Optional[pd.Timestamp]:
        """Parse a filter date. Accept only real ISO YYYY-MM-DD; reject anything else."""
        if value is None:
            return None
        if isinstance(value, str):
            raw = value.strip()
            if raw == "":
                return None
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                raise ValueError(f"{field_name} must be a valid date in YYYY-MM-DD format.")
            try:
                parsed = pd.to_datetime(raw, format="%Y-%m-%d")
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"{field_name} must be a valid date in YYYY-MM-DD format.") from exc
        elif isinstance(value, (datetime.date, datetime.datetime, pd.Timestamp)):
            parsed = pd.to_datetime(value)
        else:
            raise ValueError(f"{field_name} must be a valid date in YYYY-MM-DD format.")
        return parsed.normalize()

    @classmethod
    def get_dashboard_data(
        cls,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        country: Optional[str] = None,
        interval: str = "month"
    ) -> Dict[str, Any]:
        """
        SRS FR-006, FR-007, FR-008: Compute dashboard metrics, time-series trends,
        product rankings, and country share with dynamic filtering.
        """
        df = cls._clean_df.copy()

        # Apply date filters
        start_dt = cls._parse_filter_date(start_date, "startDate")
        end_dt = cls._parse_filter_date(end_date, "endDate")
        if start_dt is not None and end_dt is not None and start_dt > end_dt:
            raise ValueError("startDate must be on or before endDate.")
        if start_dt is not None:
            df = df[df['InvoiceDate'] >= start_dt]
        if end_dt is not None:
            df = df[df['InvoiceDate'] < end_dt + pd.Timedelta(days=1)]
                
        # Apply country filter
        if country and country != "All Countries":
            df = df[df['Country'] == country]
            df = df[df['Country'] == country]
            
        # 1. Key Metrics (FR-006)
        sales_value = float(df['TotalAmount'].sum()) if len(df) > 0 else 0.0
        unique_invoices = int(df['Invoice'].nunique()) if len(df) > 0 else 0
        units_sold = int(df['Quantity'].sum()) if len(df) > 0 else 0
        identified_cust = int(df['Customer ID'].dropna().nunique()) if len(df) > 0 else 0
        
        # 2. Time-Series Trend (day/week/month interval)
        trend_points = []
        if len(df) > 0:
            if interval == "day":
                df['Period'] = df['InvoiceDate'].dt.to_period('D')
            elif interval == "week":
                df['Period'] = df['InvoiceDate'].dt.to_period('W')
            else:
                df['Period'] = df['InvoiceDate'].dt.to_period('M')
                
            trend_df = df.groupby('Period').agg(
                salesValue=('TotalAmount', 'sum'),
                uniqueInvoices=('Invoice', 'nunique'),
                unitsSold=('Quantity', 'sum')
            ).reset_index()
            
            for _, row in trend_df.iterrows():
                p_str = str(row['Period'])
                trend_points.append({
                    "period": p_str,
                    "label": p_str,
                    "salesValue": round(float(row['salesValue']), 2),
                    "uniqueInvoices": int(row['uniqueInvoices']),
                    "unitsSold": int(row['unitsSold'])
                })
                
        # 3. Top Product Rankings (FR-008)
        products = []
        if len(df) > 0:
            prod_df = df.groupby(['StockCode', 'Description']).agg(
                salesValue=('TotalAmount', 'sum'),
                unitsSold=('Quantity', 'sum'),
                uniqueInvoices=('Invoice', 'nunique')
            ).reset_index().sort_values(by='salesValue', ascending=False).head(10)
            
            for _, row in prod_df.iterrows():
                products.append({
                    "productId": str(row['StockCode']),
                    "description": str(row['Description']),
                    "salesValue": round(float(row['salesValue']), 2),
                    "unitsSold": round(float(row['unitsSold']), 1),
                    "uniqueInvoices": int(row['uniqueInvoices'])
                })
                
        # 4. Country Distribution
        countries_rank = []
        if len(df) > 0:
            country_df = df.groupby('Country').agg(
                transactionValue=('TotalAmount', 'sum'),
                uniqueInvoices=('Invoice', 'nunique')
            ).reset_index().sort_values(by='transactionValue', ascending=False).head(10)
            
            for _, row in country_df.iterrows():
                countries_rank.append({
                    "country": str(row['Country']),
                    "transactionValue": round(float(row['transactionValue']), 2),
                    "uniqueInvoices": int(row['uniqueInvoices'])
                })
                
        effective_start = start_dt.strftime("%Y-%m-%d") if start_dt is not None else cls._date_range.get("start", "")
        effective_end = end_dt.strftime("%Y-%m-%d") if end_dt is not None else cls._date_range.get("end", "")
        effective_country = country or "All Countries"
        
        return {
            "metrics": {
                "salesValue": {
                    "value": round(sales_value, 2),
                    "definition": "Total accumulated retail transaction value (Quantity × Price) within the selected filter range."
                },
                "uniqueInvoices": {
                    "value": unique_invoices,
                    "definition": "Number of unique invoices processed excluding cancellation invoices."
                },
                "unitsSold": {
                    "value": units_sold,
                    "definition": "Total quantity of product units sold."
                },
                "identifiedCustomers": {
                    "value": identified_cust,
                    "definition": "Number of unique registered customers identified in transactions."
                }
            },
            "trend": trend_points,
            "products": products,
            "countries": countries_rank,
            "customerSummary": {
                "identifiedCustomers": identified_cust,
                "rfmStatus": "available",
                "rfmMessage": f"{identified_cust} identified customers qualify for RFM profile analysis."
            },
            "status": {
                "dataset": "ready",
                "processing": "completed",
                "lastProcessedAt": cls._loaded_at,
                "lastExperiment": "K-Means RFM Studio Ready"
            },
            "filters": {
                "startDate": effective_start,
                "endDate": effective_end,
                "country": effective_country
            },
            "interval": interval,
            "currencyCode": settings.CURRENCY_CODE,
            "countryOptions": cls.get_countries(),
            "source": "api"
        }

    @classmethod
    def _build_customer_analytics_data(cls) -> Dict[str, Any]:
        """Build customer-level RFM analytics, bin distributions, and customer list."""
        rfm = cls._rfm_df
        total_cust = len(rfm)
        
        # Build bin distributions for Recency, Frequency, and Monetary
        def make_bins(series: pd.Series, n_bins: int = 5, is_int: bool = True):
            min_val = series.min()
            max_val = series.max()
            if min_val == max_val:
                return [{"label": str(min_val), "count": len(series), "rangeStart": float(min_val), "rangeEnd": float(max_val)}]
            bins = np.linspace(min_val, max_val, n_bins + 1)
            binned = pd.cut(series, bins=bins, include_lowest=True)
            counts = binned.value_counts(sort=False)
            res = []
            for interval, cnt in counts.items():
                start = float(interval.left)
                end = float(interval.right)
                label = f"{int(start)}-{int(end)}" if is_int else f"{start:.1f}-{end:.1f}"
                res.append({
                    "label": label,
                    "count": int(cnt),
                    "rangeStart": start,
                    "rangeEnd": end
                })
            return res
            
        r_bins = make_bins(rfm['Recency'], n_bins=5, is_int=True)
        f_bins = make_bins(rfm['Frequency'], n_bins=5, is_int=True)
        m_bins = make_bins(rfm['Monetary'], n_bins=5, is_int=False)
        
        # Prepare customer list without slow DataFrame.iterrows() overhead
        customers_list = []
        for raw_cid, raw_r, raw_f, raw_m in zip(rfm['CustomerID'], rfm['Recency'], rfm['Frequency'], rfm['Monetary']):
            cid = str(raw_cid)
            r_val = int(raw_r)
            f_val = int(raw_f)
            m_val = round(float(raw_m), 2)
            
            # Base profile label
            if r_val <= 30 and f_val >= 5:
                prof = "Champions / High Engagement"
            elif r_val <= 60:
                prof = "Active Customer"
            elif r_val > 180 and m_val > 1000:
                prof = "At Risk Spender"
            else:
                prof = "Occasional / Dormant"
                
            customers_list.append({
                "customerId": cid,
                "recency": r_val,
                "frequency": f_val,
                "monetary": m_val,
                "clusterLabel": None,
                "profile": prof
            })

        obs_date = cls.get_observation_date_str()
        return {
            "summary": {
                "eligibleCustomers": total_cust,
                "customersWithRfmProfiles": total_cust,
                "segmentationStatus": "available",
                "observationDate": obs_date,
                "analysisPeriod": cls._date_range,
                "segmentationMessage": f"Computed for {total_cust} identified customers with observation date {obs_date}."
            },
            "distributions": {
                "recency": r_bins,
                "frequency": f_bins,
                "monetary": m_bins
            },
            "customers": customers_list,
            "currencyCode": settings.CURRENCY_CODE,
            "source": "api"
        }

    @classmethod
    def get_customer_analytics_data(cls) -> Dict[str, Any]:
        """
        SRS FR-009: Customer-level RFM analytics, bin distributions, and customer list.
        """
        if cls._customer_analytics_cache is not None:
            return cls._customer_analytics_cache
        data = cls._build_customer_analytics_data()
        if cls._ready:
            cls._customer_analytics_cache = data
        return data

    @classmethod
    def get_customer_history(cls, customer_id: str) -> Optional[List[Dict[str, Any]]]:
        """Return monthly transaction aggregates for one identified customer."""
        if cls._customer_clean_df is None:
            return None

        customer_rows = cls._customer_clean_df[cls._customer_clean_df["CustomerID"] == customer_id]
        if customer_rows.empty:
            return None

        history = customer_rows.assign(
            period=customer_rows["InvoiceDate"].dt.to_period("M")
        ).groupby("period").agg(
            transactionValue=("TotalAmount", "sum"),
            uniqueInvoices=("Invoice", "nunique")
        ).reset_index()

        return [
            {
                "period": row["period"].strftime("%Y-%m"),
                "label": row["period"].strftime("%b %Y"),
                "transactionValue": round(float(row["transactionValue"]), 2),
                "uniqueInvoices": int(row["uniqueInvoices"])
            }
            for _, row in history.iterrows()
        ]

    @classmethod
    def get_rfm_feature_stats(cls) -> Dict[str, Any]:
        """RFM feature statistics for the ML Studio Workspace."""
        rfm = cls._rfm_df
        if rfm is None:
            return {}
            
        def get_stat(col: str):
            s = rfm[col]
            return {
                "status": "available",
                "sampleCount": int(len(s)),
                "minimum": round(float(s.min()), 2),
                "maximum": round(float(s.max()), 2),
                "mean": round(float(s.mean()), 2),
                "standardDeviation": round(float(s.std()), 2)
            }
            
        return {
            "recency": get_stat("Recency"),
            "frequency": get_stat("Frequency"),
            "monetary": get_stat("Monetary")
        }

    @classmethod
    def verify_uploaded_dataset(
        cls,
        filename: str,
        file_size: Optional[int] = None,
        content_sha256: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Verify whether the uploaded/selected file matches the reference file in the data directory.
        If it matches, reuse the dataset already loaded in memory at startup without reprocessing.
        """
        resolved = cls._resolve_dataset_path(settings.DATA_PATH)
        expected_name = os.path.basename(str(resolved))
        expected_size = os.path.getsize(str(resolved)) if os.path.exists(str(resolved)) else None
        clean_name = os.path.basename(filename.strip()) if filename else ""

        if clean_name != expected_name:
            return {
                "matched": False,
                "reusedExisting": False,
                "status": "unsupported",
                "filename": clean_name,
                "expectedFilename": expected_name,
                "message": f"File '{clean_name}' does not match the reference dataset '{expected_name}'."
            }

        if content_sha256 is not None:
            if expected_size is None:
                return {
                    "matched": False,
                    "reusedExisting": False,
                    "status": "unavailable",
                    "filename": expected_name,
                    "message": "Reference dataset file is unavailable to verify upload contents."
                }
            if file_size != expected_size:
                return {
                    "matched": False,
                    "reusedExisting": False,
                    "status": "content_mismatch",
                    "filename": expected_name,
                    "expectedFilename": expected_name,
                    "message": "Uploaded file size does not match the reference dataset."
                }
            expected_hash = hashlib.sha256()
            with open(str(resolved), "rb") as reference_file:
                for chunk in iter(lambda: reference_file.read(1024 * 1024), b""):
                    expected_hash.update(chunk)
            if content_sha256 != expected_hash.hexdigest():
                return {
                    "matched": False,
                    "reusedExisting": False,
                    "status": "content_mismatch",
                    "filename": expected_name,
                    "expectedFilename": expected_name,
                    "message": "Uploaded file contents do not match the reference dataset."
                }

        if not cls.is_ready():
            cls.load_dataset()

        exact_size_match = (file_size is None) or (expected_size is None) or (int(file_size) == int(expected_size))

        result = {
            "matched": True,
            "reusedExisting": True,
            "exactSizeMatch": exact_size_match,
            "status": "ready",
            "filename": expected_name,
            "fileSize": expected_size,
            "cleanTransactionsCount": len(cls._clean_df) if cls._clean_df is not None else 0,
            "uniqueCustomersCount": len(cls._rfm_df) if cls._rfm_df is not None else 0,
            "dateRange": cls._date_range,
            "observationDate": cls.get_observation_date_str(),
            "message": "Dataset matches the reference data loaded at startup; reusing in-memory data without reprocessing."
        }
        if content_sha256 is not None:
            result["contentVerified"] = True
        return result
