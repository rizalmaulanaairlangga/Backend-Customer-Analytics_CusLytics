import os
from pathlib import Path
from pydantic import BaseModel


def _load_local_env() -> None:
    candidates = [
        Path(__file__).resolve().parent.parent / '.env',
        Path.cwd() / '.env',
    ]
    for env_path in candidates:
        if not env_path.exists():
            continue
        for raw in env_path.read_text(encoding='utf-8').splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            key = key.strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip()


_load_local_env()


class Settings(BaseModel):
    PROJECT_NAME: str = 'CusLytics API'
    PROJECT_VERSION: str = '1.0.0'
    API_V1_STR: str = '/api/v1'

    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    _RUNTIME_DIR: Path = Path(os.getenv('RUNTIME_DIR', '/tmp/cuslytics')) if (os.getenv('VERCEL') or os.getenv('RUNTIME_DIR')) else BASE_DIR
    DATA_PATH: Path = BASE_DIR / 'data' / 'cleaned_transactions.csv'
    SALES_DATA_PATH: Path = BASE_DIR / 'data' / 'sales_transactions.csv'
    CUSTOMER_RFM_TRANSACTIONS_PATH: Path = BASE_DIR / 'data' / 'customer_rfm_transactions.csv'
    CUSTOMER_RFM_PATH: Path = BASE_DIR / 'data' / 'customer_rfm.csv'
    STORAGE_DIR: Path = _RUNTIME_DIR / 'storage'
    EXPERIMENTS_FILE: Path = STORAGE_DIR / 'experiments.json'

    CURRENCY_CODE: str = 'GBP'
    DEFAULT_RANDOM_SEED: int = 42
    MIN_K: int = 2
    MAX_K: int = 8

    ADMIN_API_KEY: str = os.getenv('ADMIN_API_KEY', '')

    SUPABASE_URL: str = os.getenv('SUPABASE_URL', '')
    SUPABASE_SERVICE_ROLE_KEY: str = os.getenv('SUPABASE_SERVICE_ROLE_KEY', '')
    GITHUB_RAW_BASE: str = os.getenv('GITHUB_RAW_BASE', 'https://raw.githubusercontent.com/rizalmaulanaairlangga/Backend-Customer-Analytics_CusLytics/main/data')
    GUEST_SESSION_HOURS: int = int(os.getenv('GUEST_SESSION_HOURS', '12'))
    CRON_SECRET: str = os.getenv('CRON_SECRET', '')
    ALLOWED_ORIGINS: str = os.getenv('ALLOWED_ORIGINS', '*')


settings = Settings()
try:
    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
except Exception:
    # Serverless/read-only environments may not allow writing here at import time.
    pass
