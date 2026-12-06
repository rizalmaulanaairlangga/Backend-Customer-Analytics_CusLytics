# CusLytics Backend

Backend FastAPI untuk CusLytics (dataset UCI Online Retail II). Menyediakan API data quality, analytics, customer RFM, ML Studio (K-Means), evaluasi model, action center, dan export report. Penyimpanan eksperimen memakai **Supabase (Postgres)** dan akses aplikasi dibatasi ke **Guest Session**.

## Fitur utama
- Load dataset referensi (CSV) saat startup.
- Guest session (akun tamu sementara, berlaku 12 jam). Semua endpoint data/ML butuh Bearer token guest.
- Eksperimen K-Means + evaluasi + rekomendasi disimpan per guest di Supabase (bukan file JSON lokal).
- Cron keep-alive + cleanup guest expired (dipanggil oleh Vercel Cron).

## Struktur penyimpanan (Supabase)
Tabel: guest_users, guest_sessions, experiments, evaluations, 
ecommendations, keep_alive.
- Relasi experiment/evaluation/recommendation ke guest_users dengan ON DELETE CASCADE.
- Guest expired/revoked dibersihkan oleh fungsi public.cleanup_expired_guests() (juga dijadwalkan pg_cron) sehingga akun tamu + seluruh percobaannya terhapus.

## Menjalankan lokal
`ash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
# isi .env (lihat .env.example), pastikan .env tidak di-commit
uvicorn app.main:app --reload --port 8000
`

## Dataset: lokal vs production
- **Lokal (development):** loader membaca `.csv` (atau `.csv.gz`) dari folder `data/` project. Development lokal tidak bergantung pada koneksi Supabase untuk dataset. File di `data/` tidak dilacak Git.
- **Production (Vercel):** dataset disimpan di **Supabase Storage** bucket private `datasets`, prefix `v1/`, berisi `cleaned_transactions.csv.gz`, `sales_transactions.csv.gz`, `customer_rfm_transactions.csv.gz`, dan `customer_rfm.csv.gz`. Saat startup loader mengunduh file yang belum ada di cache `/tmp/cuslytics/data` (dengan service role key, hanya di server) lalu mendekompresinya; file yang sudah ada di cache dipakai ulang tanpa diunduh ulang pada setiap request.
- **Memperbarui dataset:** unggah file `.csv.gz` baru dengan nama yang sama ke `datasets/v1/` (Dashboard Supabase Storage atau Storage API dengan service role key, `x-upsert: true`). Validasi silang antar-keempat file tetap berjalan saat startup; dataset yang tidak konsisten akan menggagalkan load dengan pesan error yang menyebut file terkait.
- **Memverifikasi load:** `GET /health` harus menunjukkan `datasetReady: true`, dan `GET /api/v1/status` harus `ready: true`.
- **Kegagalan unduhan/validasi:** periksa log startup, env `SUPABASE_URL`/`SUPABASE_SERVICE_ROLE_KEY`, serta keberadaan keempat objek di bucket `datasets` prefix `v1/`.

## Environment (.env)
Salin .env.example menjadi .env lalu isi nilai asli (lokal saja):
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY (service role, hanya di server)
- SUPABASE_DATASET_BUCKET=datasets (bucket Supabase Storage dataset production)
- SUPABASE_DATASET_PREFIX=v1 (prefix folder dataset di dalam bucket)
- GUEST_SESSION_HOURS=12
- CRON_SECRET (untuk proteksi endpoint cron Vercel)
- ALLOWED_ORIGINS (domain frontend, pisahkan koma; * untuk dev)

## Endpoint penting
- POST /api/v1/auth/guest ? buat akun tamu baru (dipanggil saat login tamu)
- GET /api/v1/auth/session ? validasi sesi
- POST /api/v1/auth/logout ? logout + hapus akun tamu & datanya
- GET|POST /api/v1/internal/cron/keep-alive ? cron (butuh x-cron-secret/Bearer = CRON_SECRET)

## Deploy (Vercel)
- ercel.json sudah disiapkan (Python + route ke FastAPI) dan cron /api/v1/internal/cron/keep-alive setiap 2 hari.
- Set env di Vercel Project Settings: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_DATASET_BUCKET, SUPABASE_DATASET_PREFIX, GUEST_SESSION_HOURS, CRON_SECRET, ALLOWED_ORIGINS.
- Pastikan bucket Supabase Storage `datasets` prefix `v1/` berisi keempat file `.csv.gz` dataset. Dataset tidak lagi disertakan dari GitHub/deployment bundle; loader mengunduhnya dari Supabase Storage ke cache `/tmp` saat startup.

## Keamanan
- Jangan commit .env / secret key. .env.example hanya placeholder.
- Gunakan SUPABASE_SERVICE_ROLE_KEY hanya di backend server-side.
