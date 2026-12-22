"""Queue semantics: crash recovery, atomic claim, retry rules."""
from __future__ import annotations

from app.db import SessionLocal, init_db
from app.models import Job, JobStatus, Upload, UploadStatus, User
from app.worker import claim_next_job, requeue_stale_jobs


def _make_job(status: str) -> str:
    init_db()
    db = SessionLocal()
    try:
        user = db.query(User).first()
        if user is None:
            from app.security import hash_password

            user = User(email="worker@example.com", password_hash=hash_password("workerpass1"))
            db.add(user)
            db.commit()
            db.refresh(user)
        upload = Upload(
            user_id=user.id,
            filename="queued.apk",
            size=1024,
            chunk_size=1024,
            total_parts=1,
            status=UploadStatus.COMPLETED,
            stored_path="/tmp/queued.apk",
        )
        db.add(upload)
        db.commit()
        job = Job(upload_id=upload.id, user_id=user.id, status=status, stage="QUEUED")
        db.add(job)
        db.commit()
        return job.id
    finally:
        db.close()


def test_stale_job_is_requeued_after_restart() -> None:
    job_id = _make_job(JobStatus.DECOMPILING)
    assert requeue_stale_jobs() >= 1
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        assert job is not None
        assert job.status == JobStatus.QUEUED
        assert job.progress == 0
    finally:
        db.close()


def test_claim_is_atomic_and_marks_started() -> None:
    _make_job(JobStatus.QUEUED)
    claimed = claim_next_job()
    assert claimed is not None
    db = SessionLocal()
    try:
        job = db.get(Job, claimed)
        assert job is not None
        assert job.status == JobStatus.ANALYZING
        assert job.started_at is not None
    finally:
        db.close()
    # The claimed job must no longer be offered to another worker.
    again = claim_next_job()
    assert again != claimed
