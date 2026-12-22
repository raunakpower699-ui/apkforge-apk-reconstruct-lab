"""Domain services shared by the upload and job routes."""
from __future__ import annotations

import hashlib
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session

from .config import settings
from .errors import ErrorCode, LabError
from .models import Job, JobStatus, Upload, UploadPart, UploadStatus, User
from .storage import BUFFER, sha256_file


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def upload_dir(upload_id: str) -> Path:
    p = settings.uploads_root / upload_id
    (p / "parts").mkdir(parents=True, exist_ok=True)
    return p


def part_path(upload_id: str, part_number: int) -> Path:
    return upload_dir(upload_id) / "parts" / f"{part_number:08d}.part"


def total_parts_for(size: int, chunk_size: int) -> int:
    return max(1, -(-size // chunk_size))


def expected_part_size(upload: Upload, part_number: int) -> int:
    start = (part_number - 1) * upload.chunk_size
    return min(upload.chunk_size, upload.size - start)


def recompute_counters(db: Session, upload: Upload) -> None:
    count, total = (
        db.query(func.count(UploadPart.id), func.coalesce(func.sum(UploadPart.size), 0))
        .filter(UploadPart.upload_id == upload.id)
        .one()
    )
    upload.received_parts = int(count or 0)
    upload.received_bytes = int(total or 0)
    upload.last_activity_at = utcnow()
    if upload.status == UploadStatus.CREATED and upload.received_parts:
        upload.status = UploadStatus.UPLOADING


def received_part_numbers(db: Session, upload_id: str) -> list[int]:
    rows = db.query(UploadPart.part_number).filter(UploadPart.upload_id == upload_id).all()
    return sorted(int(r[0]) for r in rows)


def missing_part_numbers(db: Session, upload: Upload) -> list[int]:
    have = set(received_part_numbers(db, upload.id))
    return [n for n in range(1, upload.total_parts + 1) if n not in have]


def assemble_upload(db: Session, upload: Upload, expected_sha256: str | None) -> Path:
    """Concatenate parts in order, verify the whole-file SHA-256, and keep the file."""
    upload.status = UploadStatus.ASSEMBLING
    db.commit()
    missing = missing_part_numbers(db, upload)
    if missing:
        upload.status = UploadStatus.UPLOADING
        db.commit()
        raise LabError(
            ErrorCode.UPLOAD_INCOMPLETE,
            f"{len(missing)} part(s) are still missing; first missing part is {missing[0]}.",
            status=409,
            details={"missing_parts": missing[:50]},
        )
    root = upload_dir(upload.id)
    target = root / "assembled.apk"
    tmp = root / "assembled.apk.part"
    hasher = hashlib.sha256()
    written = 0
    with open(tmp, "wb") as out:
        for part_number in range(1, upload.total_parts + 1):
            p = part_path(upload.id, part_number)
            if not p.exists():
                raise LabError(ErrorCode.UPLOAD_INCOMPLETE, f"Part {part_number} disappeared during assembly.")
            with open(p, "rb") as src:
                while True:
                    block = src.read(BUFFER)
                    if not block:
                        break
                    hasher.update(block)
                    written += len(block)
                    out.write(block)
    digest = hasher.hexdigest()
    if written != upload.size:
        tmp.unlink(missing_ok=True)
        upload.status = UploadStatus.FAILED
        upload.error_code = ErrorCode.UPLOAD_PART_SIZE_MISMATCH
        upload.error_message = f"Assembled {written} bytes but {upload.size} were declared."
        db.commit()
        raise LabError(ErrorCode.UPLOAD_PART_SIZE_MISMATCH, upload.error_message, status=409)
    expected = expected_sha256 or upload.sha256
    if expected and digest.lower() != expected.lower():
        tmp.unlink(missing_ok=True)
        upload.status = UploadStatus.FAILED
        upload.error_code = ErrorCode.UPLOAD_FINAL_CHECKSUM_MISMATCH
        upload.error_message = f"Assembled SHA-256 {digest} does not match {expected}."
        db.commit()
        raise LabError(ErrorCode.UPLOAD_FINAL_CHECKSUM_MISMATCH, upload.error_message, status=409,
                       details={"computed": digest, "expected": expected})
    os.replace(tmp, target)
    upload.sha256 = digest
    upload.status = UploadStatus.COMPLETED
    upload.stored_path = str(target)
    upload.error_code = None
    upload.error_message = None
    upload.received_bytes = written
    upload.updated_at = utcnow()
    shutil.rmtree(root / "parts", ignore_errors=True)
    user = db.get(User, upload.user_id)
    if user is not None:
        user.used_bytes = (user.used_bytes or 0) + written
    db.commit()
    return target


def create_job(db: Session, upload: Upload, user: User) -> Job:
    existing = (
        db.query(Job)
        .filter(Job.upload_id == upload.id, Job.status.in_(set(JobStatus.ACTIVE) | {JobStatus.COMPLETED, JobStatus.PARTIAL}))
        .first()
    )
    if existing is not None:
        return existing
    job = Job(
        upload_id=upload.id,
        user_id=user.id,
        status=JobStatus.QUEUED,
        stage="QUEUED",
        progress=0,
        queued_at=utcnow(),
        apk_sha256=upload.sha256,
        apk_size=upload.size,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def delete_upload_files(upload: Upload) -> None:
    root = settings.uploads_root / upload.id
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)


def job_output_paths(job: Job) -> tuple[Path | None, Path | None]:
    zip_path = Path(job.output_zip_path) if job.output_zip_path else None
    report = Path(job.report_path) if job.report_path else None
    return zip_path, report


def verify_zip(job: Job) -> bool:
    zip_path, _ = job_output_paths(job)
    if zip_path is None or not zip_path.exists():
        return False
    if job.output_zip_sha256:
        return sha256_file(zip_path) == job.output_zip_sha256
    return True
