from datetime import UTC, datetime, timedelta
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import client_ip, get_current_user
from app.models import RefreshToken, User
from app.schemas import LoginRequest, RegisterRequest, UserPublic
from app.security import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.limiter import limiter
from app.services import audit, notify

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()
LOCK_AFTER = 5
LOCK_MINUTES = 15


def _cookie_kwargs() -> dict:
    return {
        "httponly": True,
        "secure": settings.cookie_secure or settings.is_production,
        "samesite": settings.cookie_samesite,
        "path": "/",
        "domain": settings.cookie_domain,
    }


def _set_session(response: Response, user: User) -> None:
    access = create_access_token(user.id)
    refresh = create_refresh_token(user.id)
    kw = _cookie_kwargs()
    response.set_cookie(ACCESS_COOKIE, access, max_age=settings.access_token_expire_minutes * 60, **kw)
    response.set_cookie(REFRESH_COOKIE, refresh, max_age=settings.refresh_token_expire_days * 86400, **kw)


def _clear_session(response: Response) -> None:
    kw = _cookie_kwargs()
    response.delete_cookie(ACCESS_COOKIE, path="/", domain=settings.cookie_domain)
    response.delete_cookie(REFRESH_COOKIE, path="/", domain=settings.cookie_domain)


def _store_refresh(db: Session, user: User, refresh: str) -> None:
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=sha256(refresh.encode()).hexdigest(),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
        )
    )


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
@limiter.limit("8/minute")
async def register(request: Request, payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    strength = validate_password_strength(payload.password)
    if strength:
        raise HTTPException(status_code=400, detail=strength)
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        phone=payload.phone,
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    db.flush()
    refresh = create_refresh_token(user.id)
    _store_refresh(db, user, refresh)
    audit(db, user.id, "register", client_ip(request), request.headers.get("user-agent"))
    await notify(db, user, "Welcome to CardFlow", "Your vault is ready. Add a card to start tracking spend.", "success")
    db.commit()
    db.refresh(user)
    _set_session(response, user)
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_token_expire_days * 86400,
        **_cookie_kwargs(),
    )
    return user


@router.post("/login", response_model=UserPublic)
@limiter.limit("5/minute")
async def login(request: Request, payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    ip = client_ip(request)
    ua = request.headers.get("user-agent")
    if not user:
        audit(db, None, "login_failed", ip, ua)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    now = datetime.now(UTC)
    if user.locked_until and user.locked_until > now:
        raise HTTPException(status_code=423, detail="Too many failed attempts. Try again later.")
    if not verify_password(payload.password, user.password_hash) or not user.is_active:
        user.failed_logins += 1
        if user.failed_logins >= LOCK_AFTER:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
        audit(db, user.id, "login_failed", ip, ua)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    refresh = create_refresh_token(user.id)
    _store_refresh(db, user, refresh)
    audit(db, user.id, "login", ip, ua)
    db.commit()
    db.refresh(user)
    _set_session(response, user)
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_token_expire_days * 86400,
        **_cookie_kwargs(),
    )
    return user


@router.post("/refresh", response_model=UserPublic)
def refresh_session(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(REFRESH_COOKIE)
    user_id = decode_token(token or "", "refresh") if token else None
    if not user_id:
        raise HTTPException(status_code=401, detail="Refresh token missing or invalid")
    digest = sha256(token.encode()).hexdigest()
    stored = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == digest, RefreshToken.revoked.is_(False))
        .first()
    )
    if not stored or stored.expires_at < datetime.now(UTC):
        raise HTTPException(status_code=401, detail="Refresh token revoked")
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account unavailable")
    stored.revoked = True
    new_refresh = create_refresh_token(user.id)
    _store_refresh(db, user, new_refresh)
    db.commit()
    _set_session(response, user)
    response.set_cookie(
        REFRESH_COOKIE,
        new_refresh,
        max_age=settings.refresh_token_expire_days * 86400,
        **_cookie_kwargs(),
    )
    return user


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(REFRESH_COOKIE)
    if token:
        digest = sha256(token.encode()).hexdigest()
        stored = db.query(RefreshToken).filter(RefreshToken.token_hash == digest).first()
        if stored:
            stored.revoked = True
            db.commit()
    _clear_session(response)
    return {"detail": "Logged out"}


@router.get("/me", response_model=UserPublic)
def me(user: User = Depends(get_current_user)):
    return user
