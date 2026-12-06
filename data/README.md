# Dataset files

File CSV yang dipakai backend (folder data/):

- cleaned_transactions.csv ? data transaksi bersih (audit data quality).
- sales_transactions.csv ? transaksi penjualan eligible (analytics & report).
- customer_rfm_transactions.csv ? transaksi customer teridentifikasi (history/temporal).
- customer_rfm.csv ? fitur RFM agregat per customer (K-Means/analytics).

File CSV dilacak dengan Git LFS karena ukurannya besar. Setelah clone, jalankan git lfs pull bila file belum terunduh penuh.
