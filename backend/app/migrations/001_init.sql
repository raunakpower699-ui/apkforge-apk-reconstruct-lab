-- Initial schema for PostgreSQL deployments.
-- The ORM creates this automatically on first boot; this file exists so that
-- production upgrades can be applied and audited explicitly.

CREATE TABLE IF NOT EXISTS users (
    id            VARCHAR(32) PRIMARY KEY,
    email         VARCHAR(320) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    display_name  VARCHAR(120) NOT NULL DEFAULT '',
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    quota_bytes   BIGINT NOT NULL DEFAULT 0,
    used_bytes    BIGINT NOT NULL DEFAULT 0,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_users_email ON users (email);

CREATE TABLE IF NOT EXISTS uploads (
    id              VARCHAR(32) PRIMARY KEY,
    user_id         VARCHAR(32) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename        VARCHAR(512) NOT NULL,
    size            BIGINT NOT NULL,
    mime_type       VARCHAR(160) NOT NULL DEFAULT 'application/vnd.android.package-archive',
    sha256          VARCHAR(64),
    chunk_size      INTEGER NOT NULL DEFAULT 0,
    total_parts     INTEGER NOT NULL DEFAULT 0,
    received_parts  INTEGER NOT NULL DEFAULT 0,
    received_bytes  BIGINT NOT NULL DEFAULT 0,
    status          VARCHAR(24) NOT NULL DEFAULT 'CREATED',
    error_code      VARCHAR(64),
    error_message   TEXT,
    stored_path     VARCHAR(1024),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_activity_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_uploads_user_id ON uploads (user_id);
CREATE INDEX IF NOT EXISTS ix_uploads_status ON uploads (status);

CREATE TABLE IF NOT EXISTS upload_parts (
    id          VARCHAR(32) PRIMARY KEY,
    upload_id   VARCHAR(32) NOT NULL REFERENCES uploads(id) ON DELETE CASCADE,
    part_number INTEGER NOT NULL,
    size        BIGINT NOT NULL,
    sha256      VARCHAR(64) NOT NULL,
    status      VARCHAR(16) NOT NULL DEFAULT 'RECEIVED',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_upload_part UNIQUE (upload_id, part_number)
);
CREATE INDEX IF NOT EXISTS ix_upload_parts_upload_id ON upload_parts (upload_id);

CREATE TABLE IF NOT EXISTS jobs (
    id                   VARCHAR(32) PRIMARY KEY,
    upload_id            VARCHAR(32) NOT NULL REFERENCES uploads(id) ON DELETE CASCADE,
    user_id              VARCHAR(32) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status               VARCHAR(24) NOT NULL DEFAULT 'QUEUED',
    stage                VARCHAR(48) NOT NULL DEFAULT 'QUEUED',
    stage_index          INTEGER NOT NULL DEFAULT 0,
    stage_total          INTEGER NOT NULL DEFAULT 0,
    progress             INTEGER NOT NULL DEFAULT 0,
    progress_determinate BOOLEAN NOT NULL DEFAULT TRUE,
    rebuild_status       VARCHAR(16) NOT NULL DEFAULT 'NOT_ATTEMPTED',
    package_name         VARCHAR(255),
    version_name         VARCHAR(80),
    version_code         BIGINT,
    apk_sha256           VARCHAR(64),
    apk_size             BIGINT,
    output_zip_path      VARCHAR(1024),
    output_zip_size      BIGINT,
    output_zip_sha256    VARCHAR(64),
    output_zip_created_at TIMESTAMPTZ,
    report_path          VARCHAR(1024),
    summary_json         TEXT,
    error_code           VARCHAR(64),
    error_message        TEXT,
    warnings_count       INTEGER NOT NULL DEFAULT 0,
    errors_count         INTEGER NOT NULL DEFAULT 0,
    attempts             INTEGER NOT NULL DEFAULT 0,
    worker_id            VARCHAR(64),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    queued_at            TIMESTAMPTZ,
    started_at           TIMESTAMPTZ,
    completed_at         TIMESTAMPTZ,
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_jobs_user_id ON jobs (user_id);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs (status);
CREATE INDEX IF NOT EXISTS ix_jobs_created_at ON jobs (created_at);

CREATE TABLE IF NOT EXISTS job_logs (
    id         VARCHAR(32) PRIMARY KEY,
    job_id     VARCHAR(32) NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    seq        INTEGER NOT NULL DEFAULT 0,
    level      VARCHAR(8) NOT NULL DEFAULT 'INFO',
    stage      VARCHAR(48) NOT NULL DEFAULT '',
    message    TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_job_logs_job_seq ON job_logs (job_id, seq);

CREATE TABLE IF NOT EXISTS artifacts (
    id         VARCHAR(32) PRIMARY KEY,
    job_id     VARCHAR(32) NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    path       VARCHAR(1024) NOT NULL,
    size       BIGINT NOT NULL DEFAULT 0,
    sha256     VARCHAR(64),
    type       VARCHAR(40) NOT NULL DEFAULT 'file',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_artifacts_job_id ON artifacts (job_id);

CREATE TABLE IF NOT EXISTS downloads (
    id          VARCHAR(32) PRIMARY KEY,
    job_id      VARCHAR(32) NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    user_id     VARCHAR(32) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bytes_served BIGINT NOT NULL DEFAULT 0,
    range_start BIGINT,
    range_end   BIGINT,
    completed   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_downloads_job_id ON downloads (job_id);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id         VARCHAR(32) PRIMARY KEY,
    user_id    VARCHAR(32) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_refresh_tokens_user_id ON refresh_tokens (user_id);
