"""Chunked, resumable upload endpoints."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from .. import services
from ..config import settings
from ..db import get_db
from ..deps import current_user, owned_upload
from ..errors import ErrorCode, LabError
from ..models import Upload, UploadPart, UploadStatus, User
from ..schemas import UploadComplete, UploadCreate, UploadDetail, UploadOut, UploadPartOut
from ..worker import pool

router = APIRouter(prefix="/uploads", tags=["uploads"])

TMP_SUFFIX = ".incoming"


@router.post("", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
def create_upload(payload: UploadCreate, db: Session = Depends(get_db),
                  user: User = Depends(current_user)) -> Upload:
    if payload.size > settings.max_upload_size_bytes:
        raise LabError(
            ErrorCode.UPLOAD_TOO_LARGE,
            f"The declared size exceeds the {settings.max_upload_size_bytes // (1024**3)} GB limit.",
            status=413,
            details={"max_upload_bytes": settings.max_upload_size_bytes},
        )
    quota = user.quota_bytes or settings.quota_bytes_per_user
    if quota and user.used_bytes + payload.size > quota:
        raise LabError(
            ErrorCode.UPLOAD_QUOTA_EXCEEDED,
            f"This upload would exceed the {quota // (1024**3)} GB account quota.",
            status=409,
            details={"quota_bytes": quota, "used_bytes": user.used_bytes},
        )
    chunk_size = payload.chunk_size or settings.default_chunk_size
    chunk_size = max(settings.min_chunk_size, min(settings.max_chunk_size, chunk_size))
    upload = Upload(
        user_id=user.id,
        filename=Path(payload.filename).name or "upload.apk",
        size=payload.size,
        mime_type=payload.mime_type,
        sha256=(payload.sha256 or "").lower() or None,
        chunk_size=chunk_size,
        total_parts=services.total_parts_for(payload.size, chunk_size),
        status=UploadStatus.CREATED,
    )
    db.add(upload)
    db.commit()
    db.refresh(upload)
    services.upload_dir(upload.id)
    return upload


@router.get("", response_model=list[UploadOut])
def list_uploads(unfinished: bool = False, limit: int = 50, db: Session = Depends(get_db),
                 user: User = Depends(current_user)) -> list[Upload]:
    query = db.query(Upload).filter(Upload.user_id == user.id)
    if unfinished:
        query = query.filter(Upload.status.in_([UploadStatus.CREATED, UploadStatus.UPLOADING, UploadStatus.FAILED]))
    return query.order_by(Upload.updated_at.desc()).limit(min(limit, 200)).all()


@router.get("/{upload_id}", response_model=UploadDetail)
def get_upload(upload_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> UploadDetail:
    upload = owned_upload(db, upload_id, user)
    have = services.received_part_numbers(db, upload.id)
    missing = services.missing_part_numbers(db, upload)
    percent = round(upload.received_bytes * 100 / upload.size, 2) if upload.size else 0.0
    detail = UploadDetail.model_validate(upload)
    detail.received_part_numbers = have
    detail.missing_part_numbers = missing[:1000]
    detail.percent_complete = percent
    return detail


@router.post("/{upload_id}/parts", response_model=UploadPartOut)
def upload_part(
    upload_id: str,
    part_number: int = Form(..., ge=1),
    sha256: str = Form(..., min_length=64, max_length=64),
    data: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> UploadPartOut:
    upload = owned_upload(db, upload_id, user)
    if upload.status == UploadStatus.COMPLETED:
        raise LabError(ErrorCode.UPLOAD_ALREADY_COMPLETED, status=409)
    if upload.status == UploadStatus.ABORTED:
        raise LabError(ErrorCode.UPLOAD_NOT_FOUND, status=410)
    if part_number > upload.total_parts:
        raise LabError(
            ErrorCode.UPLOAD_INVALID_PART_NUMBER,
            f"Part {part_number} is outside 1..{upload.total_parts}.",
            status=422,
        )
    expected_size = services.expected_part_size(upload, part_number)
    existing = (
        db.query(UploadPart)
        .filter(UploadPart.upload_id == upload.id, UploadPart.part_number == part_number)
        .first()
    )
    if existing is not None and existing.sha256.lower() == sha256.lower():
        return UploadPartOut(
            upload_id=upload.id, part_number=part_number, size=existing.size,
            sha256=existing.sha256, duplicate=True,
            received_parts=upload.received_parts, total_parts=upload.total_parts,
            received_bytes=upload.received_bytes,
        )

    target = services.part_path(upload.id, part_number)
    tmp = target.with_suffix(target.suffix + TMP_SUFFIX)
    hasher = hashlib.sha256()
    written = 0
    try:
        with open(tmp, "wb") as out:
            while True:
                block = data.file.read(1024 * 1024)
                if not block:
                    break
                written += len(block)
                if written > expected_size:
                    raise LabError(
                        ErrorCode.UPLOAD_PART_TOO_LARGE,
                        f"Part {part_number} exceeds the expected {expected_size} bytes.",
                        status=413,
                    )
                hasher.update(block)
                out.write(block)
        digest = hasher.hexdigest()
        if digest.lower() != sha256.lower():
            raise LabError(
                ErrorCode.UPLOAD_PART_CHECKSUM_MISMATCH,
                f"Chunk {part_number} SHA-256 {digest} does not match the supplied value.",
                status=422,
                details={"computed": digest, "expected": sha256.lower()},
            )
        if written != expected_size:
            raise LabError(
                ErrorCode.UPLOAD_PART_SIZE_MISMATCH,
                f"Part {part_number} is {written} bytes; {expected_size} expected.",
                status=422,
            )
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        data.file.close()

    if existing is not None:
        existing.size = written
        existing.sha256 = digest
        existing.status = "RECEIVED"
    else:
        db.add(UploadPart(upload_id=upload.id, part_number=part_number, size=written, sha256=digest))
    db.flush()
    services.recompute_counters(db, upload)
    db.commit()
    db.refresh(upload)
    return UploadPartOut(
        upload_id=upload.id, part_number=part_number, size=written, sha256=digest,
        duplicate=False, received_parts=upload.received_parts,
        total_parts=upload.total_parts, received_bytes=upload.received_bytes,
    )


@router.post("/{upload_id}/complete", response_model=UploadOut)
def complete_upload(upload_id: str, payload: UploadComplete | None = None,
                    db: Session = Depends(get_db), user: User = Depends(current_user)) -> Upload:
    upload = owned_upload(db, upload_id, user)
    if upload.status == UploadStatus.COMPLETED:
        return upload
    expected = (payload.sha256 if payload else None) or upload.sha256
    if upload.sha256 and expected and upload.sha256.lower() != expected.lower():
        raise LabError(
            ErrorCode.UPLOAD_CHECKSUM_MISMATCH,
            "The declared SHA-256 does not match the one recorded when the upload was created.",
            status=409,
        )
    services.assemble_upload(db, upload, expected)
    create_job = payload.create_job if payload is not None else True
    if create_job:
        job = services.create_job(db, upload, user)
        pool.submit(job.id)
    db.refresh(upload)
    return upload


@router.delete("/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload(upload_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    upload = owned_upload(db, upload_id, user)
    services.delete_upload_files(upload)
    db.delete(upload)
    db.commit()
    return None
