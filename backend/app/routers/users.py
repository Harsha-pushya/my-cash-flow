from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import client_ip, get_current_user
from app.models import User
from app.schemas import PasswordChange, UserPublic, UserUpdate
from app.security import hash_password, validate_password_strength, verify_password
from app.services import audit

router = APIRouter(prefix="/users", tags=["users"])


@router.patch("/me", response_model=UserPublic)
def update_me(
    payload: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.full_name:
        user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        user.phone = payload.phone
    audit(db, user.id, "profile_update", client_ip(request), request.headers.get("user-agent"))
    db.commit()
    db.refresh(user)
    return user


@router.post("/me/password")
def change_password(
    payload: PasswordChange,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    issue = validate_password_strength(payload.new_password)
    if issue:
        raise HTTPException(status_code=400, detail=issue)
    user.password_hash = hash_password(payload.new_password)
    audit(db, user.id, "password_change", client_ip(request), request.headers.get("user-agent"))
    db.commit()
    return {"detail": "Password updated"}
