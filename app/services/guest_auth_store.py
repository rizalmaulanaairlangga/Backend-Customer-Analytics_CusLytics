from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.config import settings
from app.services.supabase_store import SupabaseRest, expires_in, hash_token, new_token, utc_now


@dataclass
class GuestAuth:
    guest_user_id: str
    session_id: str
    expires_at: str


class GuestSessionStore:
    @staticmethod
    def _db() -> SupabaseRest:
        return SupabaseRest()

    @classmethod
    def create_guest_session(cls) -> Dict[str, Any]:
        db = cls._db()
        now = utc_now()
        expires_at = expires_in(settings.GUEST_SESSION_HOURS)
        guest = db.insert('guest_users', {
            'created_at': now.isoformat(),
            'last_seen_at': now.isoformat(),
            'expires_at': expires_at.isoformat(),
            'revoked_at': None,
        })[0]
        token = new_token()
        session = db.insert('guest_sessions', {
            'guest_user_id': guest['id'],
            'token_hash': hash_token(token),
            'created_at': now.isoformat(),
            'expires_at': expires_at.isoformat(),
            'revoked_at': None,
        })[0]
        return {
            'token': token,
            'guestUserId': guest['id'],
            'sessionId': session['id'],
            'expiresAt': session['expires_at'],
        }

    @classmethod
    def resolve_session(cls, token: str) -> Optional[GuestAuth]:
        if not token:
            return None
        db = cls._db()
        rows = db.select('guest_sessions', {
            'select': 'id,guest_user_id,expires_at,revoked_at,guest_users!inner(id,expires_at,revoked_at)',
            'token_hash': f'eq.{hash_token(token)}',
            'limit': '1',
        })
        if not rows:
            return None
        row = rows[0]
        now = utc_now()
        session_exp = datetime.fromisoformat(row['expires_at'].replace('Z', '+00:00'))
        guest = row.get('guest_users') or {}
        guest_exp = datetime.fromisoformat(str(guest.get('expires_at')).replace('Z', '+00:00'))
        if row.get('revoked_at') or guest.get('revoked_at'):
            return None
        if session_exp <= now or guest_exp <= now:
            return None
        db.request('PATCH', '/rest/v1/guest_users', params={'id': f'eq.{guest["id"]}'}, json={'last_seen_at': now.isoformat()}, prefer='return=minimal')
        return GuestAuth(guest_user_id=str(guest['id']), session_id=str(row['id']), expires_at=row['expires_at'])

    @classmethod
    def revoke_session(cls, token: str) -> None:
        db = cls._db()
        rows = db.select('guest_sessions', {'select': 'id,guest_user_id', 'token_hash': f'eq.{hash_token(token)}', 'limit': '1'})
        if not rows:
            return
        row = rows[0]
        # Deleting the guest user cascades sessions/experiments/evaluations/recommendations.
        db.delete('guest_users', {'id': f"eq.{row['guest_user_id']}"})

    @classmethod
    def cleanup_expired(cls) -> int:
        db = cls._db()
        result = db.rpc('cleanup_expired_guests', {})
        if isinstance(result, int):
            return result
        if isinstance(result, list) and result:
            value = result[0]
            if isinstance(value, dict):
                return int(next(iter(value.values()), 0) or 0)
            return int(value or 0)
        return 0
