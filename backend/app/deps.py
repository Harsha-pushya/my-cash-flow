from datetime import UTC, datetime
from uuid import UUID

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import ACCESS_COOKIE, decode_token


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return (request.client.host if request.client else "unknown")[:45]


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    cf_access: str | None = Cookie(default=None),
) -> User:
    token = cf_access
    if not token:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth.split(" ", 1)[1]
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    user_id = decode_token(token, "access")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable")
    if user.locked_until and user.locked_until > datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="Account temporarily locked")
    return user


def optional_user(
    request: Request,
    db: Session = Depends(get_db),
    cf_access: str | None = Cookie(default=None),
) -> User | None:
    try:
        return get_current_user(request, db, cf_access)
    except HTTPException:
        return None


def parse_user_from_token(token: str | None, db: Session) -> User | None:
    if not token:
        return None
    user_id: UUID | None = decode_token(token, "access")
    if not user_id:
        return None
    user = db.get(User, user_id)
    if not user or not user.is_active:
        return None
    return user
