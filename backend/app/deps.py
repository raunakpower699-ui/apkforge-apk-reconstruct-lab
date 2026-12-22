"""Shared FastAPI dependencies: bearer auth and job ownership checks."""
from __future__ import annotations

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .errors import ErrorCode, LabError
from .models import Job, Upload, User
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise LabError(ErrorCode.NOT_AUTHENTICATED, status=401)
    payload = decode_access_token(credentials.credentials)
    user = db.get(User, payload.get("sub"))
    if user is None:
        raise LabError(ErrorCode.TOKEN_INVALID, status=401)
    if not user.is_active:
        raise LabError(ErrorCode.ACCOUNT_DISABLED, status=403)
    return user


def owned_upload(db: Session, upload_id: str, user: User) -> Upload:
    upload = db.get(Upload, upload_id)
    if upload is None:
        raise LabError(ErrorCode.UPLOAD_NOT_FOUND, status=404)
    if upload.user_id != user.id:
        raise LabError(ErrorCode.FORBIDDEN, status=403)
    return upload


def owned_job(db: Session, job_id: str, user: User) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise LabError(ErrorCode.JOB_NOT_FOUND, status=404)
    if job.user_id != user.id:
        raise LabError(ErrorCode.FORBIDDEN, status=403)
    return job


def client_info(request: Request) -> str:
    return request.headers.get("user-agent", "")[:200]
