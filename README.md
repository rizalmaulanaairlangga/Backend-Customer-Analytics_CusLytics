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

## Environment (.env)
Salin .env.example menjadi .env lalu isi nilai asli (lokal saja):
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY (service role, hanya di server)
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
- Set env di Vercel Project Settings: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, GUEST_SESSION_HOURS, CRON_SECRET, ALLOWED_ORIGINS.
- Pastikan file CSV dataset tersedia di environment deploy sesuai kebutuhan loader.

## Keamanan
- Jangan commit .env / secret key. .env.example hanya placeholder.
- Gunakan SUPABASE_SERVICE_ROLE_KEY hanya di backend server-side.
