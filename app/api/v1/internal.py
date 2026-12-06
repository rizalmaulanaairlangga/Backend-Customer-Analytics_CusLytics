from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException, status

from app.config import settings
from app.services.guest_auth_store import GuestSessionStore
from app.services.supabase_store import SupabaseRest

router = APIRouter(prefix='/internal', tags=['Internal'])


@router.get('/cron/keep-alive')
@router.post('/cron/keep-alive')
def keep_alive(authorization: str | None = Header(None, alias='Authorization'), x_cron_secret: str | None = Header(None, alias='x-cron-secret')):
    secret = settings.CRON_SECRET
    bearer = ''
    header = authorization or ''
    if header.lower().startswith('bearer '):
        bearer = header.split(' ', 1)[1].strip()
    if not secret or (x_cron_secret != secret and bearer != secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid cron secret.')
    deleted = GuestSessionStore.cleanup_expired()
    db = SupabaseRest()
    db.insert('keep_alive', {'source': 'vercel-cron', 'pinged_at': datetime.now(timezone.utc).isoformat()})
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    db.request('DELETE', '/rest/v1/keep_alive', params={'pinged_at': f'lt.{cutoff}'}, prefer='return=minimal')
    return {'ok': True, 'deletedGuests': deleted}
