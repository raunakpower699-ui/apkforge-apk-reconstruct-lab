"""Job lifecycle, live logs, artefact tree, report and resumable download."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from .. import services
from ..config import settings
from ..db import get_db
from ..deps import current_user, owned_job
from ..errors import ErrorCode, LabError
from ..models import Artifact, Download, Job, JobLog, JobStatus, Upload, UploadStatus, User
from ..schemas import JobCreate, JobLogOut, JobOut, JobStatusOut, JobSummaryOut, TreeEntry
from ..worker import pool

router = APIRouter(prefix="/jobs", tags=["jobs"])

CHUNK = 1024 * 1024
RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)$")


@router.post("", response_model=JobOut, status_code=status.HTTP_201_CREATED)
def create_job(payload: JobCreate, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Job:
    upload = db.get(Upload, payload.upload_id)
    if upload is None:
        raise LabError(ErrorCode.UPLOAD_NOT_FOUND, status=404)
    if upload.user_id != user.id:
        raise LabError(ErrorCode.FORBIDDEN, status=403)
    if upload.status != UploadStatus.COMPLETED or not upload.stored_path:
        raise LabError(ErrorCode.UPLOAD_INCOMPLETE, "Finish the upload before creating a job.", status=409)
    job = services.create_job(db, upload, user)
    pool.submit(job.id)
    return job


@router.get("", response_model=list[JobOut])
def list_jobs(job_status: str | None = Query(default=None, alias="status"),
              limit: int = 50, offset: int = 0,
              db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[Job]:
    query = db.query(Job).filter(Job.user_id == user.id)
    if job_status:
        query = query.filter(Job.status == job_status.upper())
    return query.order_by(Job.created_at.desc()).limit(min(limit, 200)).offset(offset).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Job:
    return owned_job(db, job_id, user)


@router.get("/{job_id}/status", response_model=JobStatusOut)
def job_status(job_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> JobStatusOut:
    job = owned_job(db, job_id, user)
    position = None
    if job.status == JobStatus.QUEUED:
        ahead = (
            db.query(Job)
            .filter(Job.status == JobStatus.QUEUED, Job.created_at < job.created_at)
            .count()
        )
        position = ahead + 1
    return JobStatusOut(
        id=job.id, status=job.status, stage=job.stage, stage_index=job.stage_index,
        stage_total=job.stage_total, progress=job.progress,
        progress_determinate=job.progress_determinate, rebuild_status=job.rebuild_status,
        error_code=job.error_code, error_message=job.error_message, queue_position=position,
    )


@router.get("/{job_id}/logs", response_model=list[JobLogOut])
def job_logs(job_id: str, after_seq: int = 0, limit: int = 500,
             db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[JobLog]:
    owned_job(db, job_id, user)
    return (
        db.query(JobLog)
        .filter(JobLog.job_id == job_id, JobLog.seq > after_seq)
        .order_by(JobLog.seq.asc())
        .limit(min(limit, 2000))
        .all()
    )


@router.get("/{job_id}/summary", response_model=JobSummaryOut)
def job_summary(job_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> JobSummaryOut:
    job = owned_job(db, job_id, user)
    upload = db.get(Upload, job.upload_id)
    summary = json.loads(job.summary_json) if job.summary_json else None
    counts = (summary or {}).get("counts", {})
    return JobSummaryOut(
        id=job.id,
        status=job.status,
        package_name=job.package_name,
        version_name=job.version_name,
        apk_filename=upload.filename if upload else None,
        apk_size=job.apk_size,
        reconstructed_size=job.output_zip_size,
        recovered_source_files=counts.get("recovered_source_files", 0),
        recovered_resource_files=counts.get("recovered_resource_files", 0),
        native_libraries=counts.get("native_libraries", 0),
        warnings=job.warnings_count,
        errors=job.errors_count,
        rebuild_status=job.rebuild_status,
        download_available=bool(job.output_zip_path and Path(job.output_zip_path).exists()),
        summary=summary,
    )


@router.get("/{job_id}/report")
def job_report(job_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> JSONResponse:
    job = owned_job(db, job_id, user)
    if not job.report_path or not Path(job.report_path).exists():
        raise LabError(ErrorCode.JOB_NOT_COMPLETED, "No reconstruction report is available yet.", status=404)
    with open(job.report_path, encoding="utf-8") as fh:
        return JSONResponse(content=json.load(fh))


@router.get("/{job_id}/tree", response_model=list[TreeEntry])
def job_tree(job_id: str, path: str = "", db: Session = Depends(get_db),
             user: User = Depends(current_user)) -> list[TreeEntry]:
    """Directory listing read straight out of the generated ZIP."""
    job = owned_job(db, job_id, user)
    zip_path, _ = services.job_output_paths(job)
    if zip_path is None or not zip_path.exists():
        raise LabError(ErrorCode.JOB_NOT_COMPLETED, "The reconstructed archive is not available.", status=404)
    prefix = path.strip("/")
    prefix = f"{prefix}/" if prefix else ""
    seen: dict[str, TreeEntry] = {}
    import zipfile

    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename
            if not name.startswith(prefix):
                continue
            rest = name[len(prefix):]
            if not rest:
                continue
            head, _, tail = rest.partition("/")
            full = f"{prefix}{head}"
            if tail:
                seen.setdefault(head, TreeEntry(name=head, path=full, type="dir", size=0))
            else:
                seen[head] = TreeEntry(name=head, path=full, type="file", size=info.file_size)
    return sorted(seen.values(), key=lambda e: (e.type == "file", e.name.lower()))


@router.post("/{job_id}/retry", response_model=JobOut)
def retry_job(job_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Job:
    job = owned_job(db, job_id, user)
    if job.status not in (JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.PARTIAL):
        raise LabError(ErrorCode.JOB_NOT_FAILED, "Only failed, cancelled or partial jobs can be retried.", status=409)
    if pool.is_running(job.id):
        raise LabError(ErrorCode.JOB_ALREADY_RUNNING, status=409)
    job.status = JobStatus.QUEUED
    job.stage = "QUEUED"
    job.progress = 0
    job.error_code = None
    job.error_message = None
    job.completed_at = None
    job.started_at = None
    job.queued_at = datetime.now(timezone.utc)
    db.commit()
    pool.submit(job.id)
    db.refresh(job)
    return job


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    job = owned_job(db, job_id, user)
    if job.status in JobStatus.ACTIVE and pool.is_running(job.id):
        raise LabError(ErrorCode.JOB_ALREADY_RUNNING, "A running job cannot be deleted.", status=409)
    zip_path, report_path = services.job_output_paths(job)
    for p in (zip_path, report_path):
        if p is not None:
            p.unlink(missing_ok=True)
    job_dir = settings.jobs_root / job.id
    if job_dir.exists():
        import shutil

        shutil.rmtree(job_dir, ignore_errors=True)
    db.query(Download).filter(Download.job_id == job.id).delete()
    db.delete(job)
    db.commit()
    return None


@router.get("/{job_id}/download")
def download_job(job_id: str, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    job = owned_job(db, job_id, user)
    if job.status not in (JobStatus.COMPLETED, JobStatus.PARTIAL):
        raise LabError(ErrorCode.JOB_NOT_COMPLETED, "The job has not finished yet.", status=409)
    zip_path, _ = services.job_output_paths(job)
    if zip_path is None or not zip_path.exists():
        raise LabError(ErrorCode.JOB_NOT_COMPLETED, "The generated archive is missing from storage.", status=410)
    file_size = zip_path.stat().st_size
    etag = job.output_zip_sha256 or ""
    filename = zip_path.name.split("-", 1)[-1] if "-" in zip_path.name else zip_path.name

    range_header = request.headers.get("range") or request.headers.get("Range")
    start, end = 0, file_size - 1
    partial = False
    if range_header:
        match = RANGE_RE.match(range_header.strip())
        if not match:
            return JSONResponse(
                status_code=416,
                content={"error": {"code": "RANGE_NOT_SATISFIABLE", "message": "Unsupported Range header."}},
                headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"},
            )
        raw_start, raw_end = match.group(1), match.group(2)
        if raw_start:
            start = int(raw_start)
            end = int(raw_end) if raw_end else file_size - 1
        elif raw_end:
            length = int(raw_end)
            start = max(0, file_size - length)
            end = file_size - 1
        if start >= file_size or start > end:
            return JSONResponse(
                status_code=416,
                content={"error": {"code": "RANGE_NOT_SATISFIABLE",
                                   "message": f"Requested range starts at {start}, file is {file_size} bytes."}},
                headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"},
            )
        end = min(end, file_size - 1)
        partial = True

    length = end - start + 1
    download_row = Download(job_id=job.id, user_id=user.id, range_start=start if partial else None,
                            range_end=end if partial else None)
    db.add(download_row)
    db.commit()

    def iterator():
        served = 0
        with open(zip_path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                block = fh.read(min(CHUNK, remaining))
                if not block:
                    break
                remaining -= len(block)
                served += len(block)
                yield block
        try:
            download_row.bytes_served = served
            download_row.completed = served >= length
            db.commit()
        except Exception:  # pragma: no cover - the client may have disconnected
            db.rollback()

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Content-Type": "application/zip",
        "X-Content-SHA256": etag,
        "ETag": f'"{etag}"',
        "Cache-Control": "no-store",
    }
    if partial:
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
    return StreamingResponse(iterator(), status_code=206 if partial else 200, headers=headers)
