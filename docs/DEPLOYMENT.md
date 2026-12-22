# Deployment

## Requirements

- Docker Engine 24+ and the compose plugin.
- A storage volume sized for the worst case you allow:
  `MAX_UPLOAD_SIZE_GB × WORKSPACE_MULTIPLIER` plus headroom. For the default 10 GB
  APK that means roughly 65 GB free before a job starts, and the pre-flight check
  refuses to begin without it.
- A TLS certificate. `deploy/nginx.conf` terminates HTTPS and streams both
  directions with buffering disabled, so a 10 GB transfer never lands in proxy RAM
  or a temp file.

## First run

```bash
cp .env.example .env
python - <<'PY'
import secrets, pathlib
p = pathlib.Path(".env"); s = p.read_text()
s = s.replace("JWT_SECRET=replace-with-a-64-byte-random-string",
              f"JWT_SECRET={secrets.token_urlsafe(48)}")
s = s.replace("POSTGRES_PASSWORD=arxlab", f"POSTGRES_PASSWORD={secrets.token_urlsafe(24)}")
p.write_text(s)
PY
mkdir -p deploy/certs && cp /path/to/fullchain.pem /path/to/privkey.pem deploy/certs/
docker compose up -d --build
docker compose exec api curl -fsS http://127.0.0.1:8000/api/v1/health
```

`INSTALL_DECOMPILERS=1 docker compose build` bakes `jadx` and `apktool` into the
image. Without them jobs still complete, at `PARTIAL`, with a `TOOL_MISSING` warning.

## Environment

Everything operational is an environment variable — see `.env.example`. The ones
that change behaviour most:

| Variable | Default | Effect |
| --- | --- | --- |
| `MAX_UPLOAD_SIZE_GB` | 10 | Upload ceiling; also drives the workspace check. |
| `MAX_CONCURRENT_JOBS` | 2 | Worker threads per process. |
| `TEMP_STORAGE_MIN_GB` | 20 | Free-space floor below which the API reports storage "low". |
| `MAX_JOB_RUNTIME_MINUTES` | 120 | Hard stop per job. |
| `DEFAULT_CHUNK_SIZE_BYTES` | 16 MB | Advertised to clients; they may request 1–64 MB. |
| `WORKSPACE_MULTIPLIER` | 4.5 | input + extraction + reconstruction + ZIP. |
| `DECOMPILER_ENGINE` | auto | `auto` / `jadx` / `apktool` / `none`. |
| `WORKER_NETWORK_DISABLED` | 1 | Strips proxies from analysis subprocesses. |
| `KEEP_WORKING_DIR` | 0 | Keep per-job scratch for debugging (costs disk). |

## Scaling

- **More throughput:** raise `MAX_CONCURRENT_JOBS` or add `worker` replicas. Jobs are
  claimed atomically, so replicas never collide. Concurrency is bounded by CPU and
  by the storage volume, not by the queue.
- **Bigger files:** the API and workers stream; the only hard limit is
  `MAX_UPLOAD_SIZE_GB` and free space. Keep the proxy's `client_max_body_size 0`.
- **Storage:** the volume is the shared state between API and workers. Use a
  filesystem with large-file support; NFS is fine, but expect slower extraction.

## Migrations

On boot the app creates the schema from the ORM metadata and records a version in
`schema_migrations`. `backend/app/migrations/001_init.sql` is the same schema as
plain PostgreSQL DDL for environments that apply changes explicitly. For a version
bump: add `00N_name.sql`, raise `schema_version.txt`, apply it, then restart.

## Backups

Two things need backing up:

```bash
# 1. database
docker compose exec postgres pg_dump -U arxlab -Fc arxlab > arxlab-$(date +%F).dump

# 2. artefacts people still want (the ZIPs and reports)
docker run --rm -v apkreconstructlab_storage:/data -v "$PWD":/backup alpine \
  tar czf /backup/storage-$(date +%F).tar.gz -C /data storage/output
```

Restore by piping the dump back into `pg_restore` and untarring the volume. Uploaded
APKs themselves do not need backing up: a job can be recreated from the ZIP's
`reconstruction-report.json`, which records the source SHA-256.

## Hardening checklist

- `JWT_SECRET` is long and random; rotate it to invalidate every access token.
- `ALLOW_REGISTRATION=false` once your accounts exist.
- Keep `WORKER_NETWORK_DISABLED=1`: uploaded APKs are untrusted input and analysis
  must not reach the network.
- Bound worker CPU/memory (`deploy.resources` in compose) so one pathological APK
  cannot starve the host.
- The service user is unprivileged (uid 10001) and only owns `DATA_ROOT`.
- Never mount the Docker socket into a worker.

## Health and monitoring

`GET /api/v1/health` returns `status: ok|degraded` with `database`, `storage`,
`worker` and `toolchain`. The compose healthcheck uses it, and nginx returns 502 when
the API is down, so a simple uptime probe on `/api/v1/health` is enough. Job failures
are visible per job (`error_code`) and per user in the Jobs screen.
