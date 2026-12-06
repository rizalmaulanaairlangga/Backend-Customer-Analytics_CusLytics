from typing import Optional

from fastapi import Header, HTTPException, Request, status

from app.services.guest_auth_store import GuestSessionStore


def _extract_bearer(request: Request, authorization: Optional[str]) -> str:
    header = authorization or request.headers.get('Authorization') or ''
    if header.lower().startswith('bearer '):
        return header.split(' ', 1)[1].strip()
    return ''


def require_guest(request: Request, authorization: Optional[str] = Header(None, alias='Authorization')) -> str:
    token = _extract_bearer(request, authorization)
    auth = GuestSessionStore.resolve_session(token)
    if not auth:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Guest session required.')
    request.state.guest_user_id = auth.guest_user_id
    request.state.guest_session_expires_at = auth.expires_at
    return auth.guest_user_id


def get_optional_guest(request: Request, authorization: Optional[str] = Header(None, alias='Authorization')) -> Optional[str]:
    token = _extract_bearer(request, authorization)
    auth = GuestSessionStore.resolve_session(token)
    if not auth:
        return None
    request.state.guest_user_id = auth.guest_user_id
    request.state.guest_session_expires_at = auth.expires_at
    return auth.guest_user_id
