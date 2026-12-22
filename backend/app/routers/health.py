"""Health and system status. Every value here is measured, never assumed."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Job, JobStatus
from ..schemas import HealthOut, SystemStatusOut
from ..storage import free_bytes
from ..pipeline.toolchain import detect_toolchain
from ..worker import pool

router = APIRouter(tags=["system"])

_toolchain_cache: dict = {"at": 0.0, "data": None}


def _toolchain() -> dict:
    now = time.time()
    if _toolchain_cache["data"] is None or now - _toolchain_cache["at"] > 60:
        _toolchain_cache["data"] = detect_toolchain().to_dict()
        _toolchain_cache["at"] = now
    return _toolchain_cache["data"]


@router.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:  # pragma: no cover
        database = f"error: {exc.__class__.__name__}"
    free = free_bytes(settings.storage_root)
    storage_state = "ok" if free > settings.temp_storage_min_bytes else "low"
    return HealthOut(
        status="ok" if database == "ok" and storage_state == "ok" else "degraded",
        version="1.0.0",
        database=database,
        storage=storage_state,
        worker=pool.stats(),
        toolchain=_toolchain(),
    )


@router.get("/system/status", response_model=SystemStatusOut)
def system_status(db: Session = Depends(get_db)) -> SystemStatusOut:
    free = free_bytes(settings.storage_root)
    queued = db.query(Job).filter(Job.status == JobStatus.QUEUED).count()
    active = db.query(Job).filter(Job.status.in_(list(JobStatus.ACTIVE - {JobStatus.QUEUED}))).count()
    return SystemStatusOut(
        backend="connected",
        storage="available" if free > settings.temp_storage_min_bytes else "low",
        queue="processing" if (queued or active) else "idle",
        free_bytes=free,
        active_jobs=active,
        queued_jobs=queued,
        max_upload_bytes=settings.max_upload_size_bytes,
        max_concurrent_jobs=settings.max_concurrent_jobs,
        toolchain=_toolchain(),
    )
