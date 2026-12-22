"""Authentication: registration, login, refresh rotation, logout, profile."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..errors import ErrorCode, LabError
from ..models import RefreshToken, User
from ..schemas import LoginRequest, RefreshRequest, RegisterRequest, TokenPair, UserOut
from ..security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    refresh_expiry,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_tokens(db: Session, user: User) -> TokenPair:
    access, expires_in = create_access_token(user.id, user.email)
    raw, hashed = new_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=hashed, expires_at=refresh_expiry()))
    db.commit()
    return TokenPair(access_token=access, refresh_token=raw, expires_in=expires_in)


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenPair:
    if not settings.allow_registration:
        raise LabError(ErrorCode.REGISTRATION_DISABLED, status=403)
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing is not None:
        raise LabError(ErrorCode.EMAIL_ALREADY_REGISTERED, status=409)
    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        display_name=payload.display_name or payload.email.split("@")[0],
        quota_bytes=settings.quota_bytes_per_user,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _issue_tokens(db, user)


@router.post("/login", response_model=TokenPair)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenPair:
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise LabError(ErrorCode.INVALID_CREDENTIALS, status=401)
    if not user.is_active:
        raise LabError(ErrorCode.ACCOUNT_DISABLED, status=403)
    return _issue_tokens(db, user)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenPair:
    token_hash = hash_refresh_token(payload.refresh_token)
    row = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    if row is None or row.revoked:
        raise LabError(ErrorCode.REFRESH_TOKEN_REVOKED, status=401)
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        row.revoked = True
        db.commit()
        raise LabError(ErrorCode.REFRESH_TOKEN_REVOKED, status=401)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise LabError(ErrorCode.ACCOUNT_DISABLED, status=403)
    row.revoked = True
    db.commit()
    return _issue_tokens(db, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: RefreshRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    token_hash = hash_refresh_token(payload.refresh_token)
    row = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    if row is not None and row.user_id == user.id:
        row.revoked = True
        db.commit()
    return None


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user
