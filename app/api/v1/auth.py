from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel

from app.config import settings
from app.services.guest_auth_store import GuestSessionStore
from app.services.supabase_store import SupabaseRest

router = APIRouter(prefix='/auth', tags=['Auth'])


class GuestSessionResponse(BaseModel):
    token: str
    guestUserId: str
    sessionId: str
    expiresAt: str


@router.post('/guest', response_model=GuestSessionResponse)
def create_guest_session():
    return GuestSessionStore.create_guest_session()


@router.get('/session')
def get_session(request: Request, authorization: str | None = Header(None, alias='Authorization')):
    header = authorization or ''
    token = header.split(' ', 1)[1].strip() if header.lower().startswith('bearer ') else ''
    auth = GuestSessionStore.resolve_session(token)
    if not auth:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Guest session required.')
    return {'guestUserId': auth.guest_user_id, 'expiresAt': auth.expires_at}


@router.post('/logout')
def logout(request: Request, authorization: str | None = Header(None, alias='Authorization')):
    header = authorization or ''
    token = header.split(' ', 1)[1].strip() if header.lower().startswith('bearer ') else ''
    if token:
        GuestSessionStore.revoke_session(token)
    return {'ok': True}
