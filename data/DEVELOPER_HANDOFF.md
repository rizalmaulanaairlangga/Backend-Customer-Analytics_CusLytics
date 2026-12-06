# CusLytics – Cleaned Data Handoff

## Files

- `cleaned_transactions.csv` — deduplicated master dataset. Retains returns, cancellation invoices, missing Customer IDs, and unusual values for traceability.
- `sales_transactions.csv` — eligible positive sales rows for sales analytics.
- `customer_rfm_transactions.csv` — eligible positive sales rows with a non-missing Customer ID; source rows for customer RFM.
- `customer_rfm.csv` — one row per customer with pre-aggregated RFM features for customer analytics / K-Means input.
- `cleaning_log.xlsx` — row counts, cleaning rules, and per-source-sheet duplicate counts.
- `README.txt` — short package overview.

All transaction datasets include `SourceSheet` to identify the source worksheet.

## Column definitions

### Transaction files

- `Invoice`: invoice identifier, retained as text. Values beginning with `C` identify cancellation invoices.
- `StockCode`: product code, text.
- `Description`: product description; missing values remain blank.
- `Quantity`: numeric quantity. Negative quantities are retained in the master as return/correction indicators.
- `InvoiceDate`: standardized timestamp `YYYY-MM-DD HH:MM:SS`.
- `Price`: numeric unit price from source.
- `Customer ID`: customer identifier normalized to integer-like text; blank when missing.
- `Country`: country text, trimmed.
- `Revenue`: present in sales/RFM transaction files; calculated as `Quantity * Price`.
- `SourceSheet`: original worksheet name.

### Customer RFM file

- `Customer ID`: customer identifier.
- `Recency`: days between the snapshot date and the customer's last eligible purchase date.
- `Frequency`: count of distinct invoice identifiers for the customer in eligible sales rows.
- `Monetary`: sum of `Quantity * Price` across eligible sales rows for the customer.
- `LastPurchaseDate`: latest eligible purchase timestamp.
- `SnapshotDate`: common snapshot date, one calendar day after the latest eligible transaction date in the eligible sales data.

## Dataset inclusion rules

- Master: all rows after exact duplicate removal; no returns/cancellations removed.
- Sales: invoice does not start with `C`, `Quantity > 0`, `Price > 0`, and valid `InvoiceDate`. Customer ID may be blank.
- Customer RFM transactions: same as Sales plus non-blank Customer ID.
- Customer RFM: aggregated from Customer RFM transactions.

## Important implementation notes

- Exact duplicate removal is based on equality across all eight original source columns, across both worksheets.
- No missing values were imputed and no outliers were removed.
- The source does not provide a unique transaction-line ID.
- `Frequency` is distinct invoices, not number of product lines.
- The RFM table is already aggregated. Do not aggregate it a second time before displaying customer-level RFM metrics.
- For K-Means, the usual numeric input columns are `Recency`, `Frequency`, and `Monetary`; apply scaling/transformations in the backend pipeline as agreed by the ML team. The delivered values are not standardized.
- `Monetary` uses the source `Price` units; the source has no explicit currency column in the provided sheet.
