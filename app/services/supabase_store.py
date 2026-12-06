import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings


class SupabaseRest:
    def __init__(self) -> None:
        self.url = settings.SUPABASE_URL.rstrip('/')
        self.key = settings.SUPABASE_SERVICE_ROLE_KEY
        if not self.url or not self.key:
            raise RuntimeError('Supabase is not configured.')

    def _headers(self, prefer: str = '') -> Dict[str, str]:
        headers = {
            'apikey': self.key,
            'Authorization': f'Bearer {self.key}',
            'Content-Type': 'application/json',
        }
        if prefer:
            headers['Prefer'] = prefer
        return headers

    def request(self, method: str, path: str, *, params: Optional[Dict[str, Any]] = None, json: Any = None, prefer: str = '') -> Any:
        with httpx.Client(timeout=20.0) as client:
            resp = client.request(method, f'{self.url}{path}', params=params, json=json, headers=self._headers(prefer))
        if resp.status_code >= 400:
            raise RuntimeError(f'Supabase request failed ({resp.status_code}).')
        if not resp.content:
            return None
        if resp.headers.get('content-type', '').startswith('application/json'):
            return resp.json()
        return resp.text

    def select(self, table: str, params: Dict[str, Any]) -> List[Dict[str, Any]]:
        data = self.request('GET', f'/rest/v1/{table}', params=params)
        return data or []

    def insert(self, table: str, row: Dict[str, Any], prefer: str = 'return=representation') -> List[Dict[str, Any]]:
        data = self.request('POST', f'/rest/v1/{table}', json=row, prefer=prefer)
        return data or []

    def upsert(self, table: str, row: Dict[str, Any], on_conflict: str) -> List[Dict[str, Any]]:
        data = self.request('POST', f'/rest/v1/{table}', params={'on_conflict': on_conflict}, json=row, prefer='resolution=merge-duplicates,return=representation')
        return data or []

    def delete(self, table: str, params: Dict[str, Any]) -> None:
        self.request('DELETE', f'/rest/v1/{table}', params=params, prefer='return=minimal')

    def rpc(self, fn: str, payload: Optional[Dict[str, Any]] = None) -> Any:
        return self.request('POST', f'/rest/v1/rpc/{fn}', json=payload or {})


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(48)


def expires_in(hours: int) -> datetime:
    return utc_now() + timedelta(hours=hours)
