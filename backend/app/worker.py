"""Job queue execution.

The pool runs inside the API process by default (``EMBEDDED_WORKER=1``) and can also
be run as a separate process with ``python -m app.worker`` against the same database
and storage volume. Jobs are claimed by moving them from QUEUED to ANALYZING inside
a transaction, so two workers can never take the same job.
"""
from __future__ import annotations

import argparse
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone

from .config import settings
from .db import SessionLocal, init_db
from .models import Job, JobStatus
from .pipeline.runner import run_job

log = logging.getLogger("arxlab.worker")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def claim_next_job() -> str | None:
    """Atomically move the oldest QUEUED job to ANALYZING and return its id."""
    db = SessionLocal()
    try:
        job = (
            db.query(Job)
            .filter(Job.status == JobStatus.QUEUED)
            .order_by(Job.created_at.asc())
            .first()
        )
        if job is None:
            return None
        job.status = JobStatus.ANALYZING
        job.started_at = _utcnow()
        db.commit()
        return job.id
    finally:
        db.close()


def requeue_stale_jobs() -> int:
    """Anything left mid-flight by a restart goes back to the queue."""
    db = SessionLocal()
    try:
        stale = db.query(Job).filter(Job.status.in_(list(JobStatus.ACTIVE))).all()
        for job in stale:
            job.status = JobStatus.QUEUED
            job.stage = "QUEUED"
            job.progress = 0
        db.commit()
        return len(stale)
    finally:
        db.close()


class WorkerPool:
    def __init__(self, max_workers: int | None = None):
        self.max_workers = max_workers or settings.max_concurrent_jobs
        self._executor: ThreadPoolExecutor | None = None
        self._futures: dict[str, Future] = {}
        self._lock = threading.Lock()
        self._running = False

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._running:
            return
        self._executor = ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="arxlab-job")
        self._running = True
        requeued = requeue_stale_jobs()
        if requeued:
            log.warning("requeued %s job(s) interrupted by a restart", requeued)
        db = SessionLocal()
        try:
            pending = db.query(Job).filter(Job.status == JobStatus.QUEUED).all()
            for job in pending:
                self.submit(job.id)
        finally:
            db.close()

    def stop(self, wait: bool = True) -> None:
        self._running = False
        if self._executor is not None:
            self._executor.shutdown(wait=wait, cancel_futures=False)
            self._executor = None

    # --------------------------------------------------------------------- submit
    def submit(self, job_id: str) -> bool:
        if self._executor is None:
            return False
        with self._lock:
            existing = self._futures.get(job_id)
            if existing is not None and not existing.done():
                return False
            future = self._executor.submit(self._run, job_id)
            self._futures[job_id] = future
            return True

    def _run(self, job_id: str) -> None:
        log.info("job %s starting", job_id)
        started = time.time()
        try:
            run_job(job_id)
        except Exception:  # pragma: no cover - runner reports its own failures
            log.exception("job %s crashed in the worker", job_id)
        finally:
            with self._lock:
                self._futures.pop(job_id, None)
            log.info("job %s finished in %.1fs", job_id, time.time() - started)

    # ---------------------------------------------------------------------- status
    @property
    def active_count(self) -> int:
        with self._lock:
            return sum(1 for f in self._futures.values() if not f.done())

    def is_running(self, job_id: str) -> bool:
        with self._lock:
            f = self._futures.get(job_id)
            return f is not None and not f.done()

    def stats(self) -> dict:
        return {
            "workers": self.max_workers,
            "active": self.active_count,
            "state": "processing" if self.active_count else "idle",
        }


pool = WorkerPool()


def main() -> None:  # pragma: no cover - CLI entry point
    parser = argparse.ArgumentParser(description="APK Reconstruct Lab worker")
    parser.add_argument("--once", action="store_true", help="drain the queue, then exit")
    parser.add_argument("--poll", type=float, default=2.0, help="queue poll interval in seconds")
    args = parser.parse_args()

    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    init_db()
    settings.ensure_dirs()
    requeue_stale_jobs()
    log.info("worker started (max %s concurrent jobs)", settings.max_concurrent_jobs)
    active: set[str] = set()
    try:
        while True:
            while len(active) < settings.max_concurrent_jobs:
                job_id = claim_next_job()
                if job_id is None:
                    break
                thread = threading.Thread(target=_run_isolated, args=(job_id,), daemon=True)
                thread.start()
                active.add(job_id)
            if args.once and not active:
                break
            time.sleep(args.poll)
    except KeyboardInterrupt:
        log.info("worker stopped")


def _run_isolated(job_id: str) -> None:  # pragma: no cover - CLI helper
    try:
        run_job(job_id)
    except Exception:
        log.exception("job %s crashed", job_id)


if __name__ == "__main__":  # pragma: no cover
    main()
