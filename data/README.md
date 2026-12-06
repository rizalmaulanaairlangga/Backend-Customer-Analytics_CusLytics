# Dataset files

File yang dipakai backend saat startup (empat dataset):

- `cleaned_transactions.csv` — data transaksi bersih (audit data quality).
- `sales_transactions.csv` — transaksi penjualan eligible (analytics & report).
- `customer_rfm_transactions.csv` — transaksi customer teridentifikasi (history/temporal).
- `customer_rfm.csv` — fitur RFM agregat per customer (K-Means/analytics).

## Production (Vercel)

Dataset disimpan di **Supabase Storage** bucket private `datasets` dengan prefix `v1/`:

- `v1/cleaned_transactions.csv.gz`
- `v1/sales_transactions.csv.gz`
- `v1/customer_rfm_transactions.csv.gz`
- `v1/customer_rfm.csv.gz`

Saat startup, backend mengunduh file yang belum ada di cache `/tmp/cuslytics/data` menggunakan service role key (hanya di server), lalu mendekompresinya. File yang sudah ada di cache dipakai ulang tanpa diunduh ulang.

## Development lokal

Untuk pengembangan lokal, letakkan file `.csv` (atau `.csv.gz`) langsung di folder ini — loader memprioritaskan file lokal dan tidak membutuhkan koneksi Supabase untuk dataset. File dataset di folder ini **tidak dilacak Git** (lihat `.gitignore`); dapatkan dari pemilik data/project atau unduh dari Supabase Storage dengan kredensial service role.

`cleaning_log.xlsx` bersifat dokumentasi dan tidak dibaca saat startup.
