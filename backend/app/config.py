"""Runtime configuration. Every operational limit is an environment variable."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return default if v is None or v == "" else v


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)) or default)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)) or default)
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    v = (_env(name, "1" if default else "0") or "").strip().lower()
    return v in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "APK Reconstruct Lab"
    api_prefix: str = "/api/v1"
    env: str = field(default_factory=lambda: _env("APP_ENV", "development") or "development")

    # storage
    data_root: Path = field(default_factory=lambda: Path(_env("DATA_ROOT", "/var/lib/arxlab") or "/var/lib/arxlab"))
    database_url: str = field(
        default_factory=lambda: _env("DATABASE_URL", "sqlite:///./arxlab.db") or "sqlite:///./arxlab.db"
    )
    max_upload_size_bytes: int = field(default_factory=lambda: _int("MAX_UPLOAD_SIZE_GB", 10) * 1024**3)
    temp_storage_min_bytes: int = field(default_factory=lambda: _int("TEMP_STORAGE_MIN_GB", 20) * 1024**3)
    workspace_multiplier: float = field(default_factory=lambda: _float("WORKSPACE_MULTIPLIER", 4.5))
    max_concurrent_jobs: int = field(default_factory=lambda: _int("MAX_CONCURRENT_JOBS", 2))
    max_job_runtime_seconds: int = field(default_factory=lambda: _int("MAX_JOB_RUNTIME_MINUTES", 120) * 60)
    default_chunk_size: int = field(default_factory=lambda: _int("DEFAULT_CHUNK_SIZE_BYTES", 16 * 1024**2))
    min_chunk_size: int = field(default_factory=lambda: _int("MIN_CHUNK_SIZE_BYTES", 1 * 1024**2))
    max_chunk_size: int = field(default_factory=lambda: _int("MAX_CHUNK_SIZE_BYTES", 64 * 1024**2))
    max_apk_entries: int = field(default_factory=lambda: _int("MAX_APK_ENTRIES", 500_000))
    max_uncompressed_bytes: int = field(default_factory=lambda: _int("MAX_UNCOMPRESSED_GB", 40) * 1024**3)
    keep_working_dir: bool = field(default_factory=lambda: _bool("KEEP_WORKING_DIR", False))

    # auth
    jwt_secret: str = field(default_factory=lambda: _env("JWT_SECRET", "change-me-in-production") or "change-me-in-production")
    jwt_algorithm: str = "HS256"
    access_token_ttl_seconds: int = field(default_factory=lambda: _int("ACCESS_TOKEN_TTL_SECONDS", 3600))
    refresh_token_ttl_seconds: int = field(default_factory=lambda: _int("REFRESH_TOKEN_TTL_SECONDS", 60 * 60 * 24 * 30))
    allow_registration: bool = field(default_factory=lambda: _bool("ALLOW_REGISTRATION", True))
    quota_bytes_per_user: int = field(default_factory=lambda: _int("QUOTA_GB_PER_USER", 200) * 1024**3)

    # toolchain
    decompiler_engine: str = field(default_factory=lambda: (_env("DECOMPILER_ENGINE", "auto") or "auto").lower())
    resource_decoder: str = field(default_factory=lambda: (_env("RESOURCE_DECODER", "auto") or "auto").lower())
    dex_analyzer: str = field(default_factory=lambda: (_env("DEX_ANALYZER", "internal") or "internal").lower())
    jadx_path: str | None = field(default_factory=lambda: _env("JADX_PATH"))
    apktool_path: str | None = field(default_factory=lambda: _env("APKTOOL_PATH"))
    baksmali_path: str | None = field(default_factory=lambda: _env("BAKSMALI_PATH"))
    tool_timeout_seconds: int = field(default_factory=lambda: _int("TOOL_TIMEOUT_SECONDS", 1800))
    worker_network_disabled: bool = field(default_factory=lambda: _bool("WORKER_NETWORK_DISABLED", True))

    # misc
    cors_origins: str = field(default_factory=lambda: _env("CORS_ORIGINS", "*") or "*")
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO") or "INFO")

    # derived paths
    @property
    def storage_root(self) -> Path:
        return self.data_root / "storage"

    @property
    def uploads_root(self) -> Path:
        return self.storage_root / "uploads"

    @property
    def jobs_root(self) -> Path:
        return self.storage_root / "jobs"

    @property
    def output_root(self) -> Path:
        return self.storage_root / "output"

    @property
    def temporary_root(self) -> Path:
        return self.storage_root / "temporary"

    @property
    def logs_root(self) -> Path:
        return self.storage_root / "logs"

    def ensure_dirs(self) -> None:
        for p in (self.uploads_root, self.jobs_root, self.output_root, self.temporary_root, self.logs_root):
            p.mkdir(parents=True, exist_ok=True)


settings = Settings()
