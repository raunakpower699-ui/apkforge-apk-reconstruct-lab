"""Request/response models."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ------------------------------------------------------------------------ auth
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    quota_bytes: int
    used_bytes: int
    created_at: datetime


# ---------------------------------------------------------------------- uploads
class UploadCreate(BaseModel):
    filename: str = Field(min_length=1, max_length=512)
    size: int = Field(gt=0)
    mime_type: str = "application/vnd.android.package-archive"
    sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    chunk_size: int | None = Field(default=None, ge=1)


class UploadPartOut(BaseModel):
    upload_id: str
    part_number: int
    size: int
    sha256: str
    duplicate: bool = False
    received_parts: int
    total_parts: int
    received_bytes: int


class UploadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    size: int
    mime_type: str
    sha256: str | None
    status: str
    chunk_size: int
    total_parts: int
    received_parts: int
    received_bytes: int
    created_at: datetime
    updated_at: datetime
    last_activity_at: datetime


class UploadDetail(UploadOut):
    received_part_numbers: list[int] = []
    missing_part_numbers: list[int] = []
    percent_complete: float = 0.0


class UploadComplete(BaseModel):
    sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    create_job: bool = True


# ------------------------------------------------------------------------- jobs
class JobCreate(BaseModel):
    upload_id: str


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    upload_id: str
    status: str
    stage: str
    stage_index: int
    stage_total: int
    progress: int
    progress_determinate: bool
    rebuild_status: str
    package_name: str | None
    version_name: str | None
    version_code: int | None
    apk_sha256: str | None
    apk_size: int | None
    output_zip_size: int | None
    output_zip_sha256: str | None
    output_zip_created_at: datetime | None
    error_code: str | None
    error_message: str | None
    warnings_count: int
    errors_count: int
    attempts: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class JobStatusOut(BaseModel):
    id: str
    status: str
    stage: str
    stage_index: int
    stage_total: int
    progress: int
    progress_determinate: bool
    rebuild_status: str
    error_code: str | None
    error_message: str | None
    queue_position: int | None = None


class JobLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    level: str
    stage: str
    message: str
    created_at: datetime


class TreeEntry(BaseModel):
    name: str
    path: str
    type: Literal["file", "dir"]
    size: int = 0


class JobSummaryOut(BaseModel):
    id: str
    status: str
    package_name: str | None
    version_name: str | None
    apk_filename: str | None
    apk_size: int | None
    reconstructed_size: int | None
    recovered_source_files: int
    recovered_resource_files: int
    native_libraries: int
    warnings: int
    errors: int
    rebuild_status: str
    download_available: bool
    summary: dict[str, Any] | None = None


# ----------------------------------------------------------------------- system
class HealthOut(BaseModel):
    status: str
    version: str
    database: str
    storage: str
    worker: dict[str, Any]
    toolchain: dict[str, Any] | None = None


class SystemStatusOut(BaseModel):
    backend: Literal["connected", "offline"]
    storage: Literal["available", "low"]
    queue: Literal["idle", "processing"]
    free_bytes: int
    active_jobs: int
    queued_jobs: int
    max_upload_bytes: int
    max_concurrent_jobs: int
    toolchain: dict[str, Any]
